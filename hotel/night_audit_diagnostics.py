"""Read-only explanations of the existing night-audit preflight results.

This module deliberately does not add, remove, or alter any audit blockers.
The authoritative result remains audit_snapshot() in night_audit.py.
"""

from django.utils.translation import gettext as _


def _subject_data(subject):
    reservation = getattr(subject, "reservation", subject)
    room = getattr(subject, "room", None) or getattr(reservation, "room", None)
    return {
        "reservation_id": str(getattr(reservation, "reservation_id", "") or ""),
        "room": str(getattr(room, "number", "") or ""),
        "reservation_url_id": getattr(reservation, "pk", None),
    }


def build_night_audit_diagnostics(day, snapshot):
    """Convert existing preflight findings into concise, read-only diagnostics."""
    items = []

    for subject, reason in snapshot.get("problems", []):
        reason = str(reason)
        room_related = any(term in reason.lower() for term in (
            "oda ve oda tipi", "oda tarihleri", "oda başına", "oda atanmamış",
            "odalar atanmamış", "check-in/check-out kaydında oda",
        ))
        category = "room" if room_related else "folio"
        items.append({
            **_subject_data(subject),
            "category": category,
            "severity": "blocker",
            "reason": _(reason),
            "explanation": _(
                "Bu kayıt, Gün Sonu ön kontrolünde mevcut bir eksik veya tutarsızlık olarak işaretlendi."
            ),
            "next_step": _(
                "İlgili rezervasyon ve folyo bilgilerini açıp eksik alanı kontrol edin."
            ) if category == "folio" else _(
                "Rezervasyonun oda atamalarını ve oda planı tarihlerini kontrol edin."
            ),
            "blocks_audit": True,
            "source": "audit_snapshot.problems",
        })

    for subject, reason in snapshot.get("missing", []):
        reason = str(reason)
        category = "guest" if "müşteri kaydı" in reason.lower() else "room"
        items.append({
            **_subject_data(subject),
            "category": category,
            "severity": "blocker",
            "reason": _(reason),
            "explanation": _(
                "Gün Sonu ön kontrolü bu kaydı tamamlanmamış işlem olarak döndürdü."
            ),
            "next_step": _(
                "Misafir kayıtlarını ve oda bazındaki kişi dağılımını kontrol edin."
            ) if category == "guest" else _(
                "İlgili oda için check-in durumunu ve rezervasyon tarihlerini kontrol edin."
            ),
            "blocks_audit": True,
            "source": "audit_snapshot.missing",
        })

    for subject in snapshot.get("departures", []):
        items.append({
            **_subject_data(subject),
            "category": "room",
            "severity": "blocker",
            "reason": _("Çıkış tarihi gelen oda"),
            "explanation": _(
                "Ön kontrol, çıkış tarihi gelmiş ve açık görünen konaklama kaydı buldu."
            ),
            "next_step": _(
                "Oda çıkışını veya konaklama tarihinin doğruluğunu kontrol edin."
            ),
            "blocks_audit": True,
            "source": "audit_snapshot.departures",
        })

    return {
        "business_day": day.date.isoformat(),
        "read_only": True,
        "existing_rules_changed": False,
        "counts": {
            "folio": sum(item["category"] == "folio" for item in items),
            "room": sum(item["category"] == "room" for item in items),
            "guest": sum(item["category"] == "guest" for item in items),
            "total_blockers": sum(item["blocks_audit"] for item in items),
        },
        "items": items,
    }
