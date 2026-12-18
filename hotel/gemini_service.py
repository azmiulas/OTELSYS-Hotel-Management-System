"""Minimal, server-side Gemini API integration for OTELSYS."""
import os

from django.core.exceptions import ImproperlyConfigured


class GeminiUnavailable(Exception):
    pass


def ask_gemini(message, *, system_instruction=None):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise GeminiUnavailable("GEMINI_API_KEY Render ortam değişkeninde bulunamadı.")

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"),
            contents=message,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction or (
                    "Sen OTELSYS otel operasyonları asistanısın. "
                    "Türkçe, açık ve kısa yanıt ver. Sana verilmemiş otel verilerini "
                    "asla varmış gibi gösterme. Hiçbir kayıt üzerinde işlem yaptığını iddia etme."
                ),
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
        raise GeminiUnavailable("Gemini API isteği başarısız oldu.") from exc
