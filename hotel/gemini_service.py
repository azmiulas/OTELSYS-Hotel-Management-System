"""Minimal, server-side Gemini API integration for OTELSYS."""
import json
import os
from collections import Counter

from django.core.exceptions import ImproperlyConfigured


class GeminiUnavailable(Exception):
    pass


def build_night_audit_context(day, snapshot):
    """Build compact, read-only, aggregate-only context from the authoritative audit snapshot."""
    missing_reasons = Counter(str(reason) for _subject, reason in snapshot.get("missing", []))
    problem_reasons = Counter(str(reason) for _subject, reason in snapshot.get("problems", []))

    def compact_reasons(counter):
        return [
            {"reason": reason, "count": count}
            for reason, count in counter.most_common(12)
        ]

    return {
        "business_day": day.date.isoformat(),
        "read_only": True,
        "counts": {
            "missing": len(snapshot.get("missing", [])),
            "departures": len(snapshot.get("departures", [])),
            "problems": len(snapshot.get("problems", [])),
            "postings": len(snapshot.get("postings", [])),
            "unpriced_rates": len(snapshot.get("unpriced_rates", [])),
        },
        "missing_reasons": compact_reasons(missing_reasons),
        "problem_reasons": compact_reasons(problem_reasons),
        "privacy": "Misafir adları, iletişim bilgileri, rezervasyon numaraları ve folyo detayları bu bağlama dahil edilmez.",
    }


def ask_gemini(message, *, system_instruction=None, audit_context=None):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise GeminiUnavailable("GEMINI_API_KEY Render ortam değişkeninde bulunamadı.")

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        system_prompt = system_instruction or (
            "Sen OTELSYS otel operasyonları asistanısın. "
            "Türkçe, açık ve kısa yanıt ver. Sana verilmemiş otel verilerini "
            "asla varmış gibi gösterme. Hiçbir kayıt üzerinde işlem yaptığını iddia etme. "
            "Gün Sonu bağlamı yalnızca bilgilendirme içindir; hiçbir kayıt değiştiremezsin. "
            "Bağlamda bulunmayan misafir, rezervasyon, folyo veya finansal ayrıntıları uydurma. "
            "Eksik ya da sorunlu kayıtları açıklarken yalnızca sağlanan toplu verileri kullan."
        )
        prompt = message
        if audit_context is not None:
            prompt = (
                "KULLANICI SORUSU:\n" + message
                + "\n\nOTELSYS GÜN SONU ÖN KONTROLÜ (salt okunur, toplu veriler):\n"
                + json.dumps(audit_context, ensure_ascii=False)
            )
        configured_model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
        # Google retired gemini-2.5-flash for this API project; transparently migrate old env values.
        if configured_model == "gemini-2.5-flash":
            configured_model = "gemini-3.5-flash-lite"
        response = client.models.generate_content(
            model=configured_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=0.2,
            ),
        )
        answer = (response.text or "").strip()
        if not answer:
            raise GeminiUnavailable("Gemini boş yanıt döndürdü.")
        return answer
    except GeminiUnavailable:
        raise
    except Exception as exc:
        import logging
        logging.getLogger(__name__).exception(
            "Gemini API çağrısı başarısız (model=%s)",
            os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        )
        raise GeminiUnavailable("Gemini API isteği başarısız oldu.") from exc
