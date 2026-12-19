"""Authenticated, read-only Gemini connection endpoint."""
import json
import logging

from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import csrf_protect

from .gemini_service import GeminiUnavailable, ask_gemini, build_night_audit_context
from .night_audit import audit_snapshot, current_business_day


logger = logging.getLogger(__name__)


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

    try:
        day = current_business_day()
        audit_context = build_night_audit_context(day, audit_snapshot(day))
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
