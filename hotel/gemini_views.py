"""Authenticated, read-only Gemini connection endpoint."""
import json

from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import csrf_protect

from .gemini_service import GeminiUnavailable, ask_gemini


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
        answer = ask_gemini(message.strip())
    except GeminiUnavailable as exc:
        return JsonResponse({"error": str(exc)}, status=503)

    return JsonResponse({"ok": True, "provider": "gemini", "answer": answer})
