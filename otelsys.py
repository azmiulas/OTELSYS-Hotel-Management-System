import datetime as dt
import hashlib
import hmac
import secrets
import datetime
import sqlite3
import tkinter as tk
import tkinter.font as tkfont
import os
import threading
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from datetime import datetime
from tkinter import Button
from tkinter import messagebox
from tkinter import ttk
from functools import partial
import pycountry
from tkcalendar import DateEntry

logged_in = False

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
USERS_DB = os.path.join(BASE_DIR, "users.db")
RESERVATION_DB = os.path.join(BASE_DIR, "rezervasyonlar.db")
RESERVATIONS_DB = os.path.join(BASE_DIR, "reservations.db")

PASSWORD_HASH_ITERATIONS = 600_000
PASSWORD_HASH_PREFIX = "pbkdf2_sha256"


def hash_password(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt),
        PASSWORD_HASH_ITERATIONS
    ).hex()
    return PASSWORD_HASH_PREFIX + "$" + str(PASSWORD_HASH_ITERATIONS) + "$" + salt + "$" + digest


def verify_password(password, stored_value):
    try:
        algorithm, iterations_text, salt, expected_digest = stored_value.split("$", 3)
        if algorithm != PASSWORD_HASH_PREFIX:
            return False
        iterations = int(iterations_text)
        if iterations < 100_000 or iterations > 2_000_000:
            return False
        actual_digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt), iterations
        ).hex()
        return hmac.compare_digest(actual_digest, expected_digest)
    except (AttributeError, TypeError, ValueError):
        return False


def secure_existing_user_passwords(users_conn):
    rows = users_conn.execute("SELECT id, username, password FROM users").fetchall()
    for user_id, username, stored_value in rows:
        if username == "azmi" and stored_value == "1234":
            users_conn.execute("DELETE FROM users WHERE id=?", (user_id,))
        elif not str(stored_value).startswith(PASSWORD_HASH_PREFIX + "$"):
            users_conn.execute(
                "UPDATE users SET password=? WHERE id=?",
                (hash_password(str(stored_value)), user_id),
            )




def add_missing_columns(conn, table, required_columns):
    existing = {
        row[1].lower()
        for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
    }
    for column_name, column_type in required_columns:
        if column_name.lower() not in existing:
            conn.execute(
                f"ALTER TABLE {table} ADD COLUMN {column_name} {column_type}"
            )


def initialize_databases():
    with sqlite3.connect(USERS_DB) as users_conn:
        users_cursor = users_conn.cursor()
        users_cursor.execute(
            "CREATE TABLE IF NOT EXISTS users "
            "(id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "username TEXT UNIQUE NOT NULL, password TEXT NOT NULL)"
        )
        secure_existing_user_passwords(users_conn)

    with sqlite3.connect(RESERVATION_DB) as reservation_conn:
        reservation_cursor = reservation_conn.cursor()
        reservation_cursor.execute(
            "CREATE TABLE IF NOT EXISTS reservation_no "
            "(ID INTEGER PRIMARY KEY, reservation_id TEXT NOT NULL, "
            "Reservation_number TEXT NOT NULL, Voucher_number TEXT NOT NULL, "
            "Agency TEXT NOT NULL)"
        )
        reservation_cursor.execute(
            "CREATE TABLE IF NOT EXISTS Misafirler "
            "(ID INTEGER PRIMARY KEY, reservation_id TEXT NOT NULL, "
            "M_Adi TEXT NOT NULL, M_Soyadi TEXT NOT NULL, Cinsiyet TEXT NOT NULL, "
            "Uyruk TEXT NOT NULL, TC_Kimlik TEXT NOT NULL, Passport_No TEXT NOT NULL, "
            "Dogum_Tarihi DATE NOT NULL, Yas TEXT NOT NULL)"
        )
        reservation_cursor.execute(
            "CREATE TABLE IF NOT EXISTS giris_cikis_tarihleri "
            "(ID INTEGER PRIMARY KEY, reservation_id TEXT NOT NULL, "
            "Misafir_ID INTEGER REFERENCES Misafirler(ID), Check_In DATE NOT NULL, "
            "T_DAY TEXT NOT NULL, Check_Out DATE NOT NULL)"
        )
        reservation_cursor.execute(
            "CREATE TABLE IF NOT EXISTS rezervasyon "
            "(ID INTEGER PRIMARY KEY, reservation_id TEXT NOT NULL, "
            "Oda_Tipi TEXT NOT NULL, Oda_Sayisi TEXT NOT NULL, "
            "Kisi_Sayisi TEXT NOT NULL, Cocuk1 TEXT NOT NULL, Cocuk2 TEXT NOT NULL, "
            "Cocuk3 TEXT NOT NULL, Oda_No TEXT NOT NULL, Pansiyon TEXT NOT NULL, "
            "Fiyat TEXT NOT NULL, Birim TEXT NOT NULL, "
            "Oda_Kilit BOOLEAN NOT NULL DEFAULT 0, "
            "Durum TEXT NOT NULL DEFAULT 'Rezervasyon', Check_Out_At TEXT)"
        )
        reservation_cursor.execute(
            "CREATE TABLE IF NOT EXISTS iletisim "
            "(ID INTEGER PRIMARY KEY, reservation_id TEXT NOT NULL, "
            "Telefon TEXT NOT NULL, Email TEXT NOT NULL)"
        )
        reservation_cursor.execute(
            "CREATE TABLE IF NOT EXISTS DigerMisafirler "
            "(ID INTEGER PRIMARY KEY, reservation_id TEXT NOT NULL, "
            "Aktif BOOLEAN NOT NULL DEFAULT 0, Sira_No INTEGER NOT NULL, "
            "Ad TEXT NOT NULL, Soyad TEXT NOT NULL, Cinsiyet TEXT NOT NULL, "
            "Uyruk TEXT NOT NULL, TC_Kimlik TEXT NOT NULL, Passport_No TEXT NOT NULL, "
            "Dogum_Tarihi DATE NOT NULL, Telefon TEXT NOT NULL)"
        )
        reservation_cursor.execute(
            "CREATE TABLE IF NOT EXISTS ReservationNotes "
            "(ID INTEGER PRIMARY KEY, reservation_id TEXT NOT NULL, Note TEXT NOT NULL)"
        )
        reservation_cursor.execute("""
            CREATE TABLE IF NOT EXISTS folio_transactions (
                ID INTEGER PRIMARY KEY AUTOINCREMENT,
                reservation_id TEXT NOT NULL,
                room_number TEXT,
                transaction_type TEXT NOT NULL,
                department TEXT NOT NULL,
                amount REAL NOT NULL,
                currency TEXT NOT NULL,
                description TEXT,
                created_at TEXT NOT NULL
            )
        """)
        reservation_cursor.execute("""
            CREATE TABLE IF NOT EXISTS invoices (
                ID INTEGER PRIMARY KEY AUTOINCREMENT,
                reservation_id TEXT NOT NULL UNIQUE,
                invoice_number TEXT NOT NULL UNIQUE,
                customer_name TEXT NOT NULL,
                tax_number TEXT,
                address TEXT,
                total REAL NOT NULL,
                currency TEXT NOT NULL,
                issued_at TEXT NOT NULL
            )
        """)

        add_missing_columns(reservation_cursor, "reservation_no", [
            ("reservation_id", "TEXT"), ("Reservation_number", "TEXT"),
            ("Voucher_number", "TEXT"), ("Agency", "TEXT"),
        ])
        add_missing_columns(reservation_cursor, "Misafirler", [
            ("reservation_id", "TEXT"), ("M_Adi", "TEXT"), ("M_Soyadi", "TEXT"),
            ("Cinsiyet", "TEXT"), ("Uyruk", "TEXT"), ("TC_Kimlik", "TEXT"),
            ("Passport_No", "TEXT"), ("Dogum_Tarihi", "DATE"), ("Yas", "TEXT"),
        ])
        add_missing_columns(reservation_cursor, "giris_cikis_tarihleri", [
            ("reservation_id", "TEXT"), ("Misafir_ID", "INTEGER"),
            ("Check_In", "DATE"), ("T_DAY", "TEXT"), ("Check_Out", "DATE"),
        ])
        add_missing_columns(reservation_cursor, "rezervasyon", [
            ("reservation_id", "TEXT"), ("Oda_Tipi", "TEXT"),
            ("Oda_Sayisi", "TEXT"), ("Kisi_Sayisi", "TEXT"),
            ("Cocuk1", "TEXT"), ("Cocuk2", "TEXT"), ("Cocuk3", "TEXT"),
            ("Oda_No", "TEXT"), ("Pansiyon", "TEXT"), ("Fiyat", "TEXT"),
            ("Birim", "TEXT"), ("Oda_Kilit", "BOOLEAN"),
            ("Durum", "TEXT NOT NULL DEFAULT 'Rezervasyon'"),
            ("Check_Out_At", "TEXT"),
        ])
        add_missing_columns(reservation_cursor, "iletisim", [
            ("reservation_id", "TEXT"), ("Telefon", "TEXT"), ("Email", "TEXT"),
        ])
        add_missing_columns(reservation_cursor, "DigerMisafirler", [
            ("reservation_id", "TEXT"), ("Aktif", "BOOLEAN"),
            ("Sira_No", "INTEGER"), ("Ad", "TEXT"), ("Soyad", "TEXT"),
            ("Cinsiyet", "TEXT"), ("Uyruk", "TEXT"), ("TC_Kimlik", "TEXT"),
            ("Passport_No", "TEXT"), ("Dogum_Tarihi", "DATE"), ("Telefon", "TEXT"),
        ])
        add_missing_columns(reservation_cursor, "ReservationNotes", [
            ("reservation_id", "TEXT"), ("Note", "TEXT"),
        ])

        next_reservation_id = reservation_cursor.execute(
            """SELECT COALESCE(MAX(CAST(reservation_id AS INTEGER)), 999) + 1
               FROM reservation_no WHERE reservation_id IS NOT NULL AND TRIM(reservation_id) != ''"""
        ).fetchone()[0]
        missing_ids = reservation_cursor.execute(
            """SELECT ID FROM reservation_no
               WHERE reservation_id IS NULL OR TRIM(reservation_id)='' ORDER BY ID"""
        ).fetchall()
        for (row_id,) in missing_ids:
            reservation_cursor.execute(
                "UPDATE reservation_no SET reservation_id=? WHERE ID=?",
                (str(next_reservation_id), row_id),
            )
            next_reservation_id += 1

        for table_name in (
            "Misafirler", "giris_cikis_tarihleri", "rezervasyon", "iletisim", "ReservationNotes",
        ):
            reservation_cursor.execute(
                f"""UPDATE {table_name}
                    SET reservation_id=(
                        SELECT reservation_no.reservation_id
                        FROM reservation_no WHERE reservation_no.ID={table_name}.ID
                    )
                    WHERE (reservation_id IS NULL OR TRIM(reservation_id)='')
                      AND EXISTS (
                          SELECT 1 FROM reservation_no
                          WHERE reservation_no.ID={table_name}.ID
                      )"""
            )

        reservation_count = reservation_cursor.execute(
            "SELECT COUNT(*) FROM reservation_no"
        ).fetchone()[0]
        if reservation_count == 1:
            only_reservation_id = reservation_cursor.execute(
                "SELECT reservation_id FROM reservation_no LIMIT 1"
            ).fetchone()[0]
            reservation_cursor.execute(
                """UPDATE DigerMisafirler SET reservation_id=?
                   WHERE reservation_id IS NULL OR TRIM(reservation_id)=''""",
                (only_reservation_id,),
            )

def make_autocomplete_combobox(combobox, options, placeholder="Seçiniz"):
    option_list = sorted(set(options), key=str.casefold)
    combobox._autocomplete_options = option_list
    combobox._autocomplete_placeholder = placeholder
    combobox.configure(state="normal", values=option_list)

    if getattr(combobox, "_autocomplete_configured", False):
        return
    combobox._autocomplete_configured = True
    combobox.set(placeholder)

    def filter_countries(event):
        if event.keysym in {"Up", "Down", "Left", "Right", "Return", "Escape", "Tab"}:
            return

        typed_text = combobox.get()
        current_placeholder = combobox._autocomplete_placeholder
        if typed_text == current_placeholder:
            typed_text = ""
        if not typed_text:
            matches = combobox._autocomplete_options
        else:
            query = typed_text.casefold()
            starts_with = [
                option for option in combobox._autocomplete_options
                if option.casefold().startswith(query)
            ]
            contains = [
                option for option in combobox._autocomplete_options
                if query in option.casefold() and option not in starts_with
            ]
            matches = starts_with + contains

        combobox.configure(values=matches)
        if typed_text and matches and matches[0].casefold().startswith(typed_text.casefold()):
            suggestion = matches[0]
            combobox.set(suggestion)
            if suggestion.casefold() != typed_text.casefold():
                combobox.selection_range(len(typed_text), tk.END)
        else:
            combobox.set(typed_text)

    def restore_countries(_event=None):
        selected = combobox.get()
        combobox.configure(values=combobox._autocomplete_options)
        if selected:
            combobox.set(selected)

    def clear_placeholder(_event=None):
        if combobox.get() == combobox._autocomplete_placeholder:
            combobox.set("")

    def restore_placeholder(_event=None):
        if not combobox.get():
            combobox.set(combobox._autocomplete_placeholder)
        restore_countries()

    combobox.bind("<KeyRelease>", filter_countries, add="+")
    combobox.bind("<FocusIn>", clear_placeholder, add="+")
    combobox.bind("<FocusOut>", restore_placeholder, add="+")
    combobox.bind("<<ComboboxSelected>>", restore_countries, add="+")


def parse_date_input(value):
    value = value.strip()
    for date_format in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%d%m%Y"):
        try:
            return datetime.strptime(value, date_format).date()
        except ValueError:
            continue
    raise ValueError("Tarih GG/AA/YYYY biçiminde olmalı.")


def set_date_input(entry, value):
    if isinstance(value, (date, datetime)):
        parsed_date = value.date() if isinstance(value, datetime) else value
    else:
        parsed_date = parse_date_input(str(value))
    entry.delete(0, tk.END)
    entry.insert(0, parsed_date.strftime("%d/%m/%Y"))


def bind_date_slash_format(entry):
    def format_digits(digits):
        formatted_parts = [digits[:2]]
        if len(digits) > 2:
            formatted_parts.append(digits[2:4])
        if len(digits) > 4:
            formatted_parts.append(digits[4:])
        return "/".join(formatted_parts)

    def format_input(_event=None):
        cursor_position = entry.index(tk.INSERT)
        digits_before_cursor = sum(
            character.isdigit() for character in entry.get()[:cursor_position]
        )
        digits = "".join(character for character in entry.get() if character.isdigit())[:8]
        formatted = format_digits(digits)

        entry.delete(0, tk.END)
        entry.insert(0, formatted)
        cursor_text = format_digits(digits[:digits_before_cursor])
        entry.icursor(min(len(cursor_text), len(formatted)))

    def on_key_release(event):
        if event.keysym in {
            "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R",
            "Left", "Right", "Up", "Down", "Home", "End", "Tab", "Return",
        } or (event.keysym.lower() == "a" and event.state & 0x4):
            return
        format_input()

    entry.bind("<KeyRelease>", on_key_release, add="+")
    entry.bind("<FocusOut>", format_input, add="+")
    entry.bind("<<Paste>>", lambda _event: entry.after_idle(format_input), add="+")


initialize_databases()

user_login = tk.Tk()
user_login.title("User Login")
user_login.configure(bg='#f0f0f0')

conn = sqlite3.connect(USERS_DB)
cursor = conn.cursor()

cursor.execute(
    "CREATE TABLE IF NOT EXISTS users ("
    "id INTEGER PRIMARY KEY AUTOINCREMENT, "
    "username TEXT UNIQUE NOT NULL, "
    "password TEXT NOT NULL)"
)
conn.commit()

main_frame = tk.Frame(user_login, bg='#ffffff', padx=20, pady=20)
main_frame.pack(padx=50, pady=50)

label_hotel_name = tk.Label(main_frame, text="OTELSYS", font=("Arial", 30, "bold"), fg='#4caf50', bg="white")
label_hotel_name.pack(pady=(20, 10))

login_frame = tk.Frame(main_frame, bg="white")
login_frame.pack()

label_username = tk.Label(login_frame, text="Username:", bg='#ffffff')
label_username.grid(row=0, column=0, sticky='w')

entry_username = tk.Entry(login_frame)
entry_username.grid(row=0, column=1)

label_password = tk.Label(login_frame, text="Password:", bg='#ffffff')
label_password.grid(row=1, column=0, sticky='w')

entry_password = tk.Entry(login_frame, show="*")
entry_password.grid(row=1, column=1)


def authenticate_user(_=None):
    global logged_in
    if not logged_in:
        username = entry_username.get()
        password = entry_password.get()

        cursor.execute("SELECT id, password FROM users WHERE username=?", (username,))
        user = cursor.fetchone()
        password_valid = user is not None and verify_password(password, user[1])

        if password_valid:
            lbl_result.config(text="Giriş başarılı!", fg="white")
            logged_in = True  # Giriş başarılı olduğunda bayrağı True yap
            user_login.withdraw()
            open_hotel_management_interface()  # Giriş başarılı olduğunda yeni arayüzü açacak fonksiyon

        else:
            lbl_result.config(text="Geçersiz kullanıcı adı veya şifre!", fg="red")
    else:
        lbl_result.config(text="Zaten giriş yapılmış!", fg="orange")


def open_hotel_management_interface():
    main_screen = tk.Toplevel()
    main_screen.title("Otel Yönetim Sistemi")
    main_screen.geometry("1366x768")
    main_screen.state("zoomed")

    def close_application():
        conn.close()
        main_screen.destroy()
        user_login.destroy()

    main_screen.protocol("WM_DELETE_WINDOW", close_application)
    menu_bari = tk.Menu(main_screen)
    main_screen.config(menu=menu_bari)

    arrival_menu = tk.Menu(menu_bari, tearoff=0)
    arrival_menu.add_command(label="Arrivals")
    menu_bari.add_cascade(label="Arrivals", menu=arrival_menu)

    departures_menu = tk.Menu(menu_bari, tearoff=0)
    departures_menu.add_command(label="Departures")
    menu_bari.add_cascade(label="Departures", menu=departures_menu)

    reservations_menu = tk.Menu(menu_bari, tearoff=0)
    reservations_menu.add_command(label="New Reservation")
    reservations_menu.add_command(label="Search")
    menu_bari.add_cascade(label="Reservations")

    pm_menu = tk.Menu(menu_bari, tearoff=0)
    pm_menu.add_command(label="PM Accounts")
    menu_bari.add_cascade(label="PM Accounts")

    kasa_menu = tk.Menu(menu_bari, tearoff=0)
    kasa_menu.add_command(label="Kasa")
    menu_bari.add_cascade(label="Kasa", menu=kasa_menu)

    housekeeping_menu = tk.Menu(menu_bari, tearoff=0)
    housekeeping_menu.add_cascade(label="Housekeeping")
    housekeeping_menu.add_command(label="Odaları Temizle")
    menu_bari.add_cascade(label="Housekeeping", menu=housekeeping_menu)

    raporlar_menu = tk.Menu(menu_bari, tearoff=0)
    raporlar_menu.add_command(label="Housekeeping Reports")
    raporlar_menu.add_command(label="Occupancy Reports")
    raporlar_menu.add_command(label="Forecast Reports")
    menu_bari.add_cascade(label="Reports", menu=raporlar_menu)

    odeme_menu = tk.Menu(menu_bari, tearoff=0)
    odeme_menu.add_command(label="Ödeme Gir")  # odeme_gir_fonksiyonu yerine gerçek
    # fonksiyonunuzu ekleyin

    harcama_menu = tk.Menu(menu_bari, tearoff=0)
    harcama_menu.add_command(label="Harcama Gir")
    # harcama_gir_fonksiyonu yerine gerçek fonksiyonunuzu ekleyin

    menu_bari.add_cascade(label="Ödeme", menu=odeme_menu)
    menu_bari.add_cascade(label="Harcama", menu=harcama_menu)

    gun_sonu_menu = tk.Menu(menu_bari, tearoff=0)
    gun_sonu_menu.add_command(label="Gün Sonu İşlemleri")  # gün_sonu_fonksiyonu yerine gerçek fonksiyonunuzu
    # ekleyin
    menu_bari.add_cascade(label="Gün Sonu", menu=gun_sonu_menu)

    tree = None

    def gun_sonu_ekrani():
        global gun_sonu_ekrani
        gun_sonu_ekrani = tk.Tk()
        gun_sonu_ekrani.title("Gün Sonu Ekranı")
        gun_sonu_ekrani.geometry("1366x768")
        gun_sonu_ekrani.configure(bg="#b0c4dd")

        # Orta çerçeve
        center_frame = tk.Frame(gun_sonu_ekrani, bd=1, relief="ridge",
                                bg="#b0c4dd")  # 4 piksel kalınlığında ridge çerçeve ekledik
        center_frame.pack(pady=60)

        # Title frame
        title_frame = tk.Frame(center_frame, bg="#5181b8", highlightthickness=0)
        title_frame.grid(row=0, column=0, columnspan=2, pady=(10, 30), padx=10,
                         sticky="ew")  # Yalnızca yukarı kaydırmak için pady=(30, 10) kullanıldı

        # Gün Sonu İşlemi
        title_label = tk.Label(title_frame, text="Gün Sonu İşlemi", bg="#5181b8", fg="white",
                               font=("Arial", 14, "bold"))
        title_label.pack(pady=1)

        # Bugünün tarihi
        bugun_tarihi = date.today().strftime("%d-%m-%Y")
        bugun_tarihi_label = tk.Label(center_frame, text=f"Bugünün Tarihi: {bugun_tarihi}", bg="#b0c4dd")
        bugun_tarihi_label.grid(row=1, column=0, padx=10, sticky="w")

        # Program tarihi (bir önceki gün)
        onceki_gun = date.today() - timedelta(days=1)
        program_tarihi = onceki_gun.strftime("%d-%m-%Y")
        program_tarihi_label = tk.Label(center_frame, text=f"Program Tarihi: {program_tarihi}", bg="#b0c4dd")
        program_tarihi_label.grid(row=1, column=1, padx=10, sticky="e")

        # Seperator 1
        separator1 = ttk.Separator(center_frame, orient='horizontal')
        separator1.grid(row=2, columnspan=2, sticky="ew", pady=20)

        # CheckBox'lar
        check_boxes = [
            "Oda fiyatı sıfırsa durdur",
            "Peşin Folyo Balansı Sıfır Değilse Durdur!",
            "Checkout Olmuş Folyoları Kontrol Et!",
            "Gelmeyen Rezervasyonları İptal Et veya Yarına Al!",
            "CheckOut Olmamış Konaklayanları UZAT!",
            "Oda Değişim Planlarını İPTAL Et!"
        ]

        global row

        num_columns = 2
        row = 3
        for index, cb_text in enumerate(check_boxes):
            column = index % num_columns
            cb = tk.Checkbutton(center_frame, text=cb_text, bg="#b0c4dd")
            cb.grid(row=row, column=column, sticky="w", padx=10 if column == 0 else 0)
            if column == num_columns - 1:  # Eğer bir satır doldrums bir sonraki satıra geç
                row += 1

        # İkinci bölüm checkbox'larına biraz boşluk bırak
        row += 2  # İlk bölümün altından 2 boş satır bırak

        # Seperator 2
        separator2 = ttk.Separator(center_frame, orient='horizontal')
        separator2.grid(row=row, columnspan=2, sticky="ew", pady=10)

        # CheckBox'lar
        more_check_boxes = [
            "Cash Folyo Balansı kontrol ediliyor...",
            "Çıkış yapmış odaların balansı kontrol ediliyor...",
            "Giriş yapılmamış odalar ital listesine aktarılıyor...",
            "Çıkış yapılmamış konaklayan odalar uzatılıyor...",
            "Gün Detay bilgileri düzenleniyor...",
            "Oda fiyatları işleniyor...",
            "Giriş ve Folyo işlemleri yedekleniyor...",
            "Günlük Yönetim Raporları düzenleniyor...",
            "Gün Sonu Raporları hazırlanıyor",
            "Misafir Raporları transfer ediliyor."
        ]

        row += 1
        for cb_text in more_check_boxes:
            cb = tk.Checkbutton(center_frame, text=cb_text, bg="#b0c4dd")
            cb.grid(row=row, column=0, columnspan=2, sticky="w", padx=1)
            row += 1

        bugun_tarihi = None
        onceki_gun = None
        program_tarihi = None
        cb = None

        def tikle():
            global bugun_tarihi, onceki_gun, program_tarihi, cb
            # Checkboxları tek tek işaretleyelim
            for cb in checkboxes:
                cb.invoke()

            # İşlemler bittiğinde tarihleri güncelle
            bugun_tarihi = date.today().strftime("%d-%m-%Y")
            bugun_tarihi_label.config(text=f"Bugünün Tarihi: {bugun_tarihi}")

            onceki_gun = date.today() - timedelta(days=1)
            program_tarihi = onceki_gun.strftime("%d-%m-%Y")
            program_tarihi_label.config(text=f"Program Tarihi: {program_tarihi}")

        # Gün Sonu butonu
        gun_sonu_btn = tk.Button(gun_sonu_ekrani, text="Gün Sonu", command=tikle, fg="white", bg="#5181b8", width=40)
        gun_sonu_btn.pack(pady=(0, 0))

        checkboxes = [cb for cb in center_frame.winfo_children() if isinstance(cb, tk.Checkbutton)]

        return

    def oda_sec(oda_no, local_btn):
        print(f"Seçilen Oda: {oda_no}")

        # Seçilen odanın rezervasyon durumunu kontrol et
        if check_rezervasyon(oda_no):
            print("Rezervasyon var mı?", check_rezervasyon(oda_no))
            # Rezervasyon varsa buton rengini pembe yap
            _btn_color = "#ff00fd"
        else:
            # Rezervasyon yoksa buton rengini varsayılan renge ayarla
            _btn_color = "#807fff"

        local_btn.config(bg=_btn_color)

        # room_buttons'taki renk bilgisini güncelle
        for _btn_info in room_buttons.values():
            if _btn_info["button"] == local_btn:
                _btn_info["color"] = _btn_color
                break

    conn = None
    cursor = None

    def get_reservation_for_room(oda_no):
        with sqlite3.connect(RESERVATION_DB) as room_conn:
            rows = room_conn.execute(
                """SELECT COALESCE(NULLIF(r.reservation_id, ''), rn.reservation_id, CAST(r.ID AS TEXT)),
                          COALESCE(r.Durum, 'Rezervasyon'), r.Oda_No,
                          (SELECT g.Check_Out FROM giris_cikis_tarihleri g
                           WHERE g.reservation_id=COALESCE(NULLIF(r.reservation_id, ''), rn.reservation_id)
                              OR g.ID=r.ID ORDER BY g.ID DESC LIMIT 1)
                   FROM rezervasyon r
                   LEFT JOIN reservation_no rn ON rn.ID=r.ID
                   WHERE r.Oda_No=? AND COALESCE(r.Durum, 'Rezervasyon') != 'Check-out'
                   ORDER BY CASE COALESCE(r.Durum, 'Rezervasyon')
                       WHEN 'Check-in' THEN 0 ELSE 1 END, r.ID DESC""",
                (str(oda_no),),
            ).fetchall()
        for reservation_id, status, room_number, check_out in rows:
            if reservation_is_active(status, check_out):
                return reservation_id, status, room_number
        return None

    def reservation_is_active(status, check_out):
        if status == "Check-in":
            return True
        if status == "Check-out":
            return False
        try:
            return parse_date_input(str(check_out)) >= date.today()
        except (ValueError, TypeError, AttributeError):
            return True

    def check_rezervasyon(oda_no):
        return get_reservation_for_room(oda_no) is not None

    def refresh_room_buttons():
        with sqlite3.connect(RESERVATION_DB) as room_conn:
            rows = room_conn.execute(
                """SELECT r.Oda_No,
                          COALESCE(NULLIF(r.reservation_id, ''), rn.reservation_id, CAST(r.ID AS TEXT)),
                          COALESCE(r.Durum, 'Rezervasyon'),
                          (SELECT g.Check_Out FROM giris_cikis_tarihleri g
                           WHERE g.reservation_id=COALESCE(NULLIF(r.reservation_id, ''), rn.reservation_id)
                              OR g.ID=r.ID ORDER BY g.ID DESC LIMIT 1)
                   FROM rezervasyon r
                   LEFT JOIN reservation_no rn ON rn.ID=r.ID
                   ORDER BY r.ID"""
            ).fetchall()

        room_states = {}
        for room_no, reservation_id, status, check_out in rows:
            if not room_no or not reservation_is_active(status, check_out):
                continue
            current = room_states.get(str(room_no))
            if status == "Check-in" or current is None:
                room_states[str(room_no)] = (reservation_id, status)

        for room_no, info in room_buttons.items():
            state = room_states.get(str(room_no))
            if state is None:
                bg_color, fg_color = "#807fff", "white"
                info["reservation_id"] = None
                info["status"] = None
            elif state[1] == "Check-in":
                bg_color, fg_color = "#02fe04", "white"
                info["reservation_id"], info["status"] = state
            else:
                bg_color, fg_color = "#ff00fd", "white"
                info["reservation_id"], info["status"] = state
            info["button"].configure(bg=bg_color, fg=fg_color)
            info["color"] = bg_color
        refresh_dashboard_summary()

    def on_enter(event):
        event.widget.config()

    def on_leave(event):
        event.widget.config()

    def on_click(event):
        print("Button clicked:", event.widget.cget("text"))

    def create_button_frame(local_kasa):
        outer_frame = tk.Frame(local_kasa, bg="#7b869f", bd=1)
        button_frame = tk.Frame(outer_frame, bg="#5181b8", padx=175, pady=5)

        buttons = [
            "Yeni Fiş",
            "Düzenle",
            "Yenile",
            "Döviz Alış",
            "Döviz Satış",
            "Kasa Raporu",
            "Kasa Durum",
            "Not",
            "Kapat"
        ]

        for i, button_text in enumerate(buttons):
            label = tk.Label(button_frame, text=button_text, width=12, height=1, pady=5, bg="#5181b8", fg="white")
            label.pack(side=tk.LEFT, padx=5)
            label.bind("<Enter>", on_enter)
            label.bind("<Leave>", on_leave)
            label.bind("<Button-1>", on_click)

        outer_frame.pack()
        button_frame.pack(fill=tk.X)

        return outer_frame

    tree = None

    def create_treeview(local_kasa):
        global tree
        tree_frame = tk.Frame(local_kasa, bg="#b0c4dd", padx=10, pady=10)
        tree_frame.pack(fill=tk.BOTH, expand=True)

        columns = ("Kasa", "Departman", "Kullanıcı", "Tutar", "Döviz")

        tree = ttk.Treeview(tree_frame, columns=columns, show="headings", selectmode="browse")
        tree.pack(fill=tk.BOTH, expand=True)

        # Sütunları başlıklarıyla birlikte ayarla
        for col in columns:
            tree.heading(col, text=col)
            tree.column(col, anchor="center")

        # Verileri ekle
        data = [
            ("Cash", "Reception", "Azmi", "100", "USD"),
            ("Credit Card", "Reception", "Kenan", "2500", "TL"),
            ("City Ledger", "Reception", "Sırrı", "3000", "TL"),
        ]

        global row

        # Satırları farklı renklere boyayarak ayrım oluştur
        for i, row in enumerate(data):
            if i % 2 == 0:
                tree.insert("", "end", values=row, tags=("even",))
            else:
                tree.insert("", "end", values=row, tags=("odd",))

        # Renkleri tanımla
        tree.tag_configure("even", background="#f0f0f0")
        tree.tag_configure("odd", background="#ffffff")

        return tree_frame

    def kasa():
        global kasa
        kasa = tk.Toplevel()
        kasa.geometry("1366x768")
        kasa.title("Kasa")
        kasa.configure(bg="#b0c4dd")

        title_frame = tk.Frame(kasa, bg="#b0c4dd", padx=10, pady=10)
        title_frame.pack(fill=tk.X)
        button_frame = create_button_frame(kasa)
        button_frame.place()

        date_user_frame = tk.Frame(kasa, bg="#b0c4dd", padx=10, pady=40)
        date_user_frame.pack(fill=tk.X)

        date_label = tk.Label(date_user_frame, text="Tarih:", bg="#b0c4dd", font=("Arial", 10, "bold"))
        date_label.grid(row=0, column=0, padx=5, pady=5)

        def hide_calendar(_):
            calendar.place_forget()  # Takvimi gizle

        # Takvim çerçevesi oluşturma
        calendar = DateEntry(date_user_frame, width=12, background="#5181b8",
                             foreground='white', borderwidth=0,
                             date_pattern="dd/MM/yyyy")  # Gün/Ay/Yıl formatı
        calendar.grid(row=0, column=1, padx=5, pady=5)

        # Takvimi gizlemek için olay bağlama
        calendar.bind("<FocusOut>", hide_calendar)

        user_label = tk.Label(date_user_frame, text="Kullanıcı:", bg="#b0c4dd", font=("Arial", 10, "bold"))
        user_label.grid(row=0, column=2, padx=5, pady=5)

        user_combo = ttk.Combobox(date_user_frame, values=["Seçiniz", "Azmi", "Kenan", "Sırrı"], width=12)
        user_combo.grid(row=0, column=3, padx=5, pady=5)
        user_combo.current(0)

        treeview_frame = create_treeview(kasa)
        treeview_frame.pack(fill=tk.BOTH, expand=True)

    def oda_durum():

        room_type_to_numbers = {
            "ALL": [
                "100A", "100B", "100C", "100D",
                "101", "102", "103", "104", "105", "106", "107", "108", "109",
                "201", "202", "203", "204", "205", "206", "207", "208", "209",
                "301", "302", "303", "304", "305", "306", "307", "308", "309",
                "401", "402", "403", "404", "405", "406", "407", "408", "409",
                "501", "502", "503", "504", "505", "506", "507", "508", "509",
                "601A", "602B", "603C", "604D"
            ],

        }

        global_tab_cerc = None

        def create_table(local_tab_cerc, rows, columns):
            global global_tab_cerc
            global_tab_cerc = tab_cerc
            room_types = [
                ["STD", "100A"], ["STD", "100B"], ["STD", "100C"], ["SUIT", "100D"],
                ["SUIT", "101"], ["STUDIO", "102"], ["TWIN", "103"], ["STD", "104"],
                ["TWN", "105"], ["ECO", "106"], ["STD", "107"], ["ECO", "108"], ["ECO", "109"],
                ["STUDIO", "201"], ["STUDIO", "202"], ["TWN", "203"], ["STD", "204"], ["TWN", "205"],                ["ECO", "206"], ["STD", "207"], ["STD", "208"], ["QUAD", "209"], ["STUDIO", "301"],
                ["STUDIO", "201"], ["STUDIO", "302"], ["TWN", "303"], ["STD", "304"], ["TWN", "305"],
                ["ECO", "306"], ["STD", "307"], ["STD", "308"], ["QUAD", "309"], ["STUDIO", "401"],
                ["STUDIO", "402"], ["TWN", "403"], ["STD", "404"], ["TWN", "405"], ["ECO", "406"],
                ["STD", "407"], ["STD", "408"], ["QUAD", "409"], ["STUDIO", "501"], ["STUDIO", "502"],
                ["TWN", "503"], ["STD", "504"], ["TWN", "505"], ["ECO", "506"], ["STD", "507"], ["STD", "508"],
                ["ECO", "509"],
                ["PENTHOUSE", "601A"], ["STD", "602B"], ["STD", "603C"], ["SUIT", "604D"]
            ]

            for i in range(rows):
                for j in range(columns):
                    # Check In / Check Out sütunlarını daralt; tüm hücrelerin
                    # varsayılan yüksekliği aynı kalsın.
                    entry_width = 12 if j in (5, 6) else 20
                    entry = tk.Entry(local_tab_cerc, width=entry_width)
                    entry.grid(row=i + 1, column=j, padx=0, pady=0)

                    if j == 0 and i < len(room_types):
                        entry.insert(tk.END, room_types[i][0])
                        entry.config(state=tk.DISABLED, disabledbackground=entry.cget("background"),
                                     disabledforeground="black")

                    if j == 1 and i < len(room_types):
                        entry.insert(tk.END, room_types[i][1])
                        entry.config(state=tk.DISABLED, disabledbackground=entry.cget("background"),
                                     disabledforeground="black")

        oda_durumu = tk.Tk()
        oda_durumu.title("Oda Durum Tablosu")

        screen_width = 1366
        screen_height = 768

        oda_durumu.geometry(f"{screen_width}x{screen_height}")
        oda_durumu.configure(bg="#b0c4dd")

        button_frame = tk.Frame(oda_durumu, bd=2, relief=tk.GROOVE, bg="#b0c4dd")
        button_frame.pack(side=tk.TOP, fill=tk.X)

        temiz_button = tk.Button(button_frame, text="Temiz", bg="#5181b8", fg="white")
        temiz_button.pack(side=tk.LEFT, padx=5, pady=5)

        kirli_button = tk.Button(button_frame, text="Kirli", bg="#5181b8", fg="white")
        kirli_button.pack(side=tk.LEFT, padx=5, pady=5)

        dnd_button = tk.Button(button_frame, text="DND", bg="#5181b8", fg="white")
        dnd_button.pack(side=tk.LEFT, padx=5, pady=5)

        tumu_temiz_button = tk.Button(button_frame, text="Tümü Temiz", bg="#5181b8", fg="white")
        tumu_temiz_button.pack(side=tk.LEFT, padx=5, pady=5)

        def close_window():
            oda_durumu.destroy()

        kapat_button = tk.Button(button_frame, text="Kapat", bg="#5181b8", fg="white", command=close_window)
        kapat_button.pack(side=tk.LEFT, padx=5, pady=5)

        title_frame = tk.Frame(oda_durumu, bd=2, relief=tk.GROOVE, bg="#b0c4dd")
        title_frame.pack(side=tk.TOP, fill=tk.X, padx=12)  # padx değeriyle sağa doğru kaydırma yapılabilir

        labels = ["Oda Tipi", "Oda No", "Durum", "Kat Blok", "Kişi", "Check In", "Check Out", "Temiz", "Kirli",
                  "DND"]
        for idx, label in enumerate(labels):
            tk.Label(title_frame, text=label, width=17, relief=tk.RIDGE, bg="#5181b8", fg="white").grid(row=0,
                                                                                                        column=idx,
                                                                                                        padx=0,
                                                                                                        pady=2)

        table_outer_frame = tk.Frame(oda_durumu, bd=2, relief=tk.GROOVE)
        table_outer_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=9, pady=0)

        canvasi = tk.Canvas(table_outer_frame, bg="#b0c4dd")
        canvasi.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        tab_cerc = tk.Frame(canvasi, bg="#b0c4dd")
        canvasi.create_window((0, 0), window=tab_cerc, anchor="nw")

        scrollbar = tk.Scrollbar(table_outer_frame, orient=tk.VERTICAL, command=canvasi.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        canvasi.configure(yscrollcommand=scrollbar.set)
        canvasi.bind("<Configure>", lambda e: canvasi.configure(scrollregion=canvasi.bbox("all")))

        def on_mousewheel(event):
            canvasi.yview_scroll(int(-1 * (event.delta / 120)), "units")

        def on_configure(_):
            canvasi.configure(scrollregion=canvasi.bbox("all"))
            canvasi.bind_all("<MouseWheel>", on_mousewheel)  # Mouse wheel hareketini algılama

        tab_cerc.bind("<Configure>", on_configure)

        table_rows = 54
        table_columns = 10

        create_table(tab_cerc, table_rows, table_columns)

        oda_tipi_combo = ttk.Combobox(button_frame, values=list(room_type_to_numbers.keys()), state="readonly")
        oda_tipi_combo.pack(side=tk.LEFT, padx=5, pady=5)
        oda_tipi_combo.set("Oda Tipi")

        oda_no_combo = ttk.Combobox(button_frame, values=room_type_to_numbers["ALL"], state="readonly")
        oda_no_combo.pack(side=tk.LEFT, padx=5, pady=5)
        oda_no_combo.set("Oda No")

        durum_combo = ttk.Combobox(button_frame, values=["Temiz", "Kirli", "DND", "Satışa Kapalı", "Servis Dışı"],
                                   state="readonly")
        durum_combo.pack(side=tk.LEFT, padx=5, pady=5)
        durum_combo.set("Durum")

        oda_durumu.mainloop()

    conn = None
    cursor = None

    def open_payment_window(reservation_id=None):
        def submit_payment():
            room_no = selected_room.get()
            if reservation_id:
                active_reservation_id = str(reservation_id)
                with sqlite3.connect(RESERVATION_DB) as lookup_conn:
                    room_row = lookup_conn.execute(
                        "SELECT Oda_No FROM rezervasyon WHERE reservation_id=?",
                        (active_reservation_id,),
                    ).fetchone()
                room_no = room_row[0] if room_row else room_no
            else:
                room_reservation = get_reservation_for_room(room_no)
                active_reservation_id = room_reservation[0] if room_reservation else None
            if not active_reservation_id:
                messagebox.showwarning(
                    "Aktif rezervasyon yok",
                    "Ödeme eklemek için oda numarasına bağlı aktif bir rezervasyon olmalı.",
                    parent=payment_window,
                )
                return
            try:
                amount = float(entry_odeme_miktari.get().replace(",", "."))
                if amount <= 0:
                    raise ValueError
            except ValueError:
                messagebox.showwarning("Geçersiz tutar", "Pozitif bir ödeme tutarı girin.", parent=payment_window)
                return

            with sqlite3.connect(RESERVATION_DB) as payment_conn:
                payment_conn.execute(
                    """INSERT INTO folio_transactions
                       (reservation_id, room_number, transaction_type, department, amount,
                        currency, description, created_at)
                       VALUES (?, ?, 'Payment', ?, ?, ?, ?, ?)""",
                    (
                        active_reservation_id,
                        room_no,
                        selected_odeme_tipi.get(),
                        -amount,
                        selected_currency.get(),
                        entry_aciklama.get(),
                        datetime.now().isoformat(timespec="seconds"),
                    ),
                )
            refresh_dashboard_summary()
            payment_window.destroy()

        payment_window = tk.Toplevel(main_screen)
        payment_window.title("Payment")
        payment_window.geometry("300x250")
        payment_window.configure(bg="#b0c4dd")  # Arka plan rengi

        label_oda_no = tk.Label(payment_window, text="Oda Numarası:", bg="#b0c4dd")
        label_oda_no.grid(row=0, column=0, sticky='w')

        selected_room = tk.StringVar(payment_window)
        rooms_choices = ["100A", "100B", "100C", "100D",
                         "101", "102", "103", "104", "105", "106", "107", "108", "109",
                         "201", "202", "203", "204", "205", "206", "207", "208", "209",
                         "301", "302", "303", "304", "305", "306", "307", "308", "309",
                         "401", "402", "403", "404", "405", "406", "407", "408", "409",
                         "501", "502", "503", "504", "505", "506", "507", "508", "509",
                         "601A", "602B", "603C", "604D"]

        dropdown_room = ttk.Combobox(payment_window, textvariable=selected_room, values=rooms_choices)
        dropdown_room.grid(row=0, column=1, padx=10, pady=10)
        if reservation_id:
            with sqlite3.connect(RESERVATION_DB) as lookup_conn:
                room_row = lookup_conn.execute(
                    "SELECT Oda_No FROM rezervasyon WHERE reservation_id=?",
                    (str(reservation_id),),
                ).fetchone()
            if room_row:
                selected_room.set(room_row[0])

        label_odeme_tipi = tk.Label(payment_window, text="Ödeme Tipi:", bg="#b0c4dd")
        label_odeme_tipi.grid(row=1, column=0, sticky='w')

        selected_odeme_tipi = tk.StringVar(payment_window)
        odeme_tipi_choices = ["Cash", "Credit Card", "City Ledger"]

        dropdown_odeme_tipi = ttk.Combobox(payment_window, textvariable=selected_odeme_tipi,
                                           values=odeme_tipi_choices)
        dropdown_odeme_tipi.grid(row=1, column=1, padx=10, pady=10)

        label_odeme_miktari = tk.Label(payment_window, text="Ödeme Miktarı:", bg="#b0c4dd")
        label_odeme_miktari.grid(row=2, column=0, sticky='w')

        entry_odeme_miktari = tk.Entry(payment_window, width=23)
        entry_odeme_miktari.grid(row=2, column=1, padx=10, pady=10)

        label_currency = tk.Label(payment_window, text="Currency:", bg="#b0c4dd")
        label_currency.grid(row=3, column=0, sticky='w')

        selected_currency = tk.StringVar(payment_window)
        currency_choices = ["EUR", "USD", "TL", "GBP"]

        dropdown_currency = ttk.Combobox(payment_window, textvariable=selected_currency, values=currency_choices)
        dropdown_currency.grid(row=3, column=1, padx=10, pady=10)

        label_aciklama = tk.Label(payment_window, text="Açıklama:", bg="#b0c4dd")
        label_aciklama.grid(row=4, column=0, sticky='w')

        entry_aciklama = tk.Entry(payment_window, width=23)
        entry_aciklama.grid(row=4, column=1, padx=10, pady=10)

        btn_submit_payment = tk.Button(payment_window, text="Save", command=submit_payment, bg='#5281b9',
                                       fg="white", width=21)

        btn_submit_payment.grid(row=6, columnspan=2, pady=10, sticky='e')

    def misafir_ekrani_olustur():
        global conn, cursor
        conn = sqlite3.connect(RESERVATIONS_DB)
        cursor = conn.cursor()

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS new_guest (
                aktif TEXT,
                sira_no TEXT,
                ad TEXT,
                soyad TEXT,
                cinsiyet TEXT,
                uyruk TEXT,
                tc_kimlik INTEGER,
                passport_no TEXT,
                dogum_tarihi TEXT,
                telefon TEXT
            )
        ''')

        def misafir_verilerini_al():
            # Rezervasyon ekranındaki gerekli verileri al
            aktif = "Yes" if aktif_var.get() else "No"
            sira_no = combo_sira_no.get()
            ad = entry_ad.get()
            soyad = entry_soyad.get()
            cinsiyet = combo_cinsiyet.get()
            uyruk = combo_uyruk.get()
            tc_kimlik = entry_tc_kimlik.get()
            passport_no = entry_passport_no.get()
            dogum_tarihi = combo_dogum_tarihi.get()
            telefon = entry_telefon.get()

            # Verileri demet olarak döndür
            return aktif, sira_no, ad, soyad, cinsiyet, uyruk, tc_kimlik, passport_no, dogum_tarihi, telefon

        def misafir_verilerini_kaydet(misafir_verileri):
            cursor.execute('''
                INSERT INTO new_guest (aktif, sira_no, ad, soyad, cinsiyet, uyruk, tc_kimlik, passport_no, 
                dogum_tarihi, telefon)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''', misafir_verileri)

        def misafiri_veri_tabanina_kaydet():
            reservation_data = misafir_verilerini_al()  # Rezervasyon verilerini al
            misafir_verilerini_kaydet(reservation_data)  # Verileri veritabanına kaydet
            messagebox.showinfo("Success", "Reservation saved successfully!")
            # Kaydetme işlemi başarılı olduğunda iletişim kutusu gösterilsin

            conn.commit()
            conn.close()

        misafir_ekrani = tk.Tk()
        misafir_ekrani.title("Misafir Ekle")
        misafir_ekrani.geometry("1105x150")
        misafir_ekrani.configure(bg="#b0c4dd")  # Arka plan rengi

        # Menü bar
        menubar = tk.Menu(misafir_ekrani)
        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Save")
        file_menu.add_command(label="Close", command=misafir_ekrani.destroy)
        menubar.add_cascade(label="File", menu=file_menu)
        misafir_ekrani.config(menu=menubar)

        # Reservasyon No ve Voucher No
        lbl_aktif = tk.Label(misafir_ekrani, text="Aktif", bg="#b0c4dd")
        lbl_aktif.grid(row=0, column=0)

        # Checkbutton ile Aktif durumunu seçme
        aktif_var = tk.BooleanVar()
        check_aktif = tk.Checkbutton(misafir_ekrani, variable=aktif_var, onvalue=True, offvalue=False)
        check_aktif.grid(row=1, column=0)

        lbl_sira_no = tk.Label(misafir_ekrani, text="Sıra No", bg="#b0c4dd")
        lbl_sira_no.grid(row=0, column=1)

        # Combobox ile otomatik sıra numarası seçimi
        sira_numaralari = [str(i) for i in range(1, 101)]  # 1'den 100'e kadar otomatik sıra numaraları
        combo_sira_no = ttk.Combobox(misafir_ekrani, values=sira_numaralari, state="readonly")
        combo_sira_no.current(0)  # Varsayılan olarak ilk sırayı seç
        combo_sira_no.grid(row=1, column=1)
        combo_sira_no.configure(width=4)

        lbl_ad = tk.Label(misafir_ekrani, text="Ad", bg="#b0c4dd")
        lbl_ad.grid(row=0, column=2)
        entry_ad = tk.Entry(misafir_ekrani, width=23)
        entry_ad.grid(row=1, column=2)

        lbl_soyad = tk.Label(misafir_ekrani, text="Soyad", bg="#b0c4dd")
        lbl_soyad.grid(row=0, column=3)
        entry_soyad = tk.Entry(misafir_ekrani, width=23)
        entry_soyad.grid(row=1, column=3)

        lbl_cinsiyet = tk.Label(misafir_ekrani, text="Cinsiyet", bg="#b0c4dd")
        lbl_cinsiyet.grid(row=0, column=4)

        # Combobox ile cinsiyet seçimi
        cinsiyet_secenekleri = ["Seçiniz", "Erkek", "Kadın"]
        combo_cinsiyet = ttk.Combobox(misafir_ekrani, values=cinsiyet_secenekleri, state="readonly")
        combo_cinsiyet.current(0)  # Varsayılan olarak ilk cinsiyeti seç
        combo_cinsiyet.grid(row=1, column=4)
        combo_cinsiyet.configure(width=9)

        def uyruk_secildi(_):
            secilen_uyruk = combo_uyruk.get()
            if secilen_uyruk == "Türkiye":  # Eğer seçili ülke Türkiye ise
                entry_passport_no.configure(state='disabled')  # Passport No entry'sini devre dışı bırak
            else:
                entry_passport_no.configure(state='normal')  # Değilse normale al

        lbl_uyruk = tk.Label(misafir_ekrani, text="Uyruk", bg="#b0c4dd")
        lbl_uyruk.grid(row=0, column=5)

        # Combobox ile ülke seçimi
        ulkeler = [country.name for country in pycountry.countries]
        combo_uyruk = ttk.Combobox(misafir_ekrani)
        combo_uyruk.grid(row=1, column=5)
        combo_uyruk.bind("<<ComboboxSelected>>",
                         uyruk_secildi)  # Combobox seçimi değiştiğinde uyruk_secildi fonksiyonunu çağır
        make_autocomplete_combobox(combo_uyruk, ulkeler)

        lbl_tc_kimlik = tk.Label(misafir_ekrani, text="Tc Kimlik", bg="#b0c4dd")
        lbl_tc_kimlik.grid(row=0, column=6)
        entry_tc_kimlik = tk.Entry(misafir_ekrani, width=23)
        entry_tc_kimlik.grid(row=1, column=6)

        lbl_passport_no = tk.Label(misafir_ekrani, text="Passport No", bg="#b0c4dd")
        lbl_passport_no.grid(row=0, column=7)
        entry_passport_no = tk.Entry(misafir_ekrani, width=23)
        entry_passport_no.grid(row=1, column=7)
        entry_passport_no.config(state=tk.DISABLED)  # Passport No entry'sini devre dışı bırak

        lbl_dogum_tarihi = tk.Label(misafir_ekrani,
                                    text=f"Doğum Tarihi: {dt.datetime.now().strftime('%d/%m/%Y')}", bg="#b0c4dd")
        lbl_dogum_tarihi.grid(row=0, column=8)

        combo_dogum_tarihi = DateEntry(misafir_ekrani, width=20, background='darkblue', foreground='white',
                                       borderwidth=2, date_pattern='dd/mm/yyyy')
        combo_dogum_tarihi.grid(row=1, column=8)
        combo_dogum_tarihi.configure(width=10)

        lbl_telefon = tk.Label(misafir_ekrani, text="Telefon", bg="#b0c4dd")
        lbl_telefon.grid(row=0, column=9)
        entry_telefon = tk.Entry(misafir_ekrani, width=15)
        entry_telefon.grid(row=1, column=9)

        save_button = tk.Button(misafir_ekrani, text="Save", command=misafiri_veri_tabanina_kaydet,
                                bg='#4caf50', fg='white', width=10, height=1)
        save_button.grid(row=5, column=9)

        misafir_ekrani.mainloop()

    conn = sqlite3.connect(RESERVATION_DB)
    cursor = conn.cursor()

    def get_last_reservation_id():
        # Veritabanına bağlan
        connection = sqlite3.connect(RESERVATION_DB)
        _cursor = connection.cursor()

        # En son rezervasyon ID'sini sorgula
        _cursor.execute("SELECT MAX(CAST(reservation_id AS INTEGER)) FROM reservation_no")
        last_reservation_id = _cursor.fetchone()[0]

        connection.close()

        # Eğer veritabanında rezervasyon ID yoksa, 1000 olarak başlat
        if last_reservation_id is None:
            return 1000
        else:
            return int(last_reservation_id) + 1

    def get_reservation_data(reservation_id):
        print(f"Fetching data for reservation_id: {reservation_id}")
        try:            # Fetch data from reservation_no table
            cursor.execute("SELECT * FROM reservation_no WHERE reservation_id=?", (reservation_id,))
            reservation_data = cursor.fetchone()

            if reservation_data is not None:
                print(f"Result from reservation_no table for reservation_id {reservation_id}: {reservation_data}")
                return reservation_data
            else:
                print(f"Warning: No data found for reservation_id {reservation_id}")
                return None
        except Exception as e:
            print(f"Error fetching reservation data: {e}")
            return None

    def get_guest_data(reservation_id):
        try:
            cursor.execute("SELECT * FROM misafirler WHERE reservation_id=?", (reservation_id,))
            result = cursor.fetchone()
            print(f"Result from misafirler table for reservation ID {reservation_id}: {result}")

            if result is None:
                print(f"Warning: No data found for reservation ID {reservation_id} in misafirler table")

            return result
        except Exception as e:
            print(f"Error fetching guest data: {e}")
            return None

    def get_contact_info(reservation_id):
        try:
            cursor.execute("SELECT * FROM iletisim WHERE reservation_id=?", (reservation_id,))
            result = cursor.fetchone()
            print(f"Result from iletisim table for reservation ID {reservation_id}: {result}")

            if result is None:
                print(f"Warning: No data found for reservation ID {reservation_id} in iletisim table")

            return result
        except Exception as e:
            print(f"Error fetching contact info: {e}")
            return None

    def get_date_data(reservation_id):
        try:
            cursor.execute("SELECT * FROM giris_cikis_tarihleri WHERE reservation_id=?", (reservation_id,))
            result = cursor.fetchone()
            print(f"Result from giris_cikis_tarihleri table for reservation ID {reservation_id}: {result}")

            if result is None:
                print(f"Warning: No data found for reservation ID {reservation_id} in giris_cikis_tarihleri table")

            return result
        except Exception as e:
            print(f"Error fetching date data: {e}")
            return None

    def get_reservation_notes(reservation_id):
        try:
            cursor.execute("SELECT * FROM ReservationNotes WHERE reservation_id=?", (reservation_id,))
            result = cursor.fetchone()
            print(f"Result from ReservationNotes table for reservation ID {reservation_id}: {result}")

            if result is None:
                print(f"Warning: No data found for reservation ID {reservation_id} in ReservationNotes table")

            return result
        except Exception as e:
            print(f"Error fetching reservation notes: {e}")
            return None

    def get_reservation_info(reservation_id):
        try:
            cursor.execute("SELECT * FROM rezervasyon WHERE reservation_id=?", (reservation_id,))
            result = cursor.fetchone()
            print(f"Result from rezervasyon table for reservation ID {reservation_id}: {result}")

            if result is None:
                print(f"Warning: No data found for reservation ID {reservation_id} in rezervasyon table")

            return result
        except Exception as e:
            print(f"Error fetching reservation info: {e}")
            return None

    def format_details_message(reservation_data, guest_data, date_data, contact_info, reservation_notes,
                               reservation_info):
        if reservation_data and guest_data and date_data and contact_info and reservation_notes and reservation_info:
            formatted_message = f"reservation_id: {reservation_data[1]}\n" \
                                f"Reservation No: {reservation_data[2]}\n" \
                                f"Voucher No: {reservation_data[3]}\n" \
                                f"Agency: {reservation_data[4]}\n" \
                                f"M.Adi: {guest_data[2]}\n" \
                                f"M.Soyadi: {guest_data[3]}\n" \
                                f"Cinsiyet: {guest_data[4]}\n" \
                                f"Uyruk: {guest_data[5]}\n" \
                                f"TC Kimlik: {guest_data[6]}\n" \
                                f"Passport No: {guest_data[7]}\n" \
                                f"Doğum Tarihi: {guest_data[8]}\n" \
                                f"Yaş: {guest_data[9]}\n" \
                                f"CheckIn: {date_data[3]}\n" \
                                f"T.Gun: {date_data[4]}\n" \
                                f"CheckOut: {date_data[5]}\n" \
                                f"Oda Tipi: {reservation_info[2]}\n" \
                                f"Oda Sayısı: {reservation_info[3]}\n" \
                                f"Kişi Sayısı: {reservation_info[4]}\n" \
                                f"Çocuk 1: {reservation_info[5]}\n" \
                                f"Çocuk 2: {reservation_info[6]}\n" \
                                f"Çocuk 3: {reservation_info[7]}\n" \
                                f"Oda No: {reservation_info[8]}\n" \
                                f"Pansiyon: {reservation_info[9]}\n" \
                                f"Fiyat: {reservation_info[10]}\n" \
                                f"Birim: {reservation_info[11]}\n" \
                                f"Oda Kilitli: {reservation_info[12]}\n" \
                                f"Telefon: {contact_info[2]}\n" \
                                f"Email: {contact_info[3]}\n" \
                                f"Note: {reservation_notes[2]}\n"
            return formatted_message

        else:
            return "Failed to retrieve complete reservation details."

    def open_details_window(reservation_id, tree):
        global checkbox_var     

        # Rezervasyon ID'sini al
        reservation_id_counter = get_last_reservation_id()
        if reservation_id in (None, ""):
            reservation_id = str(reservation_id_counter)

        details_window = tk.Toplevel(main_screen)
        details_window.title("New Reservation")
        details_window.geometry("1366x768")
        details_window.configure(bg="#b0c4dd")

        # Entry ve Combobox widget'larını oluştur
        ad_entry = tk.Entry(details_window)
        soyad_entry = tk.Entry(details_window)
        gender_combobox = ttk.Combobox(details_window)
        nationality_combobox = ttk.Combobox(details_window)
        tc_entry = tk.Entry(details_window)
        passport_entry = tk.Entry(details_window)
        birth_date_combobox = ttk.Combobox(details_window)
        age_entry = tk.Entry(details_window)

        room_type_combobox = ttk.Combobox(details_window)
        entry_oda_sayisi = tk.Entry(details_window)
        entry_kisi_sayisi = tk.Entry(details_window)
        entry_cocuk1 = tk.Entry(details_window)
        entry_cocuk2 = tk.Entry(details_window)
        entry_cocuk3 = tk.Entry(details_window)
        room_combobox = ttk.Combobox(details_window)
        pension_combobox = ttk.Combobox(details_window)
        entry_fiyat = tk.Entry(details_window)
        currency_combobox = ttk.Combobox(details_window)

        # Veritabanına bağlanma veya oluşturma
        conn = sqlite3.connect(RESERVATION_DB)
        cursor = conn.cursor()

        try:
            # İlgili rezervasyon verilerini getir
            reservation_data = get_reservation_data(reservation_id)

            # Eğer rezervasyon verisi varsa, ekranda göster
            if reservation_data:
                # Burada ekranda gösterme işlemlerini yapabilirsiniz
                # Örneğin, print() fonksiyonu ile verileri consolable yazdırabilirsiniz
                print("Reservation Data:", reservation_data)
            else:
                print("No data found for reservation ID:", reservation_id)
        except Exception as e:
            print("Error fetching reservation data:", e)

        tree3 = ttk.Treeview(details_window)

        reservation_id_var = tk.StringVar(value=str(reservation_id))

        def save_to_database():
            global conn, cursor, reservation_id_var

            try:
                birth_date_value = parse_date_input(birth_date_combobox.get())
                check_in_value = parse_date_input(check_in_entry.get())
                check_out_value = parse_date_input(check_out_entry.get())
            except ValueError:
                messagebox.showwarning(
                    "Geçersiz Tarih",
                    "Tarihleri GG/AA/YYYY biçiminde girin (ör. 03/12/2026).",
                    parent=details_window,
                )
                return

            # Veritabanına bağlanma veya oluşturma
            conn = sqlite3.connect(RESERVATION_DB)
            cursor = conn.cursor()

            # reservation_no tablosunu oluştur
            cursor.execute('''
                      CREATE TABLE IF NOT EXISTS reservation_no (
                          ID INTEGER PRIMARY KEY,
                          reservation_id TEXT NOT NULL,
                          Reservation_number TEXT NOT NULL,
                          Voucher_number TEXT NOT NULL,
                          Agency TEXT NOT NULL
                      );
                  ''')

            # Misafirler tablosunu oluşturma
            cursor.execute('''CREATE TABLE IF NOT EXISTS Misafirler (
                                  ID INTEGER PRIMARY KEY,
                                  reservation_id TEXT NOT NULL,
                                  M_Adi TEXT NOT NULL,
                                  M_Soyadi TEXT NOT NULL,
                                  Cinsiyet TEXT NOT NULL,
                                  Uyruk TEXT NOT NULL,
                                  TC_Kimlik TEXT NOT NULL,
                                  Passport_No TEXT NOT NULL,
                                  Dogum_Tarihi DATE NOT NULL,
                                  Yas TEXT NOT NULL
                              )''')

            # Giriş-Çıkış Tarihleri Tablosu oluşturma
            cursor.execute('''CREATE TABLE IF NOT EXISTS giris_cikis_tarihleri (
                                  ID INTEGER PRIMARY KEY,
                                  reservation_id TEXT NOT NULL,
                                  Misafir_ID INTEGER REFERENCES Misafirler(ID),
                                  Check_In DATE NOT NULL,
                                  T_DAY TEXT NOT NULL,
                                  Check_Out DATE NOT NULL
                              )''')

            # Rezervasyon tablosunu oluşturma
            cursor.execute('''CREATE TABLE IF NOT EXISTS rezervasyon (
                                  ID INTEGER PRIMARY KEY,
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
                                  Oda_Kilit BOOLEAN NOT NULL DEFAULT 0,
                                  Durum TEXT NOT NULL DEFAULT 'Rezervasyon'
                              )''')

            # İletişim Bilgileri Tablosu Oluşturma
            cursor.execute('''CREATE TABLE IF NOT EXISTS iletisim (
                                  ID INTEGER PRIMARY KEY,
                                  reservation_id TEXT NOT NULL,
                                  Telefon TEXT NOT NULL,
                                  Email TEXT NOT NULL
                              )''')

            # Diğer Misafirler Tablosu Oluşturma
            cursor.execute('''CREATE TABLE IF NOT EXISTS DigerMisafirler (
                                  ID INTEGER PRIMARY KEY,
                                  reservation_id TEXT NOT NULL,
                                  Aktif BOOLEAN NOT NULL DEFAULT 0,
                                  Sira_No INTEGER NOT NULL,
                                  Ad TEXT NOT NULL,
                                  Soyad TEXT NOT NULL,
                                  Cinsiyet TEXT NOT NULL,
                                  Uyruk TEXT NOT NULL,
                                  TC_Kimlik TEXT NOT NULL,
                                  Passport_No TEXT NOT NULL,
                                  Dogum_Tarihi DATE NOT NULL,
                                  Telefon TEXT NOT NULL
                              )''')

            # Misafir Notları Tablosu oluşturma
            cursor.execute('''CREATE TABLE IF NOT EXISTS ReservationNotes (
                                  ID INTEGER PRIMARY KEY,
                                  reservation_id TEXT NOT NULL,
                                  Note TEXT NOT NULL
                              )''')

            # Kullanıcıdan bilgileri alalım
            reservation_number = entry_reservation_number.get()
            voucher_number = entry_voucher_number.get()
            agency = agency_combobox.get()

            cursor.execute(
                "SELECT ID FROM reservation_no WHERE reservation_id=?",
                (reservation_id,),
            )
            existing_reservation = cursor.fetchone()
            base_id = existing_reservation[0] if existing_reservation else None
            existing_status = None
            if existing_reservation:
                status_row = cursor.execute(
                    "SELECT Durum FROM rezervasyon WHERE reservation_id=?",
                    (reservation_id,),
                ).fetchone()
                existing_status = status_row[0] if status_row else None
                for table_name in (
                    "reservation_no", "Misafirler", "giris_cikis_tarihleri",
                    "rezervasyon", "iletisim", "ReservationNotes",
                ):
                    cursor.execute(
                        f"DELETE FROM {table_name} WHERE reservation_id=?",
                        (reservation_id,),
                    )

            if base_id is None:
                cursor.execute(
                    '''INSERT INTO reservation_no (reservation_id, Reservation_number, Voucher_number, Agency)
                       VALUES (?, ?, ?, ?)''',
                    (reservation_id, reservation_number, voucher_number, agency),
                )
                base_id = cursor.lastrowid
            else:
                cursor.execute(
                    '''INSERT INTO reservation_no
                       (ID, reservation_id, Reservation_number, Voucher_number, Agency)
                       VALUES (?, ?, ?, ?, ?)''',
                    (base_id, reservation_id, reservation_number, voucher_number, agency),
                )

            # Kullanıcıdan bilgileri alalım
            m_adi = ad_entry.get()
            m_soyadi = soyad_entry.get()
            cinsiyet = gender_combobox.get()
            uyruk = nationality_combobox.get()
            tc_kimlik = tc_entry.get()
            passport_no = passport_entry.get()
            dogum_tarihi = birth_date_value.strftime("%d/%m/%Y")
            yas = age_entry.get()

            # Misafirler tablosuna veri ekleme
            cursor.execute('''INSERT INTO Misafirler (ID, reservation_id, M_Adi, M_Soyadi, Cinsiyet, Uyruk, TC_Kimlik,
                               Passport_No, Dogum_Tarihi, Yas) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                           (base_id, reservation_id, m_adi, m_soyadi, cinsiyet, uyruk, tc_kimlik, passport_no,
                            dogum_tarihi, yas))

            # Kullanıcıdan bilgileri alalım
            misafir_id = base_id
            check_in = check_in_value.isoformat()
            t_gun = t_day_entry.get()
            check_out = check_out_value.isoformat()

            # Giriş-Çıkış Tarihleri Tablosuna veri ekleme
            cursor.execute(
                '''INSERT INTO giris_cikis_tarihleri
                   (ID, reservation_id, Misafir_ID, Check_In, T_DAY, Check_Out)
                   VALUES (?, ?, ?, ?, ?, ?)''',
                (base_id, reservation_id, misafir_id, check_in, t_gun, check_out))

            # Kullanıcıdan bilgileri alalım
            oda_tipi = room_type_combobox.get()
            oda_sayisi = entry_oda_sayisi.get()

            if oda_sayisi is not None and oda_sayisi.isdigit():
                oda_sayisi = int(oda_sayisi)
            else:
                oda_sayisi = 1

            kisi_sayisi = entry_kisi_sayisi.get()
            if kisi_sayisi is not None and kisi_sayisi.isdigit():
                kisi_sayisi = int(kisi_sayisi)
            else:
                kisi_sayisi = 1

            cocuk1 = entry_cocuk1.get()
            if cocuk1 is not None and cocuk1.isdigit():
                cocuk1 = int(cocuk1)
            else:
                cocuk1 = 0

            cocuk2 = entry_cocuk2.get()
            if cocuk2 is not None and cocuk2.isdigit():
                cocuk2 = int(cocuk2)
            else:
                cocuk2 = 0

            cocuk3 = entry_cocuk3.get()
            if cocuk3 is not None and cocuk3.isdigit():
                cocuk3 = int(cocuk3)
            else:
                cocuk3 = 0

            oda_no = room_combobox.get()

            pansiyon = pension_combobox.get()

            fiyat = entry_fiyat.get()
            if fiyat is not None and fiyat.isdigit():
                fiyat = int(fiyat)

            birim = currency_combobox.get()

            oda_kilit = checkbox_var.get()
            if oda_kilit is not None:
                oda_kilit = bool(oda_kilit)
            else:
                oda_kilit = False
            reservation_status = existing_status or ("Check-in" if oda_kilit else "Rezervasyon")
            cursor.execute('''INSERT INTO rezervasyon
               (ID, reservation_id, Oda_Tipi, Oda_Sayisi, Kisi_Sayisi, Cocuk1, Cocuk2, Cocuk3,
                Oda_No, Pansiyon, Fiyat, Birim, Oda_Kilit, Durum)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                           (base_id, reservation_id, oda_tipi, oda_sayisi, kisi_sayisi,
                            cocuk1, cocuk2, cocuk3, oda_no, pansiyon, fiyat, birim,
                            oda_kilit, reservation_status))

            # Kullanıcıdan bilgileri alalım
            telefon = phone_entry.get()
            email = email_entry.get()

            # İletişim Bilgileri tablosuna veri ekleme
            cursor.execute(
                '''INSERT INTO iletisim (ID, reservation_id, Telefon, Email)
                   VALUES (?, ?, ?, ?)''',
                (base_id, reservation_id, telefon, email))

            # Kullanıcıdan bilgileri alalım
            entered_text = text_input.get("1.0", "end-1c")

            # Misafir Notları tablosuna veri ekleme
            cursor.execute('''INSERT INTO ReservationNotes (ID, reservation_id, Note)
                              VALUES (?, ?, ?)''',
                           (base_id, reservation_id, entered_text))

            for guest_item in tree2.get_children():
                guest_values = tree2.item(guest_item, "values")
                guest_active = tree2.item(guest_item, "text") == "Evet"
                if str(guest_item).startswith("pending-"):
                    cursor.execute(
                        """INSERT INTO DigerMisafirler
                           (reservation_id, Aktif, Sira_No, Ad, Soyad, Cinsiyet, Uyruk,
                            TC_Kimlik, Passport_No, Dogum_Tarihi, Telefon)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (reservation_id, guest_active, *guest_values),
                    )
                    guest_id = str(cursor.lastrowid)
                    tree2.delete(guest_item)
                    tree2.insert(
                        "",
                        "end",
                        iid=guest_id,
                        text="Evet" if guest_active else "Hayır",
                        values=guest_values,
                    )

            # Veritabanı değişikliklerini kaydetme ve bağlantıyı kapatma
            conn.commit()
            conn.close()
            refresh_room_buttons()
            canvas.after_idle(center_dashboard)

        # En üstte bir section oluşturma
        top_section = tk.Frame(details_window, borderwidth=2, relief="ridge", bg="#b0c4dd", padx=5, pady=5)
        top_section.pack(fill="x", padx=1, pady=1)
        details_window.update_idletasks()  # Pencere boyutunu almak için güncelle

        # Section içindeki label ve entry'ler
        label_reservation_id = tk.Label(top_section, text="Reservation ID:", bg="#b0c4dd")
        label_reservation_id.grid(row=0, column=1, padx=5, pady=5, sticky="w")

        entry_reservation_id = tk.Entry(top_section, bg='white', state='disabled', textvariable=reservation_id_var)
        entry_reservation_id.grid(row=0, column=2, padx=5, pady=5, sticky="w")

        label_reservation_number = tk.Label(top_section, text="Reservation Number:", bg="#b0c4dd")
        label_reservation_number.grid(row=0, column=3, padx=5, pady=5, sticky="w")

        entry_reservation_number = tk.Entry(top_section, bg='white')
        entry_reservation_number.grid(row=0, column=4, padx=5, pady=5, sticky="w")

        # İkinci label ve entry
        label_voucher_number = tk.Label(top_section, text="Voucher Number:", bg="#b0c4dd")
        label_voucher_number.grid(row=0, column=5, padx=5, pady=5, sticky="w")

        entry_voucher_number = tk.Entry(top_section, bg='white')
        entry_voucher_number.grid(row=0, column=6, padx=5, pady=5, sticky="w")

        # Acentelerin listesi
        agencies = [
            "ONLINE",
            "BOOKING",
            "EXPEDIA",
            "WALKIN",
            "AGODA",
            "WEB",
            "TELEFON"
        ]

        # Son label ve entry
        label_agency = tk.Label(top_section, text="Agency:", bg="#b0c4dd")
        label_agency.grid(row=0, column=8, padx=5, pady=5, sticky="w")

        agency_combobox = ttk.Combobox(top_section, values=agencies)
        agency_combobox.grid(row=0, column=9, padx=5, pady=5, sticky="w")
        make_autocomplete_combobox(agency_combobox, agencies, placeholder="")

        top_section.grid_columnconfigure(6, weight=1)  # Boşluk için bir sütun oluştur

        # Ana sekme (Notebook)
        notebook = ttk.Notebook(details_window)
        notebook.pack(fill='both')

        # Ana sekmenin içindeki sekme (Reservation)
        reservation_tab = ttk.Frame(notebook)
        notebook.add(reservation_tab, text='Reservation')

        data = [("M.Adı:", "M.Soyadı:"), ("Cinsiyet:", "Uyruk:"),
                ("TC Kimlik: ", "Passport No:"), ("D.Tarihi:", "Yaş:")]

        upper_frame = tk.Frame(details_window, borderwidth=2, relief="ridge", bg="#b0c4dd")
        upper_frame.pack(side="top", fill="both")

        right_frame = tk.Frame(upper_frame, borderwidth=1, relief="ridge", bg="#b0c4dd")
        right_frame.pack(side="right", fill="both")

        entry_frame = tk.Frame(upper_frame, borderwidth=1, relief="ridge", bg="#b0c4dd")
        entry_frame.pack(side="left", fill="both", expand=True)

        widths = [20, 20, 5, 5, 5, 5, 5, 5]

        for i, labels in enumerate(data):
            for j, label_text in enumerate(labels):
                label = tk.Label(entry_frame, text=label_text, bg="#b0c4dd")
                label.grid(row=j, column=i * 2, padx=8, pady=10, sticky="w")

                def calculate_age(_):
                    try:
                        birth_date = parse_date_input(birth_date_combobox.get())
                    except ValueError:
                        return

                    today = date.today()
                    age = today.year - birth_date.year - (
                        (today.month, today.day) < (birth_date.month, birth_date.day)
                    )
                    age_entry.delete(0, tk.END)
                    age_entry.insert(0, str(age))

                if label_text == "Cinsiyet:":
                    genders = ["Erkek", "Kadın"]
                    gender_combobox = ttk.Combobox(entry_frame, width=widths[j])
                    gender_combobox.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")
                    make_autocomplete_combobox(gender_combobox, genders)

                elif label_text == "Uyruk:":
                    nationalities = [country.name for country in pycountry.countries]
                    nationality_combobox = ttk.Combobox(entry_frame, width=widths[j])
                    nationality_combobox.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")
                    make_autocomplete_combobox(nationality_combobox, nationalities)

                elif label_text == "M.Adı:":
                    ad_entry = tk.Entry(entry_frame, width=widths[j])
                    ad_entry.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")

                elif label_text == "M.Soyadı:":
                    soyad_entry = tk.Entry(entry_frame, width=widths[j])
                    soyad_entry.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")

                elif label_text == "TC Kimlik: ":
                    tc_entry = tk.Entry(entry_frame, width=widths[j])
                    tc_entry.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")

                elif label_text == "Passport No:":
                    passport_entry = tk.Entry(entry_frame, width=widths[j])
                    passport_entry.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")

                elif label_text == "D.Tarihi:":
                    birth_date_combobox = tk.Entry(entry_frame, width=12)
                    birth_date_combobox.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")
                    birth_date_combobox.insert(0, date.today().strftime("%d/%m/%Y"))
                    bind_date_slash_format(birth_date_combobox)
                    birth_date_combobox.bind("<FocusOut>", calculate_age)
                    birth_date_combobox.bind("<Return>", calculate_age)

                else:
                    age_entry = tk.Entry(entry_frame, width=widths[j])
                    age_entry.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")

        # Sağdaki frame'in içeriği (değişmemiş)
        def update_days(_):
            try:
                check_in_date = parse_date_input(check_in_entry.get())
                check_out_date = parse_date_input(check_out_entry.get())
            except ValueError:
                return

            t_day_entry.delete(0, "end")
            t_day_entry.insert(0, str((check_out_date - check_in_date).days))

        check_in_label = tk.Label(right_frame, text="CheckIn:", bg="#b0c4dd")
        check_in_label.grid(row=0, column=0, padx=5, pady=5, sticky="w")
        check_in_entry = tk.Entry(right_frame, width=12)
        check_in_entry.grid(row=0, column=1, padx=5, pady=5, sticky="w")
        check_in_entry.insert(0, date.today().strftime("%d/%m/%Y"))

        check_in_time_label = tk.Label(right_frame, text="Saat:", bg="#b0c4dd")
        check_in_time_label.grid(row=0, column=2, padx=5, pady=5, sticky="w")

        # Saat seçimi için bir Combobox oluşturuyoruz, önceden seçili olarak 14:00
        hours = [str(i).zfill(2) for i in range(24)]
        minutes = [str(i).zfill(2) for i in range(0, 60, 15)]
        default_time = "14:00"

        time_combobox = ttk.Combobox(right_frame,
                                     values=[f"{hour}:{minute}" for hour in hours for minute in minutes],
                                     width=8)
        time_combobox.set(default_time)
        time_combobox.grid(row=0, column=3, padx=5, pady=5, sticky="w")
        time_combobox.configure(state="disabled", foreground="black", background="white")  # Saat kitleme
        check_in_entry.bind("<FocusOut>", update_days)
        check_in_entry.bind("<Return>", update_days)

        t_day_label = tk.Label(right_frame, text="T. Gün:", bg="#b0c4dd")
        t_day_label.grid(row=1, column=0, padx=5, pady=5, sticky="w")
        t_day_entry = tk.Entry(right_frame, width=5)
        t_day_entry.grid(row=1, column=1, padx=5, pady=5, sticky="w")

        check_out_label = tk.Label(right_frame, text="CheckOut:", bg="#b0c4dd")
        check_out_label.grid(row=2, column=0, padx=5, pady=5, sticky="w")
        check_out_entry = tk.Entry(right_frame, width=12)
        check_out_entry.grid(row=2, column=1, padx=5, pady=5, sticky="w")
        check_out_entry.insert(0, (date.today() + timedelta(days=1)).strftime("%d/%m/%Y"))
        check_out_entry.bind("<FocusOut>", update_days)
        check_out_entry.bind("<Return>", update_days)
        update_days(None)

        check_out_time_label = tk.Label(right_frame, text="Saat:", bg="#b0c4dd")
        check_out_time_label.grid(row=2, column=2, padx=5, pady=5, sticky="w")

        # Check-out için saat seçimi Combobox'u, önceden seçili olarak 12:00
        hours = [str(i).zfill(2) for i in range(24)]
        minutes = [str(i).zfill(2) for i in range(0, 60, 15)]
        default_time = "12:00"

        check_out_time_combobox = ttk.Combobox(right_frame,
                                               values=[f"{hour}:{minute}" for hour in hours for minute in
                                                       minutes],
                                               width=8)
        check_out_time_combobox.set(default_time)
        check_out_time_combobox.grid(row=2, column=3, padx=5, pady=5, sticky="w")
        check_out_time_combobox.configure(state="disabled", foreground="black", background="white")

        # Oda tipleri listesi
        room_types = [
            "ECO",
            "STD",
            "TWN",
            "STUDIO",
            "SUIT",
            "QUAD",
            "PENTHOUSE"
        ]

        def room_choices(_):
            selected_room = room_combobox.get()
            print(f"Seçilen oda numarası: {selected_room}")

        def room_selected(_):
            if checkbox_var.get() == 1:  # Checkbox işaretlendiyse
                room_combobox.configure(state="disabled")
            else:
                room_combobox.configure(state="normal")

        def room_type_selected(_):
            selected_room_type = room_type_combobox.get()
            room_numbers = room_type_to_numbers.get(selected_room_type, [])
            make_autocomplete_combobox(room_combobox, room_numbers, placeholder="")
            room_combobox.set(room_numbers[0] if room_numbers else '')  # İlk oda numarasını seç

        def remove_selected():
            for item_id in tree2.selection():
                if not str(item_id).startswith("pending-"):
                    with sqlite3.connect(RESERVATION_DB) as guest_conn:
                        guest_conn.execute(
                            "DELETE FROM DigerMisafirler WHERE ID=? AND reservation_id=?",
                            (item_id, str(reservation_id)),
                        )
                tree2.delete(item_id)
            refresh_dashboard_summary()

        def activate_selected_guest():
            for item_id in tree2.selection():
                tree2.item(item_id, text="Evet")
                if not str(item_id).startswith("pending-"):
                    with sqlite3.connect(RESERVATION_DB) as guest_conn:
                        guest_conn.execute(
                            """UPDATE DigerMisafirler SET Aktif=1
                               WHERE ID=? AND reservation_id=?""",
                            (item_id, str(reservation_id)),
                        )
            refresh_dashboard_summary()

        def add_guest():
            guest_window = tk.Toplevel(details_window)
            guest_window.title("Misafir Ekle")
            guest_window.configure(bg="#b0c4dd")
            guest_labels = (
                "Sıra No", "Adı", "Soyadı", "Cinsiyet", "Uyruk",
                "Tc Kimlik", "Passport No", "D. Tarihi", "Telefon",
            )
            guest_entries = []
            for row_index, label in enumerate(guest_labels):
                tk.Label(guest_window, text=label, bg="#b0c4dd").grid(
                    row=row_index, column=0, sticky="w", padx=8, pady=4
                )
                entry = tk.Entry(guest_window, width=28)
                entry.grid(row=row_index, column=1, padx=8, pady=4)
                guest_entries.append(entry)

            def add_to_reservation():
                values = [entry.get().strip() for entry in guest_entries]
                if not values[1] or not values[2]:
                    messagebox.showwarning(
                        "Eksik bilgi", "Misafirin adı ve soyadı zorunludur.", parent=guest_window
                    )
                    return
                try:
                    values[0] = int(values[0] or len(tree2.get_children()) + 1)
                except ValueError:
                    messagebox.showwarning(
                        "Geçersiz sıra", "Sıra numarası sayısal olmalıdır.", parent=guest_window
                    )
                    return
                guest_iid = f"pending-{len(tree2.get_children())}-{datetime.now().timestamp()}"
                tree2.insert("", "end", iid=guest_iid, text="Hayır", values=values)
                guest_window.destroy()

            tk.Button(
                guest_window,
                text="Listeye Ekle",
                command=add_to_reservation,
                bg="#5281b9",
                fg="white",
            ).grid(row=len(guest_labels), column=0, columnspan=2, pady=10)

        room_type_to_numbers = {

            "ALL": ["100A", "100B", "100C", "100D",

                    "101", "102", "103", "104", "105", "106", "107", "108", "109",

                    "201", "202", "203", "204", "205", "206", "207", "208", "209",

                    "301", "302", "303", "304", "305", "306", "307", "308", "309",

                    "401", "402", "403", "404", "405", "406", "407", "408", "409",

                    "501", "502", "503", "504", "505", "506", "507", "508", "509",

                    "601A", "602B", "603C", "604D"],

            "ECO": ["106", "108", "109", "206", "306", "406", "506", "509", "105", "106", "107", "108", "109"],

            "STD": ["100A", "100B", "100C", "104", "107", "204", "207", "208", "304", "307", "308", "404", "407", "408",
                    "502B", "603C"],

            "TWN": ["103", "105", "203", "205", "303", "305", "403", "405", "503", "505"],

            "STUDIO": ["102", "201", "202", "301", "302", "401", "402", "401", "502"],

            "SUIT": ["100D", "101", "604D"],

            "QUAD": ["209", "309", "409"],

            "PENTHOUSE": ["601A"]
        }

        # Alt kısım için giriş kutuları
        bottom_frame = tk.Frame(details_window, borderwidth=2, relief="ridge", bg="#b0c4dd")
        bottom_frame.pack(side="top", fill="both")

        widths_bottom = [10, 5, 5, 2, 2, 2, 6, 10, 10, 10]
        labels_bottom = ["Oda Tipi", "Oda Sayısı", "Kişi", "Çocuk", "Çocuk", "Çocuk", "Oda No",
                         "Pansiyon", "Fiyat", "Birim"]

        labels_bottom = ["Oda Tipi", "Oda Sayısı", "Kişi Sayısı", "Çocuk 1", "Çocuk 2", "Çocuk 3", "Oda No", "Pansiyon",
                         "Fiyat", "Birim"]

        room_info = {}

        for i, label_text in enumerate(labels_bottom):
            label = tk.Label(bottom_frame, text=label_text, bg="#b0c4dd")
            label.grid(row=0, column=i, padx=5, pady=5, sticky="w")

            if label_text == "Oda Tipi":
                room_types = list(room_type_to_numbers.keys())
                room_type_combobox = ttk.Combobox(bottom_frame, values=room_types)
                room_type_combobox.grid(row=1, column=i, padx=5, pady=5, sticky="w")
                room_type_combobox.bind("<<ComboboxSelected>>", room_type_selected)
                make_autocomplete_combobox(room_type_combobox, room_types, placeholder="")
                room_info[label_text] = room_type_combobox  # Sözlüğe ekleyin

            elif label_text == "Oda No":
                room_combobox = ttk.Combobox(bottom_frame, width=8)
                room_combobox.grid(row=1, column=i, padx=5, pady=5, sticky="w")
                make_autocomplete_combobox(room_combobox, [], placeholder="")

                checkbox_var = tk.IntVar()  # Odayı Kitleyen işlem                room_lock_checkbox = tk.Checkbutton(bottom_frame, text="Odayı Kitle", bg="#b0c4dd",
                                                    variable=checkbox_var)
                room_lock_checkbox.grid(row=0, column=11, columnspan=len(labels_bottom), padx=5, pady=10)

                room_combobox.bind("<<ComboboxSelected>>", room_choices)

                # Oda Tipini kitleyen Fonksiyon
                def lock_room_combobox():
                    if checkbox_var.get() == 1:  # Eğer "Odayı Kitle" seçili ise
                        room_type_combobox.configure(state="disabled", foreground="black", background="white")
                    else:
                        room_type_combobox.configure(state="normal")  # Oda Tipi Combobox'ını aç

                # "Odayı Kitle" butonunun durumunu izle
                checkbox_var.trace_add(
                    "write",
                    lambda *args: [room_selected(None), lock_room_combobox()],
                )

                # Oda Tipi Combobox'ını kilitle veya aç
                lock_room_combobox()

                room_info[label_text] = room_combobox  # Sözlüğe ekleyin

            elif label_text == "Çocuk 1":
                entry_cocuk1 = tk.Entry(bottom_frame, width=widths_bottom[i])
                entry_cocuk1.grid(row=1, column=i, padx=5, pady=5, sticky="w")
                room_info[label_text] = entry_cocuk1  # Sözlüğe ekleyin

            elif label_text == "Çocuk 2":
                entry_cocuk2 = tk.Entry(bottom_frame, width=widths_bottom[i])
                entry_cocuk2.grid(row=1, column=i, padx=5, pady=5, sticky="w")
                room_info[label_text] = entry_cocuk2  # Sözlüğe ekleyin

            elif label_text == "Çocuk 3":
                entry_cocuk3 = tk.Entry(bottom_frame, width=widths_bottom[i])
                entry_cocuk3.grid(row=1, column=i, padx=5, pady=5, sticky="w")
                room_info[label_text] = entry_cocuk3  # Sözlüğe ekleyin

            elif label_text == "Oda Sayısı":  # Yeni eklenen kısım
                entry_oda_sayisi = tk.Entry(bottom_frame, width=widths_bottom[i])
                entry_oda_sayisi.grid(row=1, column=i, padx=5, pady=5, sticky="w")
                room_info[label_text] = entry_oda_sayisi  # Sözlüğe ekleyin

            elif label_text == "Kişi Sayısı":  # Yeni eklenen kısım
                entry_kisi_sayisi = tk.Entry(bottom_frame, width=widths_bottom[i])
                entry_kisi_sayisi.grid(row=1, column=i, padx=5, pady=5, sticky="w")
                room_info[label_text] = entry_kisi_sayisi  # Sözlüğe ekleyin

            elif label_text == "Pansiyon":
                pension_options = ["BB", "RO"]
                pension_combobox = ttk.Combobox(bottom_frame)
                pension_combobox.grid(row=1, column=i, padx=5, pady=5, sticky="w")
                make_autocomplete_combobox(pension_combobox, pension_options)
                room_info[label_text] = pension_combobox  # Sözlüğe ekleyin

            elif label_text == "Fiyat":  # Yeni eklenen kısım
                entry_fiyat = tk.Entry(bottom_frame, width=widths_bottom[i])
                entry_fiyat.grid(row=1, column=i, padx=5, pady=5, sticky="w")
                room_info[label_text] = entry_fiyat  # Sözlüğe ekleyin

            elif label_text == "Birim":
                currency_options = ["TL", "EUR", "USD", "GBP"]
                currency_combobox = ttk.Combobox(bottom_frame)
                currency_combobox.grid(row=1, column=i, padx=5, pady=5, sticky="w")
                make_autocomplete_combobox(currency_combobox, currency_options, placeholder="")
                room_info[label_text] = currency_combobox  # Sözlüğe ekleyin

            else:
                entry = tk.Entry(bottom_frame, width=widths_bottom[i])
                entry.grid(row=1, column=i, padx=5, pady=5, sticky="w")
                room_info[label_text] = entry  # Sözlüğe ekleyin

        # Döngü ile bütün bilgileri görüntüle
        for label_text, widget in room_info.items():
            if label_text == "Oda No":
                print(f"{label_text}: {widget.get()} (Oda Kilitli: {checkbox_var.get() == 1})")
            else:
                print(f"{label_text}: {widget.get()}")

        # Entry widget'larının genişlikleri
        entry_height = 1
        payment_button = tk.Button(
            bottom_frame,
            text="Ön Ödeme",
            height=entry_height,
            command=lambda: open_payment_window(reservation_id),
        )
        payment_button.grid(row=1, column=11, columnspan=len(labels_bottom), padx=5, pady=10)

        # Ana sekme (Notebook)
        notebook = ttk.Notebook(details_window)
        notebook.pack(side="top", fill='both')

        # Ana sekmenin içindeki sekme (Reservation)
        contact_tab = ttk.Frame(notebook)
        notebook.add(contact_tab, text='Contact')

        # Misafir İletişim Tabı
        contact_frame = tk.Frame(contact_tab, borderwidth=2, relief="ridge", bg="#b0c4dd")
        contact_frame.pack(side="top", fill="both")

        phone_label = tk.Label(contact_frame, text="Telefon:", bg="#b0c4dd")
        phone_label.grid(row=0, column=0, padx=(5, 10), pady=20, sticky="e")

        phone_entry = tk.Entry(contact_frame, width=30)
        phone_entry.grid(row=0, column=1, padx=(0, 50), pady=20)

        email_label = tk.Label(contact_frame, text="Email:", bg="#b0c4dd")
        email_label.grid(row=0, column=2, padx=(740, 10), pady=20, sticky="e")

        email_entry = tk.Entry(contact_frame, width=30)
        email_entry.grid(row=0, column=3, padx=(0, 50), pady=20)

        # Other Guests (Notebook)
        notebook = ttk.Notebook(details_window)
        notebook.pack(fill='both')

        # Other Guests Tabı
        ek_misafir_tabi = ttk.Frame(notebook)
        notebook.add(ek_misafir_tabi, text='Other Guests')

        # Odadaki diğer misafirler
        diger_misafirler = tk.Frame(ek_misafir_tabi, borderwidth=2, relief="ridge", bg="#b0c4dd")
        diger_misafirler.pack(side="top", fill="both")

        tree2 = ttk.Treeview(diger_misafirler, style="Treeview")
        style = ttk.Style()
        style.configure("Treeview", background="white")  # Beyaz arka plan rengi

        tree2["columns"] = ("Sıra No", "Adı", "Soyadı", "Cinsiyet", "Uyruk", "Tc Kimlik", "Passport No",
                            "D. Tarihi", "Telefon")

        # Column tanımları
        tree2.column("#0", width=100)
        tree2.column("Sıra No", width=120)
        tree2.column("Adı", width=120)
        tree2.column("Soyadı", width=120)
        tree2.column("Cinsiyet", width=120)
        tree2.column("Uyruk", width=100)
        tree2.column("Tc Kimlik", width=120)
        tree2.column("Passport No", width=120)
        tree2.column("D. Tarihi", width=120)
        tree2.column("Telefon", width=120)

        # Column başlıkları
        tree2.heading("#0", text="Aktif")
        tree2.heading("Sıra No", text="Sıra No")
        tree2.heading("Adı", text="Adı")
        tree2.heading("Soyadı", text="Soyadı")
        tree2.heading("Cinsiyet", text="Cinsiyet")
        tree2.heading("Uyruk", text="Uyruk")
        tree2.heading("Tc Kimlik", text="Tc Kimlik")
        tree2.heading("Passport No", text="Passport No")
        tree2.heading("D. Tarihi", text="D. Tarihi")
        tree2.heading("Telefon", text="Telefon")

        # Treeview'i ekrana yerleştirme
        tree2.grid(row=0, column=0, padx=5, pady=5, sticky="w")
        # Yüksekliği sadece üç satır yapma
        tree2["height"] = 3
        with sqlite3.connect(RESERVATION_DB) as guest_conn:
            saved_guests = guest_conn.execute(
                """SELECT ID, Aktif, Sira_No, Ad, Soyad, Cinsiyet, Uyruk,
                          TC_Kimlik, Passport_No, Dogum_Tarihi, Telefon
                   FROM DigerMisafirler WHERE reservation_id=? ORDER BY Sira_No""",
                (str(reservation_id),),
            ).fetchall()
        for guest in saved_guests:
            tree2.insert(
                "",
                "end",
                iid=str(guest[0]),
                text="Evet" if guest[1] else "Hayır",
                values=guest[2:],
            )

        selected_item = tree.selection() if tree is not None else ()

        if selected_item:
            item = tree.item(selected_item[0])
            __reservation_id = item.get("values", (None,))[0]

            print(f"Double-clicked on a reservation with ID: {__reservation_id}")

        button_frame = tk.Frame(diger_misafirler, bg="#b0c4dd")
        button_frame.grid(row=0, column=1, padx=10, pady=10, sticky="w")
        button_frame.grid_columnconfigure(0, minsize=10)  # Sütun 0'un minimum genişliğini ayarla

        ekle_button = tk.Button(button_frame, text="Yeni", command=add_guest)
        ekle_button.grid(row=0, column=0, padx=(0, 0), pady=(5, 2), sticky="w")
        ekle_button.configure(width=10, bg="white")

        degistir_button = tk.Button(button_frame, text="Ekle", command=activate_selected_guest)
        degistir_button.grid(row=1, column=0, padx=(0, 0), pady=2, sticky="w")
        degistir_button.configure(width=10, bg="white")

        cikar_button = tk.Button(button_frame, text="Çıkar", command=remove_selected)
        cikar_button.grid(row=2, column=0, padx=(0, 0), pady=(2, 5), sticky="w")
        cikar_button.configure(width=10, bg="white")

        # Notes (Notebook)
        notebook = ttk.Notebook(details_window)
        notebook.pack(fill='both')

        # Notes Tabı
        notes_tab = ttk.Frame(notebook)
        notebook.add(notes_tab, text='Notes')

        # Aracı çubuk için bir frame oluşturma ve notes_tab içine yerleştirme
        toolbar_frame = tk.Frame(notes_tab, bg="#b0c4dd")
        toolbar_frame.pack(side="top", fill="x")

        # Ana frame oluşturma
        notes_frame = tk.Frame(toolbar_frame, bg="#b0c4dd")
        notes_frame.grid(row=0, column=0)

        # Frame for text input and scrollbar
        text_frame = tk.Frame(toolbar_frame, bg="#b0c4dd")
        text_frame.grid(row=0, column=0)

        # Metin giriş alanı (Notes)
        text_input = tk.Text(text_frame, height=5, width=156)
        text_input.grid(row=0, column=0, padx=5, pady=5)

        # Dikey Scrollbar
        vertical_scroll = tk.Scrollbar(text_frame, command=text_input.yview)
        vertical_scroll.grid(row=0, column=1, sticky='ns')
        text_input['yscrollcommand'] = vertical_scroll.set

        # Aracı çubuk için bir frame oluşturma
        toolbar_frame = tk.Frame(details_window, bg="#b0c4dd")
        toolbar_frame.pack(side="top", fill="x")

        # Butonları oluşturma: Save, Print, Cancel
        save_button = Button(toolbar_frame, text="Save", width=10, bg='#5281b9', fg="white",
                             command=save_to_database)
        save_button.pack(side="left", padx=10, pady=5)

        print_button = Button(toolbar_frame, text="Print", width=10, bg="#5281b9", fg="white")
        print_button.pack(side="left", padx=10, pady=5)

        print_button = Button(
            toolbar_frame,
            text="Check In",
            width=10,
            bg="#5281b9",
            fg="white",
            command=lambda: check_in_reservation(reservation_id),
        )
        print_button.pack(side="left", padx=10, pady=5)

        checkout_button = Button(
            toolbar_frame,
            text="Check Out",
            width=10,
            bg="#5281b9",
            fg="white",
            command=lambda: check_out_reservation(reservation_id),
        )
        checkout_button.pack(side="left", padx=10, pady=5)

        posting_button = Button(
            toolbar_frame,
            text="Posting",
            width=10,
            bg="#5281b9",
            fg="white",
            command=lambda: open_posting_window(reservation_id),
        )
        posting_button.pack(side="left", padx=10, pady=5)

        cancel_button = Button(
            toolbar_frame,
            text="Cancel",
            width=10,
            bg="#5281b9",
            fg="white",
            command=details_window.destroy,
        )
        cancel_button.pack(side="right", padx=10, pady=5)

        # Ayırıcı çizgi oluşturma
        separator = ttk.Separator(details_window, orient="horizontal")
        separator.pack(side="bottom", fill="x")

        # Veritabanına bağlanma veya oluşturma
        conn = sqlite3.connect(RESERVATION_DB)
        cursor = conn.cursor()

        # Veritabanından rezervasyon verilerini çekme
        reservation_data = get_reservation_data(reservation_id)
        guest_data = get_guest_data(reservation_id)
        date_data = get_date_data(reservation_id)
        contact_info = get_contact_info(reservation_id)
        reservation_notes = get_reservation_notes(reservation_id)
        reservation_info = get_reservation_info(reservation_id)

        # Kontrol etmek için her bir veri var mı diye bakalım
        if all(data is not None for data in
               (reservation_data, guest_data, date_data, contact_info, reservation_notes, reservation_info)):

            # Her şey yolunda, bilgileri yerleştirelim
            entry_reservation_id.insert(0, reservation_id)
            entry_reservation_number.insert(0, reservation_data[2])
            entry_voucher_number.insert(0, reservation_data[3])
            agency_combobox.set(reservation_data[4])

            data = [("M.Adı:", "M.Soyadı:"), ("Cinsiyet:", "Uyruk:"),
                    ("TC Kimlik: ", "Passport No:"), ("D.Tarihi:", "Yaş:")]

            for i, labels in enumerate(data):
                for j, label_text in enumerate(labels):
                    if label_text == "M.Adı:":
                        ad_entry = tk.Entry(entry_frame, width=widths[j])
                        ad_entry.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")
                        ad_entry.insert(0, guest_data[2])  # İlgili giriş alanına veriyi yerleştir

                    elif label_text == "M.Soyadı:":
                        soyad_entry = tk.Entry(entry_frame, width=widths[j])
                        soyad_entry.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")
                        soyad_entry.insert(0, guest_data[3])

                    elif label_text == "Cinsiyet:":
                        genders = ["Erkek", "Kadın"]
                        gender_combobox = ttk.Combobox(entry_frame, width=widths[j])
                        gender_combobox.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")
                        make_autocomplete_combobox(gender_combobox, genders)
                        gender_combobox.set(guest_data[4])

                    elif label_text == "Uyruk:":
                        nationalities = [country.name for country in pycountry.countries]
                        nationality_combobox = ttk.Combobox(entry_frame, width=widths[j])
                        nationality_combobox.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")
                        make_autocomplete_combobox(nationality_combobox, nationalities)
                        nationality_combobox.set(guest_data[5])

                    elif label_text == "TC Kimlik: ":
                        tc_entry = tk.Entry(entry_frame, width=widths[j])
                        tc_entry.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")
                        tc_entry.insert(0, guest_data[6])

                    elif label_text == "Passport No:":
                        passport_entry = tk.Entry(entry_frame, width=widths[j])
                        passport_entry.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")
                        passport_entry.insert(0, guest_data[7])

                    elif label_text == "D.Tarihi:":
                        birth_date_combobox = tk.Entry(entry_frame, width=12)
                        birth_date_combobox.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")
                        set_date_input(birth_date_combobox, guest_data[8])
                        bind_date_slash_format(birth_date_combobox)

                    else:
                        age_entry = tk.Entry(entry_frame, width=widths[j])
                        age_entry.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")
                        age_entry.insert(0, guest_data[9])

            set_date_input(check_in_entry, date_data[3])
            t_day_entry.insert(0, date_data[4])
            set_date_input(check_out_entry, date_data[5])

            phone_entry.insert(0, contact_info[2])
            email_entry.insert(0, contact_info[3])

            text_input.insert("1.0", reservation_notes[2])

            # Döngü ile her bir veriyi yerleştir
            for label_text, widget in room_info.items():
                if label_text == "Oda Tipi":
                    widget.set(reservation_info[2])
                    room_type_selected(None)
                elif label_text == "Oda Sayısı":
                    widget.insert(0, reservation_info[3])
                elif label_text == "Kişi Sayısı":
                    widget.insert(0, reservation_info[4])
                elif label_text == "Çocuk 1":
                    widget.insert(0, reservation_info[5])
                elif label_text == "Çocuk 2":
                    widget.insert(0, reservation_info[6])
                elif label_text == "Çocuk 3":
                    widget.insert(0, reservation_info[7])
                elif label_text == "Oda No":
                    widget.set(reservation_info[8])
                elif label_text == "Pansiyon":
                    widget.set(reservation_info[9])
                elif label_text == "Fiyat":
                    widget.insert(0, reservation_info[10])
                elif label_text == "Birim":
                    widget.set(reservation_info[11])
                # Oda Kilitli checkbox'unu ekleyin
                elif label_text == "Oda Kilitli":
                    room_lock_checkbox = tk.Checkbutton(entry_frame, text="Oda Kilitli", variable=checkbox_var)
                    room_lock_checkbox.grid(row=0, column=11, columnspan=len(labels_bottom), padx=5, pady=10)
                    if reservation_info[12]:  # Eğer oda kilidi bilgisi True ise (seçili ise)
                        room_lock_checkbox.select()  # Checkbox'u seçili yap
                    else:
                        room_lock_checkbox.deselect()  # Değilse seçili olmayan duruma getir

            conn.close()
        elif reservation_id not in (None, ""):
            messagebox.showwarning("Warning", "Failed to retrieve complete reservation details.")

        def focus_name_on_first_tab(_event):
            details_window.unbind("<Tab>", first_tab_binding)
            ad_entry.focus_set()
            return "break"

        first_tab_binding = details_window.bind("<Tab>", focus_name_on_first_tab)
        details_window.after_idle(entry_reservation_number.focus_set)

        def open_posting_window(reservation_id=None):
            def submit_posting():
                oda_no = selected_room.get()
                department = selected_department.get()
                revenue = selected_revenue.get()
                currency = selected_currency.get()
                currency_amount = entry_currency_amount.get()
                tl_amount = entry_tl_amount.get()
                aciklama = entry_aciklama.get()

                active_reservation_id = str(reservation_id) if reservation_id else None
                if not active_reservation_id:
                    room_reservation = get_reservation_for_room(oda_no)
                    active_reservation_id = room_reservation[0] if room_reservation else None
                if not active_reservation_id:
                    messagebox.showwarning(
                        "Aktif rezervasyon yok",
                        "Posting için oda numarasına bağlı aktif bir rezervasyon olmalı.",
                        parent=posting_window,
                    )
                    return
                try:
                    amount = float((currency_amount or tl_amount).replace(",", "."))
                    if amount <= 0:
                        raise ValueError
                except ValueError:
                    messagebox.showwarning(
                        "Geçersiz tutar", "Pozitif bir harcama tutarı girin.", parent=posting_window
                    )
                    return
                with sqlite3.connect(RESERVATION_DB) as posting_conn:
                    posting_conn.execute(
                        """INSERT INTO folio_transactions
                           (reservation_id, room_number, transaction_type, department, amount,
                            currency, description, created_at)
                           VALUES (?, ?, 'Posting', ?, ?, ?, ?, ?)""",
                        (
                            active_reservation_id,
                            oda_no,
                            f"{department} / {revenue}",
                            amount,
                            currency,
                            aciklama,
                            datetime.now().isoformat(timespec="seconds"),
                        ),
                    )
                refresh_dashboard_summary()
                posting_window.destroy()

            posting_window = tk.Toplevel(details_window)
            posting_window.title("Posting")
            posting_window.geometry("350x300")
            posting_window.configure(bg="#b0c4dd")  # Arka plan rengi

            label_oda_no = tk.Label(posting_window, text="Oda Numarası:", bg="#b0c4dd")
            label_oda_no.grid(row=0, column=0, sticky='w')

            selected_room = tk.StringVar(posting_window)
            rooms_choices = ["100A", "100B", "100C", "100D",
                             "101", "102", "103", "104", "105", "106", "107", "108", "109",
                             "201", "202", "203", "204", "205", "206", "207", "208", "209",
                             "301", "302", "303", "304", "305", "306", "307", "308", "309",
                             "401", "402", "403", "404", "405", "406", "407", "408", "409",
                             "501", "502", "503", "504", "505", "506", "507", "508", "509",
                             "601A", "602B", "603C", "604D"]

            dropdown_room = ttk.Combobox(posting_window, textvariable=selected_room, values=rooms_choices)
            dropdown_room.grid(row=0, column=1, padx=10, pady=10)
            if reservation_id:
                with sqlite3.connect(RESERVATION_DB) as lookup_conn:
                    room_row = lookup_conn.execute(
                        "SELECT Oda_No FROM rezervasyon WHERE reservation_id=?",
                        (str(reservation_id),),
                    ).fetchone()
                if room_row:
                    selected_room.set(room_row[0])

            label_department = tk.Label(posting_window, text="Department:", bg="#b0c4dd")
            label_department.grid(row=1, column=0, sticky='w')

            selected_department = tk.StringVar(posting_window, )
            department_choices = ["Room Rates/Odalar", "No Show", "Late Check Out", "Kur Farkı",
                                  "Telephone", "Miscellaneous", "Breakfast", "Restaurant Food",
                                  "Restaurant Baverage Non Alcohol", "Restaurant Baverage Alcohol",
                                  "Minibar Baverage Non Alcohol", "Minibar Baverage Alcohol", "Minibar Food",
                                  "Laundry"]

            dropdown_department = ttk.Combobox(posting_window, textvariable=selected_department,
                                               values=department_choices)
            dropdown_department.grid(row=1, column=1, padx=10, pady=10)

            label_revenue = tk.Label(posting_window, text="Revenue:", bg="#b0c4dd")
            label_revenue.grid(row=2, column=0, sticky='w')

            selected_revenue = tk.StringVar(posting_window)
            dropdown_revenue = ttk.Combobox(
                posting_window, textvariable=selected_revenue, values=department_choices
            )
            dropdown_revenue.grid(row=2, column=1, padx=10, pady=10)

            label_currency = tk.Label(posting_window, text="Currency:", bg="#b0c4dd")
            label_currency.grid(row=3, column=0, sticky='w')

            selected_currency = tk.StringVar(posting_window)
            currency_choices = ["EUR", "USD", "TL", "GBP"]

            dropdown_currency = ttk.Combobox(posting_window, textvariable=selected_currency, values=currency_choices)
            dropdown_currency.grid(row=3, column=1, padx=10, pady=10)

            label_currency_amount = tk.Label(posting_window, text="Currency Amount:", bg="#b0c4dd")
            label_currency_amount.grid(row=4, column=0, sticky='w')

            entry_currency_amount = tk.Entry(posting_window, width=23)
            entry_currency_amount.grid(row=4, column=1, padx=10, pady=10)

            label_tl_amount = tk.Label(posting_window, text="TL Amount:", bg="#b0c4dd")
            label_tl_amount.grid(row=5, column=0, sticky='w')

            entry_tl_amount = tk.Entry(posting_window, width=23)
            entry_tl_amount.grid(row=5, column=1, padx=10, pady=10)

            label_aciklama = tk.Label(posting_window, text="Açıklama:", bg="#b0c4dd")
            label_aciklama.grid(row=6, column=0, sticky='w')

            entry_aciklama = tk.Entry(posting_window, width=23)
            entry_aciklama.grid(row=6, column=1, padx=10, pady=10)

            btn_submit_posting = tk.Button(posting_window, text="Post", command=submit_posting, bg='#5281b9',
                                           fg="white", width=21)

            btn_submit_posting.grid(row=6, columnspan=2, pady=10, sticky='e')

            # Stil oluştur
            style = ttk.Style()
            style.configure("Menu.TButton", background="#ff00fe", foreground="white")

        # Bugünün tarihini al
        global today_date
        today_date = datetime.today().strftime('%Y-%m-%d')
        print(today_date)

        # Veritabanına bağlanma veya oluşturma
        connection = sqlite3.connect(RESERVATION_DB)
        cursor = connection.cursor()

    def check_in_reservation(reservation_id):
        with sqlite3.connect(RESERVATION_DB) as checkin_conn:
            result = checkin_conn.execute(
                """UPDATE rezervasyon
                   SET Oda_Kilit=1, Durum='Check-in'
                   WHERE (reservation_id=? OR ID=(
                       SELECT ID FROM reservation_no WHERE reservation_id=?
                   )) AND COALESCE(Durum, 'Rezervasyon') != 'Check-out'""",
                (str(reservation_id), str(reservation_id)),
            )
            if result.rowcount == 0:
                messagebox.showwarning("Rezervasyon bulunamadı", "Check-in yapılacak rezervasyon bulunamadı.")
                return
        refresh_room_buttons()

    def check_out_reservation(reservation_id):
        if not messagebox.askyesno(
            "Check-out",
            "Check-out yapıp fatura ekranını açmak istiyor musunuz?",
        ):
            return
        with sqlite3.connect(RESERVATION_DB) as checkout_conn:
            result = checkout_conn.execute(
                """UPDATE rezervasyon
                   SET Oda_Kilit=0, Durum='Check-out', Check_Out_At=?
                   WHERE (reservation_id=? OR ID=(
                       SELECT ID FROM reservation_no WHERE reservation_id=?
                   )) AND Durum='Check-in'""",
                (
                    datetime.now().isoformat(timespec="seconds"),
                    str(reservation_id),
                    str(reservation_id),
                ),
            )
            if result.rowcount == 0:
                messagebox.showwarning(
                    "Check-in gerekli",
                    "Check-out öncesinde rezervasyonun Check-in durumunda olması gerekir.",
                )
                return
        refresh_room_buttons()
        open_invoice_screen(str(reservation_id))

    def open_invoice_screen(reservation_id):
        with sqlite3.connect(RESERVATION_DB) as invoice_conn:
            reservation = invoice_conn.execute(
                """SELECT rn.reservation_id, rn.Reservation_number, m.M_Adi, m.M_Soyadi,
                          g.Check_In, g.Check_Out, r.Oda_No, r.Fiyat, r.Birim
                   FROM rezervasyon r
                   LEFT JOIN reservation_no rn ON rn.reservation_id=r.reservation_id
                   LEFT JOIN Misafirler m ON m.reservation_id=r.reservation_id
                   LEFT JOIN giris_cikis_tarihleri g ON g.reservation_id=r.reservation_id
                   WHERE r.reservation_id=?
                   ORDER BY r.ID DESC LIMIT 1""",
                (str(reservation_id),),
            ).fetchone()
            saved_invoice = invoice_conn.execute(
                """SELECT invoice_number, customer_name, tax_number, address, total, currency
                   FROM invoices WHERE reservation_id=?""",
                (str(reservation_id),),
            ).fetchone()
            folio_rows = invoice_conn.execute(
                """SELECT transaction_type, department, amount, currency, description, created_at
                   FROM folio_transactions WHERE reservation_id=? ORDER BY ID""",
                (str(reservation_id),),
            ).fetchall()
        if not reservation:
            messagebox.showerror("Fatura", "Rezervasyon bilgileri bulunamadı.")
            return

        check_in_date = parse_date_input(reservation[4])
        check_out_date = parse_date_input(reservation[5])
        nights = max((check_out_date - check_in_date).days, 1)
        try:
            room_rate = float(str(reservation[7] or "0").replace(",", "."))
        except ValueError:
            room_rate = 0.0
        currency = reservation[8] or "TRY"
        other_currency_transactions = [
            row for row in folio_rows if row[3] != currency
        ]
        total = room_rate * nights + sum(
            amount for _, _, amount, transaction_currency, _, _ in folio_rows
            if transaction_currency == currency
        )
        invoice_number = saved_invoice[0] if saved_invoice else (
            f"INV-{datetime.now().strftime('%Y%m%d%H%M%S')}-{reservation_id}"
        )

        invoice_window = tk.Toplevel(main_screen)
        invoice_window.title("Fatura")
        invoice_window.geometry("620x520")
        invoice_window.configure(bg="#b0c4dd")
        tk.Label(
            invoice_window,
            text="FATURA TASLAĞI (e-Fatura değildir)",
            font=("Arial", 14, "bold"),
            bg="#b0c4dd",
        ).pack(pady=10)

        form = tk.Frame(invoice_window, bg="#b0c4dd")
        form.pack(fill="x", padx=16)
        invoice_values = [
            ("Fatura No", invoice_number),
            ("Misafir", saved_invoice[1] if saved_invoice else f"{reservation[2] or ''} {reservation[3] or ''}".strip()),
            ("Vergi / T.C. No", saved_invoice[2] if saved_invoice else ""),
            ("Adres", saved_invoice[3] if saved_invoice else ""),
        ]
        invoice_entries = {}
        for row_index, (label, value) in enumerate(invoice_values):
            tk.Label(form, text=label, bg="#b0c4dd").grid(row=row_index, column=0, sticky="w", pady=4)
            entry = tk.Entry(form, width=55)
            entry.grid(row=row_index, column=1, sticky="ew", pady=4)
            entry.insert(0, value or "")
            invoice_entries[label] = entry
        tk.Label(
            invoice_window,
            text=f"Oda {reservation[6]} | {nights} gece | Toplam: {total:.2f} {currency}",
            font=("Arial", 12, "bold"),
            bg="#b0c4dd",
        ).pack(pady=10)
        if other_currency_transactions:
            tk.Label(
                invoice_window,
                text="Farklı dövizli işlemler toplam dışında tutuldu; kur girilmesi gerekir.",
                fg="red",
                bg="#b0c4dd",
            ).pack()

        folio_tree = ttk.Treeview(
            invoice_window,
            columns=("Tür", "Açıklama", "Tutar", "Döviz"),
            show="headings",
            height=8,
        )
        for column in ("Tür", "Açıklama", "Tutar", "Döviz"):
            folio_tree.heading(column, text=column)
        folio_tree.pack(fill="both", expand=True, padx=16, pady=8)
        for kind, department, amount, transaction_currency, description, _created_at in folio_rows:
            folio_tree.insert(
                "", "end",
                values=(kind, description or department, f"{amount:.2f}", transaction_currency),
            )

        def save_invoice():
            with sqlite3.connect(RESERVATION_DB) as save_conn:
                save_conn.execute(
                    """INSERT INTO invoices
                       (reservation_id, invoice_number, customer_name, tax_number, address,
                        total, currency, issued_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(reservation_id) DO UPDATE SET
                           customer_name=excluded.customer_name,
                           tax_number=excluded.tax_number,
                           address=excluded.address,
                           total=excluded.total,
                           currency=excluded.currency,
                           issued_at=excluded.issued_at""",
                    (
                        str(reservation_id),
                        invoice_entries["Fatura No"].get(),
                        invoice_entries["Misafir"].get(),
                        invoice_entries["Vergi / T.C. No"].get(),
                        invoice_entries["Adres"].get(),
                        total,
                        currency,
                        datetime.now().isoformat(timespec="seconds"),
                    ),
                )
            messagebox.showinfo("Fatura", "Fatura kaydedildi.", parent=invoice_window)
            invoice_window.destroy()

        tk.Button(
            invoice_window,
            text="Faturayı Kaydet",
            command=save_invoice,
            bg="#5281b9",
            fg="white",
        ).pack(pady=10)

    def show_arrival_screen():
        global tree3
        arrival_screen = tk.Toplevel(main_screen)
        arrival_screen.title("Arrival Screen")
        arrival_screen.geometry("1366x768")
        arrival_screen.configure(background="#b0c4dd")
        tree3 = ttk.Treeview(arrival_screen, show="headings")
        tree3["columns"] = (
            "Reservation_id", "Reservation No", "Voucher No", "Agency",
            "M.Adi", "M.Soyadi", "CheckIn", "CheckOut", "Oda No",
        )
        font = tkfont.Font()
        for col in tree3["columns"]:
            tree3.column(col, anchor=tk.W, width=font.measure(col))
            tree3.heading(col, text=col, anchor=tk.W)
        with sqlite3.connect(RESERVATION_DB) as arrival_conn:
            today_arrivals = arrival_conn.execute(
                """SELECT r.reservation_id, rn.Reservation_number, rn.Voucher_number, rn.Agency,
                          m.M_Adi, m.M_Soyadi, g.Check_In, g.Check_Out, r.Oda_No
                   FROM rezervasyon r
                   LEFT JOIN reservation_no rn ON rn.reservation_id=r.reservation_id
                   LEFT JOIN Misafirler m ON m.reservation_id=r.reservation_id
                   LEFT JOIN giris_cikis_tarihleri g ON g.reservation_id=r.reservation_id
                   WHERE g.Check_In=? AND COALESCE(r.Durum, 'Rezervasyon') != 'Check-out'
                   ORDER BY r.Oda_No""",
                (today_date,),
            ).fetchall()
        for values in today_arrivals:
            tree3.insert("", tk.END, values=values)

        context_menu = tk.Menu(arrival_screen, tearoff=0)

        def show_context_menu(local_event):
            item_id = tree3.identify_row(local_event.y)
            if not item_id:
                return
            tree3.selection_set(item_id)
            selected_reservation_id = tree3.item(item_id, "values")[0]
            context_menu.delete(0, "end")
            context_menu.add_command(
                label="Rezervasyonu Aç",
                command=lambda: open_details_window(selected_reservation_id, tree3),
            )
            context_menu.add_command(
                label="Check-In",
                command=lambda: check_in_reservation(selected_reservation_id),
            )
            context_menu.post(local_event.x_root, local_event.y_root)

        tree3.bind("<Button-3>", show_context_menu)

        room_choices = [
            "100A", "100B", "100C", "100D",
            *[str(room) for floor in range(1, 6) for room in range(floor * 100 + 1, floor * 100 + 10)],
            "601A", "602B", "603C", "604D",
        ]

        def edit_arrival_room(item_id):
            values = list(tree3.item(item_id, "values"))
            if not values:
                return
            reservation_id = str(values[0])
            current_room = str(values[8] or "")

            with sqlite3.connect(RESERVATION_DB) as room_conn:
                reservation = room_conn.execute(
                    """SELECT r.ID, g.Check_In, g.Check_Out, COALESCE(r.Durum, 'Rezervasyon')
                       FROM rezervasyon r
                       LEFT JOIN giris_cikis_tarihleri g
                         ON g.ID=r.ID OR (g.reservation_id=r.reservation_id AND r.ID=(
                             SELECT MIN(r2.ID) FROM rezervasyon r2 WHERE r2.reservation_id=r.reservation_id
                         ))
                       WHERE r.reservation_id=? AND r.Oda_No=?
                       ORDER BY g.ID DESC LIMIT 1""",
                    (reservation_id, current_room),
                ).fetchone()

            if not reservation:
                messagebox.showerror("Oda değiştirilemedi", "Rezervasyon bilgileri bulunamadı.", parent=arrival_screen)
                return
            reservation_row_id, check_in, check_out, status = reservation
            if status == "Check-out":
                messagebox.showwarning("Oda değiştirilemedi", "Check-out yapılmış rezervasyonun odası değiştirilemez.", parent=arrival_screen)
                return

            dialog = tk.Toplevel(arrival_screen)
            dialog.title("Bugünkü Giriş - Oda Değiştir")
            dialog.transient(arrival_screen)
            dialog.grab_set()
            dialog.configure(bg="#b0c4dd")
            tk.Label(dialog, text=f"Rezervasyon: {reservation_id}", bg="#b0c4dd").pack(anchor="w", padx=12, pady=(12, 4))
            tk.Label(dialog, text=f"Mevcut oda: {current_room}", bg="#b0c4dd").pack(anchor="w", padx=12)
            selected_room = tk.StringVar(value=current_room)
            room_combo = ttk.Combobox(dialog, textvariable=selected_room, values=room_choices, state="readonly", width=18)
            room_combo.pack(padx=12, pady=10)
            room_combo.focus_set()

            def save_room_change():
                new_room = selected_room.get().strip()
                if not new_room:
                    messagebox.showwarning("Oda seçilmedi", "Lütfen hedef oda seçin.", parent=dialog)
                    return
                if new_room == current_room:
                    dialog.destroy()
                    return
                with sqlite3.connect(RESERVATION_DB) as room_conn:
                    conflict = room_conn.execute(
                        """SELECT 1
                           FROM rezervasyon other
                           JOIN giris_cikis_tarihleri dates
                             ON dates.reservation_id=other.reservation_id OR dates.ID=other.ID
                           WHERE other.Oda_No=?
                             AND COALESCE(other.Durum, 'Rezervasyon') != 'Check-out'
                             AND other.ID != ?
                             AND date(dates.Check_In) < date(?)
                             AND date(dates.Check_Out) > date(?)
                           LIMIT 1""",
                        (new_room, reservation_row_id, check_out, check_in),
                    ).fetchone()
                    if conflict:
                        messagebox.showerror("Oda dolu", f"{new_room} numaralı oda bu tarihler arasında başka bir rezervasyona atanmış.", parent=dialog)
                        return
                    room_conn.execute(
                        "UPDATE rezervasyon SET Oda_No=? WHERE ID=?",
                        (new_room, reservation_row_id),
                    )
                    room_conn.commit()

                values[8] = new_room
                tree3.item(item_id, values=values)
                refresh_room_buttons()
                refresh_dashboard_summary()
                messagebox.showinfo("Oda değiştirildi", f"{current_room} → {new_room}", parent=arrival_screen)
                dialog.destroy()

            buttons = tk.Frame(dialog, bg="#b0c4dd")
            buttons.pack(fill="x", padx=12, pady=(0, 12))
            tk.Button(buttons, text="Kaydet", command=save_room_change, bg="#5281b9", fg="white").pack(side="left")
            tk.Button(buttons, text="Vazgeç", command=dialog.destroy).pack(side="right")

        def on_tree_double_click(event):
            item_id = tree3.identify_row(event.y)
            column_id = tree3.identify_column(event.x)
            if not item_id:
                return
            tree3.selection_set(item_id)
            if column_id == "#9":
                edit_arrival_room(item_id)
                return
            selected_reservation_id = tree3.item(item_id, "values")[0]
            open_details_window(selected_reservation_id, tree3)

        tree3.bind("<Double-1>", on_tree_double_click)
        tree3.pack(fill=tk.BOTH, expand=True)

    def open_right_click_menu_legacy(event):
        reservation_id= None
        tree = None
        def open_check_in_window():
            print("Check In")
            event.widget.configure(bg="#02fe04")

        def open_dnd_window():
            print("DND")
            event.widget.configure(bg="orange")

        def open_check_out_window():
            print("Check Out")
            event.widget.configure(fg="red", bg="#807fff")

        def open_temiz_bos_window():
            print("Kirli Boş")
            event.widget.configure(fg="white", bg="#807fff")

        def open_kirli_bos_window():
            print("Kirli Boş")
            event.widget.configure(fg="red", bg="#807fff")

        def open_kirli_dolu_window():
            print("Kirli Dolu")
            event.widget.configure(bg="red", fg="white")

        def odayi_temizle_window():
            print("Odayı Temizle")
            event.widget.configure(bg="#02fe04")

        right_click_menu = tk.Menu(inner_frame, tearoff=0)
        right_click_menu.add_command(label="Walkin")
        open_details_command = partial(open_details_window, reservation_id, tree)
        right_click_menu.add_command(label="Rezervasyon aç", command=open_details_command)
        right_click_menu.add_command(label="Arrival", command=show_arrival_screen)
        right_click_menu.add_separator()  # Çizgi ekle
        right_click_menu.add_command(label="Posting")
        right_click_menu.add_command(label="Payment", command=open_payment_window)
        right_click_menu.add_separator()  # Çizgi ekle
        right_click_menu.add_command(label="Check In", command=open_check_in_window)
        right_click_menu.add_command(label="Check Out", command=open_check_out_window)
        right_click_menu.add_command(label="DND", command=open_dnd_window)
        right_click_menu.add_separator()  # Çizgi ekle
        right_click_menu.add_command(label="Temiz Boş", command=open_temiz_bos_window)
        right_click_menu.add_command(label="Kirli Boş", command=open_kirli_bos_window)
        right_click_menu.add_command(label="Kirli Dolu", command=open_kirli_dolu_window)
        right_click_menu.add_command(label="Odayı Temizle", command=odayi_temizle_window)
        right_click_menu.add_command(label="Oda Durumu değiştir", command=oda_durum)
        right_click_menu.config(bg="white")
        right_click_menu.tk_popup(event.x_root, event.y_root)
        right_click_menu.mainloop()

    def open_right_click_menu(event):
        room_no = event.widget.cget("text")
        room_reservation = get_reservation_for_room(room_no)
        room_info = room_buttons.get(str(room_no), {})
        reservation_id = room_info.get("reservation_id")
        status = room_info.get("status")
        if room_reservation:
            reservation_id = reservation_id or room_reservation[0]
            status = status or room_reservation[1]
        right_click_menu = tk.Menu(inner_frame, tearoff=0)
        if reservation_id:
            right_click_menu.add_command(
                label="Rezervasyonu Aç",
                command=lambda: open_details_window(reservation_id, None),
            )
            right_click_menu.add_command(
                label="Posting",
                command=lambda: open_details_window(reservation_id, None),
            )
            right_click_menu.add_command(
                label="Payment",
                command=lambda: open_payment_window(reservation_id),
            )
            if status == "Check-in":
                right_click_menu.add_command(
                    label="Check Out",
                    command=lambda: check_out_reservation(reservation_id),
                )
            else:
                right_click_menu.add_command(
                    label="Check-in",
                    command=lambda: check_in_reservation(reservation_id),
                )
        else:
            right_click_menu.add_command(
                label="Yeni Rezervasyon",
                command=lambda: open_details_window(None, None),
            )
        try:
            right_click_menu.tk_popup(event.x_root, event.y_root)
        finally:
            right_click_menu.grab_release()

    canvas = tk.Canvas(main_screen, bg="#b0c4dd")
    canvas.grid(row=0, column=0, sticky="nsew")  # Ekranda yayılmasını sağlamak için sticky="nsew"

    main_screen.grid_rowconfigure(0, weight=1)  # Satırın boyutunu ayarlamak için
    main_screen.grid_rowconfigure(1, weight=0)
    main_screen.grid_columnconfigure(0, weight=1)  # Sütunun boyutunu ayarlamak için

    inner_frame = tk.Frame(canvas, bg="#b0c4dd")
    inner_frame.pack_propagate(False)
    room_window_id = canvas.create_window((10, 10), window=inner_frame, anchor=tk.NW)

    additional_frame = tk.Frame(canvas, bg="#b0c4dd")  # Renk sadece görsel amaçlı
    summary_window_id = canvas.create_window((0, 0), window=additional_frame, anchor=tk.CENTER)
    room_buttons = {}

    def center_dashboard(_event=None):
        canvas_width = canvas.winfo_width()
        canvas_height = canvas.winfo_height()
        summary_width = additional_frame.winfo_reqwidth()
        summary_height = max(1, canvas_height - 40)
        room_area_width = max(1, canvas_width - summary_width - 80)
        room_area_height = max(1, canvas_height - 20)
        canvas.coords(room_window_id, 10, 10)
        canvas.itemconfigure(
            room_window_id,
            width=room_area_width,
            height=room_area_height,
        )
        canvas.itemconfigure(
            summary_window_id,
            width=summary_width,
            height=summary_height,
        )
        canvas.coords(
            summary_window_id,
            canvas_width - summary_width / 2 - 20,
            canvas_height / 2,
        )
        available_room_width = room_area_width
        button_pixel_width = max(95, min(145, (available_room_width - 80) / 9))
        font_size = max(10, min(14, int(canvas_height / 85)))
        button_width = max(10, min(18, int(button_pixel_width / (font_size * 0.62))))
        for info in room_buttons.values():
            info["button"].configure(
                width=button_width,
                font=("Arial", font_size, "bold"),
            )

    canvas.bind("<Configure>", center_dashboard)

    table_data = {
        "Kirli Dolu": {"button_color": "red", "text_color": "white"},
        "Kirli Boş": {"button_color": "#807fff", "text_color": "red"},
        "Temiz Dolu": {"button_color": "#02fe04", "text_color": "white"},
        "Temiz Boş": {"button_color": "#807fff", "text_color": "white"},
        "DND": {"button_color": "orange", "text_color": "white"},
        "Bloke": {"button_color": "#ff00fe", "text_color": "white"},
        "Gidecekler": {"button_color": "brown", "text_color": "white"},
        "Servis Dışı": {"button_color": "blue", "text_color": "white"},
        "Satışa Kapalı": {"button_color": "black", "text_color": "white"},
        "House Use": {"button_color": "orange", "text_color": "white"},
        "Comp": {"button_color": "purple", "text_color": "white"},
        "Toplam Oda": {"button_color": "#cdcdcd", "text_color": "black"},
        "Boş Oda": {"button_color": "#cdcdcd", "text_color": "black"},
        "Dolu Oda": {"button_color": "#cdcdcd", "text_color": "black"},
        "Toplam Kişi": {"button_color": "#cdcdcd", "text_color": "black"},
        "Gelecekler": {"button_color": "#cdcdcd", "text_color": "black"},
        "Gelenler": {"button_color": "#cdcdcd", "text_color": "black"},
        "Gidenler": {"button_color": "#cdcdcd", "text_color": "black"},
        "Kalanlar": {"button_color": "#cdcdcd", "text_color": "black"}
    }

    row = 1
    summary_value_labels = {}

    conn = sqlite3.connect(RESERVATION_DB)
    cursor = conn.cursor()
    today_date = datetime.today().strftime("%Y-%m-%d")

    # Diğer butonları oluştur ve güncelle
    for key, value in table_data.items():
        button_color = value["button_color"]
        text_color = value["text_color"]

        # Gelecekler butonu için tıklama olayını ekleyin
        if key == "Gelecekler":

            label_name = tk.Button(additional_frame, text=f' {key} ', bg=button_color, fg=text_color, relief=tk.RIDGE,
                                   width=15)
        else:
            label_name = tk.Button(additional_frame, text=f' {key} ', bg=button_color, fg=text_color, relief=tk.RIDGE,
                                   width=15)

        label_name.grid(row=row, column=0, padx=0, pady=0, sticky="w")

        label_value = tk.Button(additional_frame, text=str(value.get("value", "")), bg="white", fg="black",
                                relief=tk.RIDGE, width=2)
        label_value.grid(row=row, column=1, padx=0, pady=0, sticky="nsew")
        label_name.grid_configure(sticky="nsew")
        summary_value_labels[key] = label_value
        additional_frame.grid_rowconfigure(row, weight=1)

        row += 1

    additional_frame.grid_columnconfigure(0, weight=5)
    additional_frame.grid_columnconfigure(1, weight=1)

    def refresh_dashboard_summary():
        with sqlite3.connect(RESERVATION_DB) as summary_conn:
            reservations = summary_conn.execute(
                """SELECT COALESCE(NULLIF(r.reservation_id, ''), rn.reservation_id, CAST(r.ID AS TEXT)),
                          r.Oda_No, COALESCE(r.Durum, 'Rezervasyon'),
                          (SELECT g.Check_In FROM giris_cikis_tarihleri g
                           WHERE g.reservation_id=COALESCE(NULLIF(r.reservation_id, ''), rn.reservation_id)
                              OR g.ID=r.ID ORDER BY g.ID DESC LIMIT 1),
                          (SELECT g.Check_Out FROM giris_cikis_tarihleri g
                           WHERE g.reservation_id=COALESCE(NULLIF(r.reservation_id, ''), rn.reservation_id)
                              OR g.ID=r.ID ORDER BY g.ID DESC LIMIT 1),
                          r.Kisi_Sayisi, r.Check_Out_At
                   FROM rezervasyon r
                   LEFT JOIN reservation_no rn ON rn.ID=r.ID"""
            ).fetchall()

            active_room_ids = []
            occupied_rooms = set()
            reserved_rooms = set()
            pending_arrivals = set()
            arrivals_today = set()
            departures_today = set()
            checked_out_today = set()
            remaining_rooms = set()
            people_fallback = 0
            today = date.today()

            for reservation_id, room_no, status, check_in, check_out, people, checked_out_at in reservations:
                try:
                    check_in_day = parse_date_input(str(check_in))
                except (ValueError, TypeError, AttributeError):
                    check_in_day = None
                try:
                    check_out_day = parse_date_input(str(check_out))
                except (ValueError, TypeError, AttributeError):
                    check_out_day = None

                room_key = str(room_no)
                if status == "Check-in":
                    occupied_rooms.add(room_key)
                    active_room_ids.append(str(reservation_id))
                    if check_in_day == today:
                        arrivals_today.add(room_key)
                    if check_out_day == today:
                        departures_today.add(room_key)
                    elif check_out_day and check_out_day > today:
                        remaining_rooms.add(room_key)
                    try:
                        people_fallback += max(1, int(people or 1))
                    except (TypeError, ValueError):
                        people_fallback += 1
                elif status == "Check-out":
                    try:
                        if datetime.fromisoformat(checked_out_at).date() == today:
                            checked_out_today.add(room_key)
                            departures_today.add(room_key)
                    except (ValueError, TypeError):
                        pass
                elif reservation_is_active(status, check_out):
                    reserved_rooms.add(room_key)
                    if check_in_day == today:
                        pending_arrivals.add(room_key)

            active_room_ids = list(set(active_room_ids))
            if active_room_ids:
                placeholders = ",".join("?" for _ in active_room_ids)
                primary_guests = summary_conn.execute(
                    f"SELECT COUNT(*) FROM Misafirler WHERE reservation_id IN ({placeholders})",
                    active_room_ids,
                ).fetchone()[0]
                extra_guests = summary_conn.execute(
                    f"""SELECT COUNT(*) FROM DigerMisafirler
                        WHERE Aktif=1 AND reservation_id IN ({placeholders})""",
                    active_room_ids,
                ).fetchone()[0]
                total_people = primary_guests + extra_guests
                if not primary_guests:
                    total_people = people_fallback
            else:
                total_people = 0

        total_rooms = 53
        occupied_count = len(occupied_rooms)
        values = {
            "Kirli Dolu": 0,
            "Kirli Boş": len(checked_out_today),
            "Temiz Dolu": occupied_count,
            "Temiz Boş": max(0, total_rooms - occupied_count - len(checked_out_today)),
            "DND": 0,
            "Bloke": len(reserved_rooms),
            "Gidecekler": len(departures_today),
            "Servis Dışı": 0,
            "Satışa Kapalı": 0,
            "House Use": 0,
            "Comp": 0,
            "Toplam Oda": total_rooms,
            "Boş Oda": max(0, total_rooms - occupied_count),
            "Dolu Oda": occupied_count,
            "Toplam Kişi": total_people,
            "Gelecekler": len(pending_arrivals),
            "Gelenler": len(arrivals_today),
            "Gidenler": len(departures_today),
            "Kalanlar": len(remaining_rooms),
        }
        for key, label in summary_value_labels.items():
            label.configure(text=str(values.get(key, 0)))
        center_dashboard()

    exchange_frame = tk.Frame(main_screen, bg="#d9e0e8", height=76, bd=1, relief=tk.GROOVE)
    exchange_frame.grid(row=1, column=0, sticky="ew")
    exchange_frame.grid_propagate(False)
    for column, weight in enumerate((2, 2, 2, 2, 3, 1)):
        exchange_frame.grid_columnconfigure(column, weight=weight)
    exchange_frame.grid_rowconfigure(0, weight=1)

    tk.Label(
        exchange_frame,
        text="Günlük Döviz Kurları (TL)",
        font=("Arial", 11, "bold"),
        bg="#d9e0e8",
    ).grid(row=0, column=0, padx=10, sticky="w")
    exchange_labels = {}
    for column, currency_code in enumerate(("USD", "EUR", "GBP"), start=1):
        label = tk.Label(
            exchange_frame,
            text=f"{currency_code}  Alış: --  Satış: --",
            font=("Arial", 10),
            bg="#d9e0e8",
            anchor="w",
        )
        label.grid(row=0, column=column, padx=8, sticky="ew")
        exchange_labels[currency_code] = label

    exchange_status = tk.Label(
        exchange_frame,
        text="Kaynak: TCMB | Kur bilgisi bekleniyor",
        bg="#d9e0e8",
        anchor="w",
    )
    exchange_status.grid(row=0, column=4, padx=8, sticky="ew")

    def refresh_daily_rates():
        refresh_rate_button.configure(state="disabled")
        exchange_status.configure(text="TCMB kurları alınıyor...")

        def download_rates():
            try:
                request = urllib.request.Request(
                    "https://www.tcmb.gov.tr/kurlar/today.xml",
                    headers={"User-Agent": "OYS-Hotel-Management/1.0"},
                )
                with urllib.request.urlopen(request, timeout=10) as response:
                    root = ET.fromstring(response.read())

                rates = {}
                for currency in root.iter("Currency"):
                    code = currency.get("CurrencyCode") or currency.get("Kod")
                    if code in exchange_labels:
                        rates[code] = (
                            (currency.findtext("ForexBuying") or "").strip(),
                            (currency.findtext("ForexSelling") or "").strip(),
                        )
                if not rates:
                    raise ValueError("TCMB yanıtında USD/EUR/GBP kurları bulunamadı.")
                rate_date = root.get("Date") or root.get("Tarih") or "Tarih bilgisi yok"
                main_screen.after(0, lambda: show_exchange_rates(rates, rate_date))
            except (urllib.error.URLError, TimeoutError, ET.ParseError, OSError, ValueError) as error:
                error_text = str(error)
                main_screen.after(0, lambda text=error_text: show_exchange_rate_error(text))

        threading.Thread(target=download_rates, daemon=True).start()

    def show_exchange_rates(rates, rate_date):
        for currency_code, label in exchange_labels.items():
            buying, selling = rates.get(currency_code, ("", ""))
            label.configure(
                text=f"{currency_code}  Alış: {buying or '-'}  Satış: {selling or '-'}"
            )
        exchange_status.configure(text=f"Kaynak: TCMB | Tarih: {rate_date}")
        refresh_rate_button.configure(state="normal")

    def show_exchange_rate_error(error_text):
        exchange_status.configure(text=f"TCMB kur verisi alınamadı: {error_text}")
        refresh_rate_button.configure(state="normal")

    refresh_rate_button = tk.Button(
        exchange_frame,
        text="Kurları Yenile",
        command=refresh_daily_rates,
        bg="#5281b9",
        fg="white",
    )
    refresh_rate_button.grid(row=0, column=5, padx=10, sticky="e")
    main_screen.after(500, refresh_daily_rates)

    hover_after_id = None
    hover_tooltip = None

    def hide_room_tooltip(_event=None):        nonlocal hover_after_id, hover_tooltip
        if hover_after_id is not None:
            main_screen.after_cancel(hover_after_id)
            hover_after_id = None
        if hover_tooltip is not None:
            hover_tooltip.destroy()
            hover_tooltip = None

    def show_room_tooltip(room_no, screen_x, screen_y):
        nonlocal hover_after_id, hover_tooltip
        hover_after_id = None
        room_reservation = get_reservation_for_room(room_no)
        if not room_reservation or room_reservation[1] != "Check-in":
            return

        with sqlite3.connect(RESERVATION_DB) as guest_conn:
            details = guest_conn.execute(
                """SELECT m.M_Adi, m.M_Soyadi, rn.Agency, g.Check_In, g.Check_Out,
                          r.Kisi_Sayisi, r.Pansiyon, r.Fiyat, r.Birim
                   FROM rezervasyon r
                   LEFT JOIN reservation_no rn ON rn.ID=r.ID
                   LEFT JOIN Misafirler m ON m.ID=r.ID
                   LEFT JOIN giris_cikis_tarihleri g ON g.ID=r.ID
                   WHERE r.Oda_No=? AND r.Durum='Check-in'
                   ORDER BY r.ID DESC LIMIT 1""",
                (str(room_no),),
            ).fetchone()
        if not details:
            return

        def display_date(value):
            try:
                return parse_date_input(str(value)).strftime("%d/%m/%Y")
            except (ValueError, TypeError, AttributeError):
                return value or "-"

        guest_name = f"{details[0] or ''} {details[1] or ''}".strip() or "-"
        room_price = f"{details[7] or '-'} {details[8] or ''}".strip()
        rows = (
            ("Ad soyad", guest_name),
            ("Acente", details[2] or "-"),
            ("Giriş", display_date(details[3])),
            ("Çıkış", display_date(details[4])),
            ("Kişi sayısı", details[5] or "-"),
            ("BB or RO", details[6] or "-"),
            ("Oda fiyatı", room_price),
        )

        if hover_tooltip is not None:
            hover_tooltip.destroy()
        hover_tooltip = tk.Toplevel(main_screen)
        hover_tooltip.overrideredirect(True)
        hover_tooltip.attributes("-topmost", True)
        tooltip_frame = tk.Frame(
            hover_tooltip,
            bg="#e4e4e4",
            bd=1,
            relief=tk.SOLID,
            padx=10,
            pady=6,
        )
        tooltip_frame.pack()
        for row_index, (label, value) in enumerate(rows):
            tk.Label(
                tooltip_frame,
                text=f"{label}:",
                bg="#e4e4e4",
                fg="#333333",
                font=("Arial", 9, "bold"),
                anchor="w",
            ).grid(row=row_index, column=0, sticky="w", padx=(0, 8), pady=1)
            tk.Label(
                tooltip_frame,
                text=str(value),
                bg="#e4e4e4",
                fg="#333333",
                font=("Arial", 9),
                anchor="w",
            ).grid(row=row_index, column=1, sticky="w", pady=1)

        hover_tooltip.update_idletasks()
        tooltip_width = hover_tooltip.winfo_reqwidth()
        tooltip_height = hover_tooltip.winfo_reqheight()
        x = min(screen_x + 16, main_screen.winfo_screenwidth() - tooltip_width - 8)
        y = min(screen_y + 16, main_screen.winfo_screenheight() - tooltip_height - 48)
        hover_tooltip.geometry(f"+{max(0, x)}+{max(0, y)}")

    def schedule_room_tooltip(event, room_no):
        nonlocal hover_after_id
        hide_room_tooltip()
        hover_after_id = main_screen.after(
            350,
            lambda room=room_no, x=event.x_root, y=event.y_root: show_room_tooltip(room, x, y),
        )

    # Toplam oda sayısını saklamak için bir değişken

    katlar = {
        "A Katı": ["100A", "100B", "100C", "100D"],
        "1. Kat": ["101", "102", "103", "104", "105", "106", "107", "108", "109"],
        "2. Kat": ["201", "202", "203", "204", "205", "206", "207", "208", "209"],
        "3. Kat": ["301", "302", "303", "304", "305", "306", "307", "308", "309"],
        "4. Kat": ["401", "402", "403", "404", "405", "406", "407", "408", "409"],
        "5. Kat": ["501", "502", "503", "504", "505", "506", "507", "508", "509"],
        "6. Kat": ["601A", "602B", "603C", "604D"]
    }

    # Create buttons for each room once and store them in a dictionary
    for kat, odalar in katlar.items():
        frame_butonlar = tk.Frame(inner_frame, bg="#b0c4dd")
        frame_butonlar.pack(fill=tk.BOTH, expand=True, padx=10, pady=4)
        room_row = tk.Frame(frame_butonlar, bg="#b0c4dd")
        room_row.pack(anchor="w", fill=tk.Y, expand=True)

        for oda in odalar:
            btn = tk.Button(room_row, text=oda, width=12, height=3)
            btn.config(command=lambda o=oda, b=btn: click_handler(o, b))
            btn.config(relief=tk.RAISED, fg="white", font=("Arial", 11, "bold"))
            btn.pack(side=tk.LEFT, padx=3, fill=tk.Y)
            btn.bind("<Button-3>", lambda event, b=btn: right_click_handler(event, b))
            btn.bind("<Enter>", lambda event, room=oda: schedule_room_tooltip(event, room))
            btn.bind("<Leave>", hide_room_tooltip)

            room_buttons[oda] = {"button": btn, "color": "#807fff"}  # Store the button and initial color

    refresh_room_buttons()
    canvas.after_idle(center_dashboard)

    # Sağ tık menüsü
    def right_click_handler(event, _button):
        open_right_click_menu(event)

    # click_handler fonksiyonu
    def click_handler(oda_no, _button):
        room_reservation = get_reservation_for_room(oda_no)
        if room_reservation:
            open_details_window(room_reservation[0], None)

    menu_bar = tk.Menu(main_screen)
    main_screen.config(menu=menu_bar)

    arrivals_menu = tk.Menu(menu_bar, tearoff=0)
    arrivals_menu.add_command(label="Arrivals")
    menu_bar.add_cascade(label="Arrivals", menu=arrivals_menu)

    departures_menusu = tk.Menu(menu_bar, tearoff=0)
    departures_menusu.add_command(label="Departures")
    menu_bar.add_cascade(label="Departures", menu=departures_menusu)

    reservations_menusu = tk.Menu(menu_bar, tearoff=0)
    reservations_menusu.add_command(label="New Reservation")
    reservations_menusu.add_command(label="Search")
    menu_bar.add_cascade(label="Reservations", menu=reservations_menu)

    pm_menu = tk.Menu(menu_bar, tearoff=0)
    pm_menu.add_command(label="PM Accounts")
    menu_bar.add_cascade(label="PM Accounts")

    kasa_menusu = tk.Menu(menu_bar, tearoff=0)
    kasa_menusu.add_command(label="Kasa")
    menu_bar.add_cascade(label="Kasa", command=kasa)

    housekeeping_menusu = tk.Menu(menu_bar, tearoff=0)
    housekeeping_menusu.add_command(label="Odaları Temizle", command=oda_durum)
    menu_bar.add_cascade(label="Housekeeping", menu=housekeeping_menu)

    raporlar_menusu = tk.Menu(menu_bar, tearoff=0)
    raporlar_menusu.add_command(label="Housekeeping Reports")
    raporlar_menusu.add_command(label="Occupancy Reports")
    raporlar_menusu.add_command(label="Forecast Reports")
    menu_bar.add_cascade(label="Reports", menu=raporlar_menusu)

    odeme_menusu = tk.Menu(menu_bar, tearoff=0)
    odeme_menusu.add_command(label="Ödeme Gir", command=open_payment_window)  # odeme_gir_fonksiyonu yerine gerçek
    # fonksiyonunuzu ekleyin

    harcama_menusu = tk.Menu(menu_bar, tearoff=0)
    harcama_menusu.add_command(label="Harcama Gir")
    # harcama_gir_fonksiyonu yerine gerçek fonksiyonunuzu ekleyin

    menu_bar.add_cascade(label="Ödeme", menu=odeme_menu)
    menu_bar.add_cascade(label="Harcama", menu=harcama_menu)

    gun_sonu_menusu = tk.Menu(menu_bar, tearoff=0)
    gun_sonu_menusu.add_command(label="Gün Sonu İşlemleri")  # gün_sonu_fonksiyonu yerine gerçek fonksiyonunuzu
    # ekleyin
    menu_bar.add_cascade(label="Gün Sonu", command=gun_sonu_ekrani)

    main_screen.mainloop()


btn_login = tk.Button(main_frame, text="Login", bg='#2196f3', fg='white', command=authenticate_user)
btn_login.pack(pady=(10, 10), ipadx=70, padx=(15, 15))

lbl_result = tk.Label(main_frame, text="", fg="white", bg="white")
lbl_result.pack()

# Return (Enter) tuşuna basıldığında authenticate_user fonksiyonunu çağırır
entry_password.bind('<Return>', authenticate_user)


def create_first_admin():
    if cursor.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
        return
    user_login.withdraw()
    setup_window = tk.Toplevel(user_login)
    setup_window.title("İlk Yönetici Hesabı")
    setup_window.resizable(False, False)
    setup_window.transient(user_login)
    setup_window.grab_set()
    frame = tk.Frame(setup_window, padx=24, pady=20, bg="white")
    frame.pack(fill="both", expand=True)
    tk.Label(frame, text="OTELSYS İlk Kurulum", font=("Arial", 16, "bold"),
             bg="white").grid(row=0, column=0, columnspan=2, pady=(0, 12))
    tk.Label(frame, text="Yönetici kullanıcı adı:", bg="white").grid(row=1, column=0, sticky="w", pady=5)
    username_entry = tk.Entry(frame, width=28)
    username_entry.grid(row=1, column=1, pady=5)
    tk.Label(frame, text="Parola (en az 12 karakter):", bg="white").grid(row=2, column=0, sticky="w", pady=5)
    password_entry = tk.Entry(frame, width=28, show="*")
    password_entry.grid(row=2, column=1, pady=5)
    tk.Label(frame, text="Parolayı tekrar girin:", bg="white").grid(row=3, column=0, sticky="w", pady=5)
    confirm_entry = tk.Entry(frame, width=28, show="*")
    confirm_entry.grid(row=3, column=1, pady=5)
    status_label = tk.Label(frame, text="", fg="red", bg="white")
    status_label.grid(row=4, column=0, columnspan=2, pady=5)

    def save_first_admin():
        username = username_entry.get().strip()
        password = password_entry.get()
        if len(username) < 3:
            status_label.config(text="Kullanıcı adı en az 3 karakter olmalı.")
            return
        if len(password) < 12:
            status_label.config(text="Parola en az 12 karakter olmalı.")
            return
        if password != confirm_entry.get():
            status_label.config(text="Parolalar eşleşmiyor.")
            return
        try:
            cursor.execute("INSERT INTO users(username, password) VALUES (?, ?)",
                           (username, hash_password(password)))
            conn.commit()
        except sqlite3.IntegrityError:
            status_label.config(text="Bu kullanıcı adı zaten kayıtlı.")
            return
        setup_window.grab_release()
        setup_window.destroy()
        user_login.deiconify()
        entry_username.insert(0, username)
        entry_password.focus_set()
        lbl_result.config(text="Yönetici hesabı oluşturuldu. Giriş yapabilirsiniz.", fg="#287a35")

    tk.Button(frame, text="Yönetici Hesabını Oluştur", command=save_first_admin,
              bg="#2196f3", fg="white").grid(row=5, column=0, columnspan=2, pady=(10, 0))
    setup_window.protocol("WM_DELETE_WINDOW", user_login.destroy)
    username_entry.focus_set()


create_first_admin()
user_login.mainloop()