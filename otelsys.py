import datetime as dt
import sqlite3
import tkinter as tk
from datetime import date, timedelta, datetime
from tkinter import messagebox, ttk

try:
    import pycountry
    COUNTRIES = sorted([country.name for country in pycountry.countries])
except ImportError:
    COUNTRIES = ["Türkiye", "Germany", "United Kingdom", "United States", "France", "Netherlands", "Russia", "Other"]

try:
    from tkcalendar import DateEntry
    HAS_TKCALENDAR = True
except ImportError:
    HAS_TKCALENDAR = False


def create_date_widget(parent, width=12):
    if HAS_TKCALENDAR:
        return DateEntry(
            parent,
            width=width,
            background="darkblue",
            foreground="white",
            borderwidth=2,
            date_pattern="dd/mm/yyyy",
        )
    entry = tk.Entry(parent, width=width)
    entry.insert(0, date.today().strftime("%d/%m/%Y"))
    return entry


def get_widget_date(widget, as_iso=False):
    if HAS_TKCALENDAR and isinstance(widget, DateEntry):
        d = widget.get_date()
        return d.strftime("%Y-%m-%d") if as_iso else d.strftime("%d/%m/%Y")
    val = widget.get().strip()
    try:
        parsed = datetime.strptime(val, "%d/%m/%Y")
        return parsed.strftime("%Y-%m-%d") if as_iso else val
    except ValueError:
        return date.today().strftime("%Y-%m-%d") if as_iso else date.today().strftime("%d/%m/%Y")


def set_widget_date(widget, date_str):
    if not date_str:
        return
    parsed = None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            parsed = datetime.strptime(str(date_str), fmt)
            break
        except ValueError:
            continue
    if HAS_TKCALENDAR and isinstance(widget, DateEntry) and parsed:
        widget.set_date(parsed)
    else:
        widget.delete(0, tk.END)
        widget.insert(0, parsed.strftime("%d/%m/%Y") if parsed else str(date_str))


KATLAR = {
    "A Katı": ["100A", "100B", "100C", "100D"],
    "1. Kat": ["101", "102", "103", "104", "105", "106", "107", "108", "109"],
    "2. Kat": ["201", "202", "203", "204", "205", "206", "207", "208", "209"],
    "3. Kat": ["301", "302", "303", "304", "305", "306", "307", "308", "309"],
    "4. Kat": ["401", "402", "403", "404", "405", "406", "407", "408", "409"],
    "5. Kat": ["501", "502", "503", "504", "505", "506", "507", "508", "509"],
    "6. Kat": ["601A", "602B", "603C", "604D"],
}

ALL_ROOMS = [room for rooms in KATLAR.values() for room in rooms]

ROOM_TYPE_TO_NUMBERS = {
    "ALL": ALL_ROOMS,
    "ECO": ["106", "108", "109", "206", "306", "406", "506", "509"],
    "STD": ["100A", "100B", "100C", "104", "107", "204", "207", "208", "304", "307", "308", "404", "407", "408", "504", "507", "508", "602B", "603C"],
    "TWN": ["103", "105", "203", "205", "303", "305", "403", "405", "503", "505"],
    "STUDIO": ["102", "201", "202", "301", "302", "401", "402", "501", "502"],
    "SUIT": ["100D", "101", "604D"],
    "QUAD": ["209", "309", "409"],
    "PENTHOUSE": ["601A"],
}

ROOM_TYPES_LIST = [
    ["STD", "100A"], ["STD", "100B"], ["STD", "100C"], ["SUIT", "100D"],
    ["SUIT", "101"], ["STUDIO", "102"], ["TWN", "103"], ["STD", "104"],
    ["TWN", "105"], ["ECO", "106"], ["STD", "107"], ["ECO", "108"], ["ECO", "109"],
    ["STUDIO", "201"], ["STUDIO", "202"], ["TWN", "203"], ["STD", "204"], ["TWN", "205"],
    ["ECO", "206"], ["STD", "207"], ["STD", "208"], ["QUAD", "209"],
    ["STUDIO", "301"], ["STUDIO", "302"], ["TWN", "303"], ["STD", "304"], ["TWN", "305"],
    ["ECO", "306"], ["STD", "307"], ["STD", "308"], ["QUAD", "309"],
    ["STUDIO", "401"], ["STUDIO", "402"], ["TWN", "403"], ["STD", "404"], ["TWN", "405"],
    ["ECO", "406"], ["STD", "407"], ["STD", "408"], ["QUAD", "409"],
    ["STUDIO", "501"], ["STUDIO", "502"], ["TWN", "503"], ["STD", "504"], ["TWN", "505"],
    ["ECO", "506"], ["STD", "507"], ["STD", "508"], ["ECO", "509"],
    ["PENTHOUSE", "601A"], ["STD", "602B"], ["STD", "603C"], ["SUIT", "604D"],
]


def init_databases():
    with sqlite3.connect("users.db") as conn:
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL
            )
        """)
        cur.execute("SELECT COUNT(*) FROM users")
        if cur.fetchone()[0] == 0:
            cur.execute("INSERT INTO users (username, password) VALUES (?, ?)", ("admin", "1234"))
        conn.commit()

    with sqlite3.connect("rezervasyonlar.db") as conn:
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS reservation_no (
                ID INTEGER PRIMARY KEY AUTOINCREMENT,
                reservation_id TEXT UNIQUE NOT NULL,
                Reservation_number TEXT NOT NULL,
                Voucher_number TEXT NOT NULL,
                Agency TEXT NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS Misafirler (
                ID INTEGER PRIMARY KEY AUTOINCREMENT,
                reservation_id TEXT NOT NULL,
                M_Adi TEXT NOT NULL,
                M_Soyadi TEXT NOT NULL,
                Cinsiyet TEXT NOT NULL,
                Uyruk TEXT NOT NULL,
                TC_Kimlik TEXT NOT NULL,
                Passport_No TEXT NOT NULL,
                Dogum_Tarihi TEXT NOT NULL,
                Yas TEXT NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS giris_cikis_tarihleri (
                ID INTEGER PRIMARY KEY AUTOINCREMENT,
                reservation_id TEXT NOT NULL,
                Misafir_ID INTEGER DEFAULT 1,
                Check_In TEXT NOT NULL,
                T_DAY TEXT NOT NULL,
                Check_Out TEXT NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS rezervasyon (
                ID INTEGER PRIMARY KEY AUTOINCREMENT,
                reservation_id TEXT NOT NULL,
                Oda_Tipi TEXT NOT NULL,
                Oda_Sayisi TEXT NOT NULL,
                Kisi_Sayisi TEXT NOT NULL,
                Cocuk1 TEXT NOT NULL,
                Cocuk2 TEXT NOT NULL,
                Cocuk3 TEXT NOT NULL,
                Oda_No TEXT NOT NULL,
                Pansiyon TEXT NOT NULL,
                Fiyat TEXT NOT NULL,
                Birim TEXT NOT NULL,
                Oda_Kilit INTEGER NOT NULL DEFAULT 0
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS iletisim (
                ID INTEGER PRIMARY KEY AUTOINCREMENT,
                reservation_id TEXT NOT NULL,
                Telefon TEXT NOT NULL,
                Email TEXT NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS ReservationNotes (
                ID INTEGER PRIMARY KEY AUTOINCREMENT,
                reservation_id TEXT NOT NULL,
                Note TEXT NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS new_guest (
                ID INTEGER PRIMARY KEY AUTOINCREMENT,
                aktif TEXT,
                sira_no TEXT,
                ad TEXT,
                soyad TEXT,
                cinsiyet TEXT,
                uyruk TEXT,
                tc_kimlik TEXT,
                passport_no TEXT,
                dogum_tarihi TEXT,
                telefon TEXT
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS payment (
                ID INTEGER PRIMARY KEY AUTOINCREMENT,
                oda_no TEXT,
                odeme_tipi TEXT,
                odeme_miktari TEXT,
                currency TEXT,
                aciklama TEXT
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS posting (
                ID INTEGER PRIMARY KEY AUTOINCREMENT,
                oda_no TEXT,
                department TEXT,
                revenue TEXT,
                currency TEXT,
                currency_amount TEXT,
                tl_amount TEXT,
                aciklama TEXT
            )
        """)
        conn.commit()


def get_last_reservation_id():
    with sqlite3.connect("rezervasyonlar.db") as conn:
        cur = conn.cursor()
        cur.execute("SELECT MAX(CAST(reservation_id AS INTEGER)) FROM reservation_no")
        last_id = cur.fetchone()[0]
    return 1000 if last_id is None else int(last_id) + 1


def check_rezervasyon(oda_no):
    today_str = datetime.today().strftime("%Y-%m-%d")
    query = """
        SELECT COUNT(*) FROM rezervasyon r
        JOIN giris_cikis_tarihleri gct ON r.reservation_id = gct.reservation_id
        WHERE r.Oda_No = ? AND gct.Check_In <= ? AND gct.Check_Out >= ?
    """
    try:
        with sqlite3.connect("rezervasyonlar.db") as conn:
            cur = conn.cursor()
            cur.execute(query, (oda_no, today_str, today_str))
            return cur.fetchone()[0] > 0
    except sqlite3.Error:
        return False


def get_reservation_bundle(reservation_id):
    res_id = str(reservation_id)
    with sqlite3.connect("rezervasyonlar.db") as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM reservation_no WHERE reservation_id = ?", (res_id,))
        res_no = cur.fetchone()
        cur.execute("SELECT * FROM Misafirler WHERE reservation_id = ?", (res_id,))
        guest = cur.fetchone()
        cur.execute("SELECT * FROM giris_cikis_tarihleri WHERE reservation_id = ?", (res_id,))
        dates = cur.fetchone()
        cur.execute("SELECT * FROM iletisim WHERE reservation_id = ?", (res_id,))
        contact = cur.fetchone()
        cur.execute("SELECT * FROM ReservationNotes WHERE reservation_id = ?", (res_id,))
        notes = cur.fetchone()
        cur.execute("SELECT * FROM rezervasyon WHERE reservation_id = ?", (res_id,))
        res_info = cur.fetchone()
    return res_no, guest, dates, contact, notes, res_info


def gun_sonu_ekrani():
