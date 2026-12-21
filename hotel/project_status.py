"""Authoritative registry of OTELSYS work explicitly verified and locked.

Only add an item here after implementation, testing, and explicit user approval.
Drafts, experiments, and in-progress work must never appear in this registry.
"""

from .help_agent import normalize_message


LOCKED_PROJECT_ITEMS = (
    (
        "Folyo kaydı sonrası ekran akışı",
        "Folyo kaydı başarıyla tamamlandığında folyo penceresi kapanır; sistem "
        "yenilenmiş oda kartlarıyla oda ekranına döner.",
    ),
    (
        "Folyo kaydetme adresinin güvenli yönlendirmesi",
        "/reservations/<id>/folio/save/ adresine eski veya yenilenmiş bir GET "
        "isteği geldiğinde 405 hata sayfası gösterilmez; oda ekranına güvenli "
        "yönlendirme yapılır.",
    ),
)


def is_project_status_request(message):
    normalized = normalize_message(str(message or ""))
    phrases = (
        "proje",
        "proje durumu",
        "tamamlananlar",
        "proje ne asamada",
        "projede ne asamadayiz",
        "proje ne durumda",
        "projede ne durumdayiz",
        "proje hangi asamada",
        "proje asamasi",
        "otelsys ne asamada",
        "otelsys ne durumda",
        "otelsys hangi asamada",
        "otelsys projesi ne durumda",
        "neler tamamlandi",
        "neler kilitlendi",
        "tamamlanan ve kilitlenen",
        "tamamlanan kilitli isler",
    )
    return any(phrase in normalized for phrase in phrases)


def project_status_reply():
    lines = ["OTELSYS — TAMAMLANAN VE KİLİTLENEN İŞLER", ""]
    for title, detail in LOCKED_PROJECT_ITEMS:
        lines.extend((f"• {title}", detail, ""))
    lines.append(
        "Bu yanıt yalnızca test edilip onaylanmış ve kilitlenmiş işleri gösterir. "
        "Taslaklar, denemeler ve devam eden çalışmalar bu listede yer almaz."
    )
    return "\n".join(lines)
