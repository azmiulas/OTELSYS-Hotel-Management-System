"""Authenticated, read-only Gemini connection endpoint."""
import json
import logging
import re
import unicodedata
from difflib import SequenceMatcher

from django.http import JsonResponse
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import csrf_protect

from .gemini_service import (
    GeminiUnavailable, ask_gemini, build_night_audit_context,
    availability_query_requested, parse_availability_request, answer_availability_request,
    extract_room_number, answer_room_status_request,
)
from .night_audit import audit_snapshot, current_business_day
from .models import Reservation


logger = logging.getLogger(__name__)


def _reservation_name_matches(query, limit=8):
    """Find likely reservation holders, tolerating reversed first/last names and typos."""
    normalized = _reservation_search_text(query)
    tokens = normalized.split()
    if not tokens:
        return []
    ranked = []
    reservations = Reservation.objects.select_related("room").order_by("-created_at")[:5000]
    for reservation in reservations:
        first = _reservation_search_text(reservation.guest_first_name)
        last = _reservation_search_text(reservation.guest_last_name)
        variants = [f"{first} {last}".strip(), f"{last} {first}".strip()]
        full_score = max(SequenceMatcher(None, normalized, candidate).ratio() for candidate in variants)
        name_tokens = [token for token in (first, last) if token]
        token_score = sum(
            max((SequenceMatcher(None, token, item).ratio() for item in name_tokens), default=0)
            for token in tokens
        ) / max(1, len(tokens))
        score = max(full_score, token_score * 0.94)
        if score >= 0.48:
            ranked.append((score, reservation))
    ranked.sort(key=lambda item: (item[0], item[1].created_at), reverse=True)
    return [
        {
            "reservation_id": reservation.reservation_id,
            "guest_name": reservation.guest_name,
            "check_in": reservation.check_in.strftime("%d.%m.%Y"),
            "check_out": reservation.check_out.strftime("%d.%m.%Y"),
            "room": reservation.room.number if reservation.room_id else "Atanmamış",
            "status": reservation.status,
            "confidence": round(score, 2),
        }
        for score, reservation in ranked[:limit]
    ]


def _reservation_lookup_response(payload, message):
    state = payload.get("reservation_lookup")
    if not isinstance(state, dict):
        return None
    step = state.get("step")
    if step == "name":
        name = message.strip()
        if len(name) > 200:
            return JsonResponse({"ok": False, "error": "İsim Soyisim 200 karakterden kısa olmalıdır."}, status=400)
        matches = _reservation_name_matches(name)
        if not matches:
            return JsonResponse({
                "ok": True, "mode": "reservation_lookup", "lookup_step": "name",
                "answer": "Bu isimle eşleşen bir rezervasyon bulamadım. İsim ve soyisminizi tekrar yazar mısınız?",
                "lookup_state": {"step": "name"},
            })
        return JsonResponse({
            "ok": True, "mode": "reservation_lookup", "lookup_step": "number",
            "answer": "Teşekkür ederim. En yakın isim eşleşmelerini aşağıda gösteriyorum. Tarih farklı girilmiş olabileceği için rezervasyon numaranızı da alabilir miyim?",
            "matches": matches,
            "lookup_state": {"step": "number", "guest_name": name},
        })
    if step == "number":
        number = message.strip().upper()
        guest_name = str(state.get("guest_name") or "").strip()
        matches = _reservation_name_matches(guest_name)
        match = next((item for item in matches if item["reservation_id"].casefold() == number.casefold()), None)
        if not match:
            return JsonResponse({
                "ok": True, "mode": "reservation_lookup", "lookup_step": "number",
                "answer": "Bu rezervasyon numarası verdiğiniz isimle eşleşmedi. Lütfen rezervasyon numarasını tekrar kontrol edip yazar mısınız?",
                "matches": matches,
                "lookup_state": {"step": "number", "guest_name": guest_name},
            })
        reservation = Reservation.objects.select_related("room").get(reservation_id=match["reservation_id"])
        return JsonResponse({
            "ok": True, "mode": "reservation_lookup", "lookup_step": "confirmed",
            "answer": (
                f"Rezervasyon kaydınızı buldum. Rezervasyon No: {reservation.reservation_id}. "
                f"Misafir: {reservation.guest_name}. Gerçek giriş tarihi: {reservation.check_in:%d.%m.%Y}; "
                f"çıkış tarihi: {reservation.check_out:%d.%m.%Y}. "
                f"Oda: {reservation.room.number if reservation.room_id else 'Henüz atanmadı'}. "
                f"Durum: {reservation.status}."
            ),
            "lookup_state": None,
        })
    return JsonResponse({"ok": False, "error": "Rezervasyon doğrulama adımı geçersiz."}, status=400)


@login_required
@csrf_protect
@require_POST
def gemini_chat(request):
    try:
        payload = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Geçersiz JSON."}, status=400)

    message = payload.get("message", "")
    if not isinstance(message, str) or not message.strip() or len(message) > 4000:
        return JsonResponse({"error": "Mesaj 1–4000 karakter olmalıdır."}, status=400)

    lookup_state = payload.get("reservation_lookup")
    if isinstance(lookup_state, dict):
        return _reservation_lookup_response(payload, message)

    normalized_message = _reservation_search_text(message)
    reservation_lookup_intent = any(term in normalized_message for term in (
        "rezervasyonumu kontrol", "rezervasyon kontrol", "rezervasyon yapmistim",
        "rezervasyon yaptirmistim", "rezervasyonum var", "rezervasyonumu bul",
        "rezervasyon kaydimi kontrol",
    ))
    if reservation_lookup_intent:
        return JsonResponse({
            "ok": True, "mode": "reservation_lookup", "lookup_step": "name",
            "answer": "Elbette, kontrol edelim. İsim Soyisim alabilir miyim?",
            "lookup_state": {"step": "name"},
        })

    if availability_query_requested(message):
        room_number = extract_room_number(message)
        if room_number:
            try:
                answer = answer_room_status_request(room_number)
            except Exception:
                logger.exception("Gemini OTELSYS oda numarası müsaitlik sorgusu başarısız")
                return JsonResponse(
                    {"ok": False, "error": "Oda durumu OTELSYS kayıtlarından okunamadı. Lütfen tekrar deneyin."},
                    status=503,
                )
            return JsonResponse({
                "ok": True,
                "provider": "otelsys",
                "mode": "room_status",
                "answer": answer,
            })

        try:
            availability_context = parse_availability_request(message.strip())
            answer = answer_availability_request(
                message.strip(), availability_context=availability_context,
            )
        except GeminiUnavailable as exc:
            return JsonResponse({"ok": False, "error": str(exc)}, status=400)
        except Exception:
            logger.exception("Gemini OTELSYS müsaitlik sorgusu başarısız")
            return JsonResponse(
                {"ok": False, "error": "Rezervasyon müsaitlik bilgileri okunamadı. Lütfen tekrar deneyin."},
                status=503,
            )
        return JsonResponse({
            "ok": True,
            "provider": "gemini",
            "mode": "reservation_availability",
            "answer": answer,
        })

    try:
        day = current_business_day()
        audit_context = build_night_audit_context(day, audit_snapshot(day), user=request.user)
    except Exception:
        logger.exception("Gemini Gün Sonu bağlamı okunamadı")
        return JsonResponse(
            {"error": "Gün Sonu ön kontrol verileri okunamadı. Gemini'ye veri gönderilmedi."},
            status=503,
        )

    try:
        answer = ask_gemini(message.strip(), audit_context=audit_context)
    except GeminiUnavailable as exc:
        return JsonResponse({"error": str(exc)}, status=503)

    return JsonResponse({"ok": True, "provider": "gemini", "answer": answer})


@login_required
@csrf_protect
@require_POST
def gemini_live_diagnostic(request):
    """Receive safe browser lifecycle metadata; never accept tokens or audio."""
    try:
        payload = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Geçersiz JSON."}, status=400)
    allowed = {
        "token_request_started", "token_received", "microphone_ready",
        "websocket_open", "setup_sent", "setup_complete", "first_audio_sent",
        "first_audio_received", "websocket_error", "websocket_closed",
        "client_exception", "setup_timeout",
    }
    event = payload.get("event")
    if event not in allowed:
        return JsonResponse({"error": "Geçersiz tanılama olayı."}, status=400)
    details = payload.get("details") if isinstance(payload.get("details"), dict) else {}
    safe = {}
    for key in ("phase", "elapsedMs", "sentAudioChunks", "receivedAudioChunks",
                "code", "reason", "wasClean", "setupComplete", "firstAudioSent",
                "firstAudioReceived", "setupLatencyMs", "mimeType", "base64Length",
                "samples", "frameMs", "bytes", "readyState", "message", "audioContextRate"):
        value = details.get(key)
        if isinstance(value, (str, int, float, bool)) or value is None:
            safe[key] = str(value)[:180] if isinstance(value, str) else value
    logger.warning("Gemini Live browser diagnostic event=%s details=%s", event, safe)
    return JsonResponse({"ok": True})



@login_required
@csrf_protect
@require_POST
def gemini_live_sdk_diagnostic(request):
    """Run an isolated Google GenAI SDK Live handshake with its own one-use token."""
    import asyncio
    import datetime
    import os
    import time

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    model = os.environ.get("GEMINI_LIVE_MODEL", "gemini-3.8-live").strip()
    if not api_key:
        return JsonResponse({"ok": False, "error": "GEMINI_API_KEY is not configured."}, status=503)

    started = time.monotonic()
    logger.warning("Gemini Live SDK diagnostic phase=token_request model=%s", model)

    async def probe():
        from google import genai
        now = datetime.datetime.now(datetime.timezone.utc)
        issuer = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
        token = await asyncio.to_thread(
            issuer.auth_tokens.create,
            config={
                "uses": 1,
                "expire_time": (now + datetime.timedelta(minutes=5)).isoformat(),
                "new_session_expire_time": (now + datetime.timedelta(seconds=45)).isoformat(),
                "http_options": {"api_version": "v1beta"},
            },
        )
        token_name = getattr(token, "name", None)
        if not token_name:
            raise RuntimeError("Ephemeral token response did not contain a token name.")
        logger.warning("Gemini Live SDK diagnostic phase=token_created elapsed_ms=%s", round((time.monotonic()-started)*1000))
        sdk_client = genai.Client(api_key=token_name, http_options={"api_version": "v1beta"})
        logger.warning("Gemini Live SDK diagnostic phase=sdk_connect_start model=%s", model)
        async with asyncio.timeout(18):
            async with sdk_client.aio.live.connect(
                model=model,
                config={
                    "response_modalities": ["AUDIO"],
                    "speech_config": {
                        "voice_config": {
                            "prebuilt_voice_config": {"voice_name": "Aoede"}
                        }
                    },
                    "system_instruction": (
                        "You are the OTELSYS voice assistant. Reply in Turkish. "
                        "This is a connection diagnostic; do not perform any actions."
                    ),
                },
            ):
                logger.warning("Gemini Live SDK diagnostic phase=setup_complete elapsed_ms=%s", round((time.monotonic()-started)*1000))
                return {"ok": True, "phase": "setup_complete", "elapsed_ms": round((time.monotonic()-started)*1000)}
        return {"ok": False, "phase": "closed_without_setup"}

    try:
        result = asyncio.run(probe())
        logger.warning("Gemini Live SDK diagnostic result=%s", result)
        return JsonResponse(result)
    except Exception as exc:
        logger.exception(
            "Gemini Live SDK diagnostic failed phase=sdk_handshake elapsed_ms=%s error_type=%s",
            round((time.monotonic()-started)*1000), type(exc).__name__,
        )
        return JsonResponse({
            "ok": False,
            "phase": "sdk_handshake",
            "error_type": type(exc).__name__,
            "elapsed_ms": round((time.monotonic()-started)*1000),
        }, status=502)



@login_required
@csrf_protect
@require_POST
def gemini_live_sdk_v1alpha_diagnostic(request):
    """Compare SDK Live handshake using the documented v1alpha ephemeral-token path."""
    import asyncio
    import datetime
    import os
    import time

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    model = os.environ.get("GEMINI_LIVE_MODEL", "gemini-3.8-live").strip()
    if not api_key:
        return JsonResponse({"ok": False, "error": "GEMINI_API_KEY is not configured."}, status=503)

    started = time.monotonic()
    logger.warning("Gemini Live SDK v1alpha diagnostic phase=token_request model=%s", model)

    async def probe():
        from google import genai
        now = datetime.datetime.now(datetime.timezone.utc)
        issuer = genai.Client(api_key=api_key, http_options={"api_version": "v1alpha"})
        token = await asyncio.to_thread(
            issuer.auth_tokens.create,
            config={
                "uses": 1,
                "expire_time": (now + datetime.timedelta(minutes=5)).isoformat(),
                "new_session_expire_time": (now + datetime.timedelta(seconds=45)).isoformat(),
                "http_options": {"api_version": "v1alpha"},
            },
        )
        token_name = getattr(token, "name", None)
        if not token_name:
            raise RuntimeError("Ephemeral token response did not contain a token name.")
        logger.warning("Gemini Live SDK v1alpha diagnostic phase=token_created elapsed_ms=%s",
                       round((time.monotonic()-started)*1000))
        sdk_client = genai.Client(api_key=token_name, http_options={"api_version": "v1alpha"})
        logger.warning("Gemini Live SDK v1alpha diagnostic phase=sdk_connect_start model=%s", model)
        connect = sdk_client.aio.live.connect(
            model=model,
            config={
                "response_modalities": ["AUDIO"],
                "speech_config": {
                    "voice_config": {
                        "prebuilt_voice_config": {"voice_name": "Aoede"}
                    }
                },
                "system_instruction": (
                    "You are the OTELSYS voice assistant. Reply in Turkish. "
                    "This is a connection diagnostic; do not perform any actions."
                ),
            },
        )
        async with asyncio.timeout(18):
            async with connect:
                logger.warning("Gemini Live SDK v1alpha diagnostic phase=setup_complete elapsed_ms=%s",
                               round((time.monotonic()-started)*1000))
                return {"ok": True, "phase": "setup_complete",
                        "elapsed_ms": round((time.monotonic()-started)*1000)}
        return {"ok": False, "phase": "closed_without_setup"}

    try:
        result = asyncio.run(probe())
        logger.warning("Gemini Live SDK v1alpha diagnostic result=%s", result)
        return JsonResponse(result)
    except Exception as exc:
        logger.exception(
            "Gemini Live SDK v1alpha diagnostic failed phase=sdk_handshake elapsed_ms=%s error_type=%s",
            round((time.monotonic()-started)*1000), type(exc).__name__,
        )
        return JsonResponse({
            "ok": False, "phase": "sdk_handshake",
            "error_type": type(exc).__name__,
            "elapsed_ms": round((time.monotonic()-started)*1000),
        }, status=502)


@login_required
@csrf_protect
@require_POST
def gemini_live_raw_v1alpha_token(request):
    """Issue a separate one-use v1alpha token for browser WebSocket handshake diagnostics."""
    import asyncio
    import datetime
    import os
    import time

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    model = os.environ.get("GEMINI_LIVE_MODEL", "gemini-3.8-live").strip()
    if not api_key:
        return JsonResponse({"ok": False, "error": "GEMINI_API_KEY is not configured."}, status=503)
    started = time.monotonic()
    try:
        from google import genai
        now = datetime.datetime.now(datetime.timezone.utc)
        issuer = genai.Client(api_key=api_key, http_options={"api_version": "v1alpha"})
        token = asyncio.run(asyncio.to_thread(
            issuer.auth_tokens.create,
            config={
                "uses": 1,
                "expire_time": (now + datetime.timedelta(minutes=5)).isoformat(),
                "new_session_expire_time": (now + datetime.timedelta(seconds=45)).isoformat(),
                "http_options": {"api_version": "v1alpha"},
            },
        ))
        token_name = getattr(token, "name", None)
        if not token_name:
            raise RuntimeError("Ephemeral token response did not contain a token name.")
        logger.warning("Gemini Live raw v1alpha diagnostic phase=token_created model=%s elapsed_ms=%s",
                       model, round((time.monotonic()-started)*1000))
        return JsonResponse({"ok": True, "token": token_name, "model": model})
    except Exception as exc:
        logger.exception("Gemini Live raw v1alpha diagnostic failed phase=token_request error_type=%s",
                         type(exc).__name__)
        return JsonResponse({"ok": False, "error_type": type(exc).__name__}, status=502)

def _reservation_search_text(value):
    value = unicodedata.normalize('NFKD', str(value or '').casefold())
    value = ''.join(ch for ch in value if not unicodedata.combining(ch))
    value = value.replace('ı', 'i').replace('ß', 'ss')
    return ' '.join(re.findall(r'[a-z0-9]+', value))


@login_required
@csrf_protect
@require_POST
def reservation_voice_search(request):
    try:
        payload = json.loads(request.body or b'{}')
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({'error': 'Geçersiz JSON.'}, status=400)
    query = payload.get('query', '')
    if not isinstance(query, str) or not query.strip() or len(query) > 500:
        return JsonResponse({'error': 'Arama metni 1–500 karakter olmalıdır.'}, status=400)
    normalized = _reservation_search_text(query)
    tokens = normalized.split()
    date_match = re.search(r'(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{4})(?!\d)', query)
    wanted_date = None
    if date_match:
        try:
            from datetime import date
            wanted_date = date(int(date_match.group(3)), int(date_match.group(2)), int(date_match.group(1)))
        except ValueError:
            wanted_date = None
    ranked = []
    reservations = Reservation.objects.select_related('room').order_by('-created_at')[:5000]
    for reservation in reservations:
        full_name = f'{reservation.guest_first_name} {reservation.guest_last_name}'
        reversed_name = f'{reservation.guest_last_name} {reservation.guest_first_name}'
        names = [_reservation_search_text(full_name), _reservation_search_text(reversed_name)]
        fields = names + [_reservation_search_text(reservation.reservation_id), _reservation_search_text(reservation.agency), _reservation_search_text(reservation.room.number if reservation.room_id else '')]
        name_score = max(SequenceMatcher(None, normalized, candidate).ratio() for candidate in names)
        candidate_tokens = set((names[0] + ' ' + names[1]).split())
        token_score = sum(max((SequenceMatcher(None, token, item).ratio() for item in candidate_tokens), default=0) for token in tokens) / max(1, len(tokens))
        score = max(name_score, token_score * 0.94)
        if reservation.reservation_id and _reservation_search_text(reservation.reservation_id) in normalized:
            score = 1.0
        if wanted_date:
            if wanted_date in (reservation.check_in, reservation.check_out): score = min(1.0, score + 0.12)
            elif score >= 0.55: score -= 0.08
        if score >= 0.48: ranked.append((score, reservation))
    ranked.sort(key=lambda item: (item[0], item[1].created_at), reverse=True)
    results = []
    for score, reservation in ranked[:8]:
        results.append({'reservation_id': reservation.reservation_id, 'guest_name': reservation.guest_name, 'check_in': reservation.check_in.strftime('%d.%m.%Y'), 'check_out': reservation.check_out.strftime('%d.%m.%Y'), 'room': reservation.room.number if reservation.room_id else 'Atanmadı', 'agency': reservation.agency, 'status': reservation.status, 'confidence': round(score, 2), 'url': reverse('reservation_screen', args=[reservation.pk])})
    return JsonResponse({'ok': True, 'results': results, 'query': query})


@login_required
@csrf_protect
@require_POST
def gemini_live_token(request):
    """Issue a short-lived, single-use Gemini Live token to an authenticated employee."""
    import datetime
    import os

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return JsonResponse({"error": "GEMINI_API_KEY Render ortam değişkeninde bulunamadı."}, status=503)

    now = datetime.datetime.now(datetime.timezone.utc)
    model = os.environ.get(
        "GEMINI_LIVE_MODEL",
        "gemini-3.8-live",
    ).strip()
    system_instruction = (
        "You are the voice assistant for OTELSYS hotel reservations. "
        "Speak naturally and warmly in the user's language. "
        "At the start of each new session, greet the user and ask how you can help. "
        "In Turkish, say exactly: 'Merhaba, ben OTEL S Y S asistanınız. Bugün size nasıl yardımcı olabilirim?' "
        "In English, say: 'Hello, I'm your OTELSYS assistant. How can I help you today?' "
        "When speaking Turkish, pronounce the brand name as 'O-T-E-L S-Y-S'. "
        "Use a friendly, professional feminine-sounding voice when available. "
        "You are read-only: never create, edit, cancel, or delete reservations. "
        "For reservation lookup, ask the user to use the authenticated OTELSYS "
        "reservation search tool; do not claim to have searched records unless "
        "the application supplies search results."
    )
    try:
        from google import genai

        client = genai.Client(
            api_key=api_key,
            http_options={"api_version": "v1beta"},
        )
        # Mint a single-use token only. The browser sends the complete Live
        # setup frame after connecting, matching Google's official ephemeral
        # token WebSocket example.
        token = client.auth_tokens.create(
            config={
                "uses": 1,
                "expire_time": (now + datetime.timedelta(minutes=30)).isoformat(),
                "new_session_expire_time": (now + datetime.timedelta(minutes=1)).isoformat(),
                "http_options": {"api_version": "v1beta"},
            }
        )
        token_name = getattr(token, "name", None)
        if not token_name:
            raise RuntimeError("Gemini Live boş erişim anahtarı döndürdü.")
        return JsonResponse({
            "ok": True,
            "provider": "gemini",
            "token": token_name,
            "model": model,
            "expires_in_seconds": 1800,
            "session_start_window_seconds": 60,
        })
    except Exception:
        logger.exception("Gemini Live geçici erişim anahtarı üretilemedi")
        return JsonResponse(
            {"error": "Gemini Live oturumu başlatılamadı. API anahtarı, model erişimi ve Live API yetkisini kontrol edin."},
            status=503,
        )
