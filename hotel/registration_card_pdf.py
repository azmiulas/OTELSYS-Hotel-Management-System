from datetime import date
from decimal import Decimal
from importlib.resources import files
from io import BytesIO
from xml.sax.saxutils import escape
import unicodedata

from django.utils.formats import date_format, number_format
from django.utils.translation import gettext as _
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


FONT_NAME = "RegistrationCardRoboto"
pdfmetrics.registerFont(TTFont(
    FONT_NAME, str(files("font_roboto").joinpath("files", "Roboto-Regular.ttf")),
))


class UnsupportedCardText(ValueError):
    pass


def registration_card_pdf(context, username):
    reservation = context["reservation"]
    lead = context["lead_guest"]
    customer = lead.customer if lead and lead.customer_id else None
    printed_at = context["printed_at"]
    room = context["card_room"]
    font_chars = pdfmetrics.getFont(FONT_NAME).face.charWidths
    style = ParagraphStyle("card", fontName=FONT_NAME, fontSize=8, leading=10, splitLongWords=True)
    title_style = ParagraphStyle("title", parent=style, fontSize=15, leading=18, alignment=TA_CENTER)

    def text(value):
        if value is None:
            return ""
        if isinstance(value, date):
            return date_format(value, "d.m.Y")
        if isinstance(value, Decimal):
            return number_format(value, decimal_pos=2)
        return str(value)

    def paragraph(value, paragraph_style=style):
        value = text(value)
        if any(
            (ord(char) not in font_chars and not char.isspace())
            or unicodedata.bidirectional(char) in {"R", "AL", "AN"}
            for char in value
        ):
            raise UnsupportedCardText
        return Paragraph(escape(value).replace("\n", "<br/>"), paragraph_style)

    def cells(values):
        return [paragraph(value) for value in values]

    def field(label, value):
        return paragraph(f"{label}: {text(value)}")

    header = Table([[
        paragraph("OTELSYS"),
        paragraph(_("Misafir Kayıt Formu"), title_style),
        paragraph(f'{_("Tarih")}: {printed_at:%d.%m.%Y}\n{_("Saat")}: {printed_at:%H:%M}\n{_("Kullanıcı")}: {username}'),
    ]], colWidths=[35 * mm, 95 * mm, 50 * mm])
    header.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))

    name = lead.first_name if lead else reservation.guest_first_name
    surname = lead.last_name if lead else reservation.guest_last_name
    details = Table([
        [field(_("Soyadı"), surname), field(_("Adı"), name)],
        [field(_("Giriş Tarih"), reservation.check_in), field(_("Çıkış Tarih"), reservation.check_out)],
        [field(_("Adres"), lead.residence_address if lead else ""), field(_("Telefon"), customer.phone if customer else reservation.phone if not lead else "")],
        ["", field("GSM", "")],
        [field(_("Doğum Yeri / Tarihi"), f'{lead.birthplace} {text(lead.birth_date)}' if lead else ""), field(_("Email"), customer.email if customer else reservation.email if not lead else "")],
        ["", field(_("Uyruğu"), lead.nationality if lead else "")],
    ], colWidths=[90 * mm, 90 * mm])
    details.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))

    rows = [cells([
        _("Soyad"), _("Müşteri Ad"), _("Doğum Tarih"), _("Kimlik Tip"),
        _("Veriliş Tarih"), _("Kimlik No"), _("Verildiği Yer"),
        _("Vücut Isısı"), _("HES Kodu"),
    ])]
    for index, guest in enumerate(context["guest_rows"]):
        profile = guest.customer if guest and guest.customer_id else None
        rows.append(cells([
            guest.last_name if guest else surname if index == 0 else "",
            guest.first_name if guest else name if index == 0 else "",
            guest.birth_date if guest else "",
            guest.document_type if guest else "",
            profile.issued_date if profile else "",
            guest.document_number if guest else "",
            profile.issued_place if profile else "",
            "", "",
        ]))
    guest_table = Table(rows, colWidths=[21 * mm, 21 * mm, 21 * mm, 19 * mm, 20 * mm, 23 * mm, 22 * mm, 17 * mm, 16 * mm], repeatRows=1)
    guest_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEABOVE", (0, 0), (-1, 0), .5, colors.black),
        ("LINEBELOW", (0, 0), (-1, -1), .5, colors.black),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
    ]))
    summary = Table([
        cells([_("Kayıt Yapan"), _("Kişi Adet"), _("Fiyat"), _("Oda No"), _("Acente No"), _("Şirket")]),
        cells(["", context["guest_count"], f"{text(reservation.price)} {reservation.currency}", room.number if room else "", reservation.agency_reference, reservation.agency]),
    ], colWidths=[30 * mm, 30 * mm, 30 * mm, 25 * mm, 30 * mm, 35 * mm])
    summary.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEABOVE", (0, 0), (-1, 0), .5, colors.black),
        ("LINEBELOW", (0, 0), (-1, 0), .5, colors.black),
    ]))

    output = BytesIO()
    document = SimpleDocTemplate(output, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm)
    document.build([header, Spacer(1, 25 * mm), details, Spacer(1, 12 * mm), guest_table, Spacer(1, 5 * mm), summary])
    return output.getvalue()
