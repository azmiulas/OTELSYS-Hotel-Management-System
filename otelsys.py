import datetime as dt
import datetime
import sqlite3
import tkinter as tk
import tkinter.font as tkfont
import os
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
        users_cursor.execute(
            "INSERT OR IGNORE INTO users(username, password) VALUES (?, ?)",
            ("azmi", "1234"),
        )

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
            "Oda_Kilit BOOLEAN NOT NULL DEFAULT 0)"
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
cursor.execute(
    "INSERT OR IGNORE INTO users (username, password) VALUES (?, ?)",
    ("azmi", "1234"),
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

        cursor.execute("SELECT * FROM users WHERE username=? AND password=?", (username, password))
        user = cursor.fetchone()

        if user is not None:
            lbl_result.config(text="Giriş başarılı!", fg="white")
            logged_in = True  # Giriş başarılı olduğunda bayrağı True yap
            open_hotel_management_interface()  # Giriş başarılı olduğunda yeni arayüzü açacak fonksiyon

        else:
            lbl_result.config(text="Geçersiz kullanıcı adı veya şifre!", fg="red")
    else:
        lbl_result.config(text="Zaten giriş yapılmış!", fg="orange")


def open_hotel_management_interface():
    main_screen = tk.Toplevel()
    main_screen.title("Otel Yönetim Sistemi")
    main_screen.geometry("1366x768")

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

    def check_rezervasyon(oda_no):
        # SQLite veritabanı bağlantısı oluştur
        with sqlite3.connect(RESERVATION_DB) as _conn:
            _cursor = conn.cursor()

            # Bağlantı açıldığını kontrol et
            print("Bağlantı başarılı.")

            # Burada veritabanından rezervasyon durumunu kontrol et
            query = '''SELECT COUNT(*) FROM rezervasyon r
                       JOIN giris_cikis_tarihleri gct ON r.ID = gct.ID
                       WHERE r.Oda_No = ? AND gct.Check_In = ?'''

            try:
                cursor.execute(query, (oda_no, today_date))
                result = cursor.fetchone()
                print("Query executed successfully!")
                print(result)
                return result[0] > 0  # True if there is a reservation, False otherwise
            except sqlite3.Error as e:
                print("Error executing query:", e, query, (oda_no, today_date))
                return False  # Handle the error and return False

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
                ["STUDIO", "201"], ["STUDIO", "202"], ["TWN", "203"], ["STD", "204"], ["TWN", "205"],
                ["ECO", "206"], ["STD", "207"], ["STD", "208"], ["QUAD", "209"], ["STUDIO", "301"],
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
                    entry = tk.Entry(local_tab_cerc, width=20)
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

    def open_payment_window():
        def submit_payment():
            global conn, cursor
            conn = sqlite3.connect(RESERVATIONS_DB)
            cursor = conn.cursor()

            cursor.execute('''CREATE TABLE IF NOT EXISTS payment 
                                        (oda_no TEXT,
                                        odeme_tipi TEXT,
                                        odeme_miktari TEXT,
                                        currency TEXT,
                                        aciklama TEXT)
                   ''')

            oda_no = selected_room.get()
            odeme_tipi = selected_odeme_tipi.get()
            odeme_miktari = entry_odeme_miktari.get()
            currency = selected_currency.get()
            aciklama = entry_aciklama.get()

            # Ödeme bilgilerini veritabanına ekleme işlemi
            cursor.execute("INSERT INTO payment (oda_no, odeme_tipi, odeme_miktari, currency, aciklama) "
                           "VALUES (?, ?, ?, ?, ?)",
                           (oda_no, odeme_tipi, odeme_miktari, currency, aciklama))
            conn.commit()
            conn.close()

            print("Ödeme bilgileri eklendi:", oda_no, odeme_tipi, odeme_miktari, currency, aciklama)
            # Ekranı temizle veya işlem sonrası başka bir aksiyon alabilirsiniz.

        payment_window = tk.Tk()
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

        submit_payment()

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
        ulkeler = [country.name for country in pycountry.countries]  # pycountry ile ülkelerin isimlerini al
        combo_uyruk = ttk.Combobox(misafir_ekrani, values=ulkeler, state="readonly")
        combo_uyruk.current(0)  # Varsayılan olarak ilk ülkeyi seç
        combo_uyruk.grid(row=1, column=5)
        combo_uyruk.bind("<<ComboboxSelected>>",
                         uyruk_secildi)  # Combobox seçimi değiştiğinde uyruk_secildi fonksiyonunu çağır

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
        cursor.execute("SELECT MAX(reservation_id) FROM reservation_no")
        last_reservation_id = cursor.fetchone()[0]

        connection.close()

        # Eğer veritabanında rezervasyon ID yoksa, 1000 olarak başlat
        if last_reservation_id is None:
            return 1000
        else:
            return int(last_reservation_id) + 1

    def get_reservation_data(reservation_id):
        print(f"Fetching data for reservation_id: {reservation_id}")
        try:
            # Fetch data from reservation_no table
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

        details_window = tk.Toplevel()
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

        reservation_id_var = tk.StringVar(value=(str(reservation_id_counter) if tree != tree3 else
                                                 str(tree.item(tree.selection(), "values")[
                                                         0]) if tree.selection() else ""))

        def save_to_database():
            global conn, cursor, reservation_id_var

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
                                  Oda_Kilit BOOLEAN NOT NULL DEFAULT 0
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

            # Rezervasyon numaraları tablosuna veri ekleme
            cursor.execute(
                '''INSERT INTO reservation_no (reservation_id, Reservation_number, Voucher_number, Agency) 
                   VALUES (?, ?, ?, ?)''',
                (reservation_id, reservation_number, voucher_number, agency))

            # Kullanıcıdan bilgileri alalım
            m_adi = ad_entry.get()
            m_soyadi = soyad_entry.get()
            cinsiyet = gender_combobox.get()
            uyruk = nationality_combobox.get()
            tc_kimlik = tc_entry.get()
            passport_no = passport_entry.get()
            dogum_tarihi = birth_date_combobox.get()
            yas = age_entry.get()

            # Misafirler tablosuna veri ekleme
            cursor.execute('''INSERT INTO Misafirler (reservation_id, M_Adi, M_Soyadi, Cinsiyet, Uyruk, TC_Kimlik,
                               Passport_No, Dogum_Tarihi, Yas) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                           (reservation_id, m_adi, m_soyadi, cinsiyet, uyruk, tc_kimlik, passport_no,
                            dogum_tarihi, yas))

            # Kullanıcıdan bilgileri alalım
            misafir_id = 1
            check_in = check_in_entry.get_date()
            t_gun = t_day_entry.get()
            check_out = check_out_entry.get_date()

            # Giriş-Çıkış Tarihleri Tablosuna veri ekleme
            cursor.execute(
                '''INSERT INTO giris_cikis_tarihleri (reservation_id, Misafir_ID, Check_In, T_DAY, Check_Out) VALUES 
                   (?, ?, ?, ?, ?)''',
                (reservation_id, misafir_id, check_in, t_gun, check_out))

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

            cursor.execute('''INSERT INTO rezervasyon (reservation_id, Oda_Tipi, Oda_Sayisi, Kisi_Sayisi, 
               Cocuk1, Cocuk2, Cocuk3, Oda_No, Pansiyon, Fiyat, Birim, Oda_Kilit)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                           (reservation_id, oda_tipi, oda_sayisi, kisi_sayisi, cocuk1, cocuk2, cocuk3, oda_no,
                            pansiyon, fiyat, birim, oda_kilit))

            # Kullanıcıdan bilgileri alalım
            telefon = phone_entry.get()
            email = email_entry.get()

            # İletişim Bilgileri tablosuna veri ekleme
            cursor.execute(
                '''INSERT INTO iletisim (reservation_id,Telefon, Email) VALUES (?, ?, ?)''',
                (reservation_id, telefon, email))

            # Kullanıcıdan bilgileri alalım
            entered_text = text_input.get("1.0", "end-1c")

            # Misafir Notları tablosuna veri ekleme
            cursor.execute('''INSERT INTO ReservationNotes (reservation_id, Note) VALUES (?, ?)''',
                           (reservation_id, entered_text))

            # Veritabanı değişikliklerini kaydetme ve bağlantıyı kapatma
            conn.commit()
            conn.close()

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
                    birth_date = birth_date_combobox.get_date()

                    if birth_date is not None:  # Doğru bir tarih seçildiyse devam et
                        today = datetime.today()

                        # Doğum günü henüz geçmemişse bir yaş düşür
                        if (today.month, today.day) < (birth_date.month, birth_date.day):
                            age = today.year - birth_date.year - 1
                        else:
                            age = today.year - birth_date.year

                        age_entry.delete(0, tk.END)
                        age_entry.insert(0, str(age))
                    else:
                        age_entry.delete(0, tk.END)
                        age_entry.insert(0, "Geçersiz Tarih")

                if label_text == "Cinsiyet:":
                    genders = ["Erkek", "Kadın"]
                    gender_combobox = ttk.Combobox(entry_frame, values=genders, width=widths[j])
                    gender_combobox.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")
                    gender_combobox.set("Seçiniz")

                elif label_text == "Uyruk:":
                    countries = list(pycountry.countries)
                    nationalities = [country.name for country in countries]
                    nationality_combobox = ttk.Combobox(entry_frame, values=nationalities, width=widths[j])
                    nationality_combobox.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")
                    nationality_combobox.set("Seçiniz")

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
                    birth_date_combobox = DateEntry(entry_frame, width=widths[j], background='darkblue',
                                                    foreground='white', borderwidth=2, date_pattern='dd/mm/yyyy')
                    birth_date_combobox.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")
                    birth_date_combobox.bind("<<DateEntrySelected>>", calculate_age)

                else:
                    age_entry = tk.Entry(entry_frame, width=widths[j])
                    age_entry.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")

        # Sağdaki frame'in içeriği (değişmemiş)
        def update_days(_):
            check_in_date = check_in_entry.get_date()
            check_out_date = check_out_entry.get_date()

            # Tarihler arasındaki farkı alıyoruz ve gün cinsinden hesaplıyoruz
            days_diff = (check_out_date - check_in_date).days

            t_day_entry.delete(0, "end")
            t_day_entry.insert(0, str(days_diff))

        check_in_label = tk.Label(right_frame, text="CheckIn:", bg="#b0c4dd")
        check_in_label.grid(row=0, column=0, padx=5, pady=5, sticky="w")
        check_in_entry = DateEntry(right_frame, width=12, background='darkblue',
                                   foreground='white', borderwidth=2, date_pattern="dd/mm/yyyy")
        check_in_entry.grid(row=0, column=1, padx=5, pady=5, sticky="w")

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
        check_in_entry.bind("<<DateEntrySelected>>", update_days)

        t_day_label = tk.Label(right_frame, text="T. Gün:", bg="#b0c4dd")
        t_day_label.grid(row=1, column=0, padx=5, pady=5, sticky="w")
        t_day_entry = tk.Entry(right_frame, width=5)
        t_day_entry.grid(row=1, column=1, padx=5, pady=5, sticky="w")

        check_out_label = tk.Label(right_frame, text="CheckOut:", bg="#b0c4dd")
        check_out_label.grid(row=2, column=0, padx=5, pady=5, sticky="w")
        check_out_entry = DateEntry(right_frame, width=12, background='darkblue',
                                    foreground='white', borderwidth=2, date_pattern="dd/mm/yyyy")
        check_out_entry.grid(row=2, column=1, padx=5, pady=5, sticky="w")
        check_out_entry.bind("<<DateEntrySelected>>", update_days)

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
            room_combobox['values'] = room_numbers
            room_combobox.set(room_numbers[0] if room_numbers else '')  # İlk oda numarasını seç

        def remove_selected():
            selected_items = tree2.selection()  # Seçili satırların ID'lerini al
            for _item in selected_items:
                tree2.delete(item)  # ID'ye göre satırı kaldır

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

        # Oda tipi ComboBox'ı
        room_type_combobox = ttk.Combobox(bottom_frame, values=room_types)
        room_type_combobox.grid(row=1, column=labels_bottom.index("Oda Tipi"), padx=5, pady=5, sticky="w")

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
                room_info[label_text] = room_type_combobox  # Sözlüğe ekleyin

            elif label_text == "Oda No":
                room_combobox = ttk.Combobox(bottom_frame, width=8)
                room_combobox.grid(row=1, column=i, padx=5, pady=5, sticky="w")

                checkbox_var = tk.IntVar()  # Odayı Kitleyen işlem
                room_lock_checkbox = tk.Checkbutton(bottom_frame, text="Odayı Kitle", bg="#b0c4dd",
                                                    variable=checkbox_var)
                room_lock_checkbox.grid(row=0, column=11, columnspan=len(labels_bottom), padx=5, pady=10)

                room_combobox.bind("<<ComboboxSelected>>", room_choices)

                checkbox_var.trace("w", lambda *args: room_selected(None))

                # Oda Tipini kitleyen Fonksiyon
                def lock_room_combobox():
                    if checkbox_var.get() == 1:  # Eğer "Odayı Kitle" seçili ise
                        room_type_combobox.configure(state="disabled", foreground="black", background="white")
                    else:
                        room_type_combobox.configure(state="normal")  # Oda Tipi Combobox'ını aç

                # "Odayı Kitle" butonunun durumunu izle
                checkbox_var.trace("w", lambda *args: [room_selected(None), lock_room_combobox()])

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
                pension_options = ["Seçiniz", "BB", "RO"]  # Pansiyon seçenekleri listesi
                pension_combobox = ttk.Combobox(bottom_frame, values=pension_options)
                pension_combobox.grid(row=1, column=i, padx=5, pady=5, sticky="w")
                room_info[label_text] = pension_combobox  # Sözlüğe ekleyin

            elif label_text == "Fiyat":  # Yeni eklenen kısım
                entry_fiyat = tk.Entry(bottom_frame, width=widths_bottom[i])
                entry_fiyat.grid(row=1, column=i, padx=5, pady=5, sticky="w")
                room_info[label_text] = entry_fiyat  # Sözlüğe ekleyin

            elif label_text == "Birim":
                currency_options = ["TL", "EUR", "USD", "GBP"]  # Para birimi seçenekleri listesi
                currency_combobox = ttk.Combobox(bottom_frame, values=currency_options)
                currency_combobox.grid(row=1, column=i, padx=5, pady=5, sticky="w")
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
        payment_button = tk.Button(bottom_frame, text="Ön Ödeme", height=entry_height)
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

        if tree is not None:
            selected_item = tree.selection()
        else:
            print("Error: 'tree' is None.")

        if selected_item:
            item = tree.item(selected_item)
            __reservation_id = item.get("values", (None,))[0]

            print(f"Double-clicked on a reservation with ID: {reservation_id}")

        button_frame = tk.Frame(diger_misafirler, bg="#b0c4dd")
        button_frame.grid(row=0, column=1, padx=10, pady=10, sticky="w")
        button_frame.grid_columnconfigure(0, minsize=10)  # Sütun 0'un minimum genişliğini ayarla

        ekle_button = tk.Button(button_frame, text="Yeni")
        ekle_button.grid(row=0, column=0, padx=(0, 0), pady=(5, 2), sticky="w")
        ekle_button.configure(width=10, bg="white")

        degistir_button = tk.Button(button_frame, text="Ekle")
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

        print_button = Button(toolbar_frame, text="Check In", width=10, bg="#5281b9", fg="white")
        print_button.pack(side="left", padx=10, pady=5)

        print_button = Button(toolbar_frame, text="Check Out", width=10, bg="#5281b9", fg="white")
        print_button.pack(side="left", padx=10, pady=5)

        cancel_button = Button(toolbar_frame, text="Cancel", width=10, bg="#5281b9", fg="white")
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
                        gender_combobox = ttk.Combobox(entry_frame, values=genders, width=widths[j])
                        gender_combobox.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")
                        gender_combobox.set(guest_data[4])

                    elif label_text == "Uyruk:":
                        countries = list(pycountry.countries)
                        nationalities = [country.name for country in countries]
                        nationality_combobox = ttk.Combobox(entry_frame, values=nationalities, width=widths[j])
                        nationality_combobox.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")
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
                        birth_date_combobox = DateEntry(entry_frame, width=widths[j], background='darkblue',
                                                        foreground='white', borderwidth=2, date_pattern='dd/mm/yyyy')
                        birth_date_combobox.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")
                        birth_date_combobox.set_date(datetime.strptime(guest_data[8], '%d/%m/%Y'))

                    else:
                        age_entry = tk.Entry(entry_frame, width=widths[j])
                        age_entry.grid(row=j, column=i * 2 + 1, padx=5, pady=10, sticky="w")
                        age_entry.insert(0, guest_data[9])

            check_in_entry.set_date(datetime.strptime(date_data[3], '%Y-%m-%d'))
            t_day_entry.insert(0, date_data[4])
            check_out_entry.set_date(datetime.strptime(date_data[5], '%Y-%m-%d'))

            phone_entry.insert(0, contact_info[2])
            email_entry.insert(0, contact_info[3])

            text_input.insert("1.0", reservation_notes[2])

            # Döngü ile her bir veriyi yerleştir
            for label_text, widget in room_info.items():
                if label_text == "Oda Tipi":
                    widget.set(reservation_info[2])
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

            # Close the database connection after processing the data
            conn.commit()
            conn.close()

            try:
                details_window.mainloop()
            except Exception as e:
                print("An error occurred while running mainloop:", e)

        else:
            # Veri eksik, bir hata mesajı gösterelim
            messagebox.showwarning("Warning", "Failed to retrieve complete reservation details.")

        def open_posting_window():

            def submit_posting():
                global conn, cursor
                conn = sqlite3.connect(RESERVATIONS_DB)
                cursor = conn.cursor()

                cursor.execute('''CREATE TABLE IF NOT EXISTS posting 
                                     (oda_no TEXT,
                                      department TEXT,
                                      revenue TEXT,
                                      currency TEXT,
                                      currency_amount TEXT,
                                      tl_amount TEXT,
                                      aciklama) 
                ''')

                oda_no = selected_room.get()
                department = selected_department.get()
                revenue = selected_department.get()
                currency = selected_currency.get()
                currency_amount = entry_currency_amount.get()
                tl_amount = entry_tl_amount.get()
                aciklama = entry_aciklama.get()

                # Ödeme bilgilerini veritabanına ekleme işlemi
                cursor.execute(
                    "INSERT INTO posting (oda_no, department, revenue, currency, currency_amount, tl_amount, "
                    "aciklama) " "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (oda_no, department, revenue, currency, currency_amount, tl_amount, aciklama))
                conn.commit()
                conn.close()

                print("Harcama bilgileri eklendi:", oda_no, department, revenue, currency, currency_amount, tl_amount,
                      aciklama)
                # Ekranı temizle veya işlem sonrası başka bir aksiyon alabilirsiniz.

            posting_window = tk.Toplevel()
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

            dropdown_revenue = ttk.Combobox(posting_window, textvariable=selected_department, values=department_choices)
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
        # Check-In işlemini gerçekleştir
        print(f"Check-In for Reservation ID {reservation_id}")

        # Veritabanında rezervasyonun durumunu güncelle
        cursor.execute("UPDATE rezervasyon SET Oda_Kilit = 1 WHERE ID = ?", (reservation_id,))
        conn.commit()

        # Güncellenen rezervasyon verilerini tekrar çek
        cursor.execute('''SELECT reservation_no.Reservation_number, reservation_no.Voucher_number, 
                             reservation_no.Agency, Misafirler.M_Adi, Misafirler.M_Soyadi, 
                             giris_cikis_tarihleri.Check_In, 
                             giris_cikis_tarihleri.Check_Out, rezervasyon.Oda_No
                             FROM reservation_no
                             JOIN Misafirler ON reservation_no.ID = Misafirler.ID
                             JOIN giris_cikis_tarihleri ON reservation_no.ID = giris_cikis_tarihleri.ID
                             JOIN rezervasyon ON reservation_no.ID = rezervasyon.ID
                             WHERE reservation_no.Reservation_number = ?''',
                       (reservation_id,))

        updated_reservations = cursor.fetchall()

        # Güncellenmiş rezervasyon verilerini yazdır
        print("Updated Reservations:")
        for _reservation in updated_reservations:
            print(reservation)

    def show_arrival_screen():
        global tree3

        # Arrival Screen arayüz
        arrival_screen = tk.Tk()
        arrival_screen.title("Arrival Screen")
        arrival_screen.geometry("1366x768")
        arrival_screen.configure(background="#b0c4dd")  # Set background color

        # Treeview oluştur
        tree3 = ttk.Treeview(arrival_screen)
        arrival_screen.configure(bg="#b0c4dd")
        tree3["columns"] = ("Reservation_id", "Reservation No", "Voucher No", "Agency", "M.Adi", "M.Soyadi", "CheckIn",
                            "CheckOut", "Oda No")

        # Treeview sütunları ayarla
        tree3.column("#0", width=1, stretch=tk.NO)  # Sıfırıncı sütunu küçük bir genişliğe ayarla
        tree3.heading("#0", text="", anchor=tk.W)

        # Yazı boyutunu al
        font = tkfont.Font()

        for col in tree3["columns"]:
            # Sütun başlıklarını ve genişliklerini yazı boyutlarına eşdeğer yap
            tree3.column(col, anchor=tk.W, width=font.measure(col))
            tree3.heading(col, text=col, anchor=tk.W)

        _conn = sqlite3.connect(RESERVATION_DB)
        _cursor = conn.cursor()

        _cursor.execute('''SELECT reservation_no.reservation_id, reservation_no.Reservation_number, 
                reservation_no.Voucher_number, reservation_no.Agency, Misafirler.M_Adi, Misafirler.M_Soyadi, 
                giris_cikis_tarihleri.Check_In, giris_cikis_tarihleri.Check_Out, rezervasyon.Oda_No
                FROM reservation_no 
                JOIN Misafirler ON reservation_no.ID = Misafirler.ID 
                JOIN giris_cikis_tarihleri ON reservation_no.ID = giris_cikis_tarihleri.ID 
                JOIN rezervasyon ON reservation_no.ID = rezervasyon.ID 
                WHERE giris_cikis_tarihleri.Check_In = ?''', (today_date,))

        _today_reservations = _cursor.fetchall()

        # Treeview'e verileri ekle
        for reservation in _today_reservations:
            reservation_values = (reservation[0], reservation[1], reservation[2], reservation[3],
                                  reservation[4], reservation[5], reservation[6], reservation[7],
                                  reservation[8])
            tags = ("ID_" + reservation[8],)

            tree3.insert("", tk.END, values=reservation_values, tags=tags)

        # Sağ tık menüsünü oluştur
        context_menu = tk.Menu(arrival_screen, tearoff=0)
        context_menu.add_command(label="Check-In", command=lambda: check_in_reservation(
            tree3.selection()[0].lstrip("ID")) if tree3.selection() else None)

        def show_context_menu(local_event):
            context_menu.post(local_event.x_root, local_event.y_root)

        # Treeview'e sağ tıklama olayını bağla
        tree3.bind("<Button-3>", show_context_menu)

        def on_tree_double_click(_event):
            # Veritabanından ilk kaydı al
            first_item = tree3.get_children()[0]
            reservation_id = tree3.item(first_item)["values"][0]
            open_details_window(reservation_id, tree3)

        # Çift tıklama olayını bağla
        tree3.bind("<Double-1>", on_tree_double_click)

        # Treeview paketleme
        tree3.pack(fill=tk.BOTH, expand=True)

    def open_right_click_menu(event):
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

    canvas = tk.Canvas(main_screen, bg="#b0c4dd")
    canvas.grid(row=0, column=0, sticky="nsew")  # Ekranda yayılmasını sağlamak için sticky="nsew"

    main_screen.grid_rowconfigure(0, weight=1)  # Satırın boyutunu ayarlamak için
    main_screen.grid_columnconfigure(0, weight=1)  # Sütunun boyutunu ayarlamak için

    inner_frame = tk.Frame(canvas, bg="#b0c4dd")
    canvas.create_window((0, 0), window=inner_frame, anchor=tk.NW)

    additional_frame = tk.Frame(canvas, bg="#b0c4dd")  # Renk sadece görsel amaçlı
    canvas.create_window((1100, 25), window=additional_frame, anchor=tk.NW)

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

    conn = sqlite3.connect(RESERVATION_DB)
    cursor = conn.cursor()

    # Bugünkü rezervasyonları al
    today_date = datetime.today().strftime("%Y-%m-%d")
    cursor.execute('''SELECT reservation_no.Reservation_number, reservation_no.Voucher_number, 
                        reservation_no.Agency, Misafirler.M_Adi, Misafirler.M_Soyadi, giris_cikis_tarihleri.Check_In, 
                        giris_cikis_tarihleri.Check_Out, rezervasyon.Oda_No FROM reservation_no JOIN Misafirler ON 
                        reservation_no.ID = Misafirler.ID JOIN giris_cikis_tarihleri ON reservation_no.ID = 
                        giris_cikis_tarihleri.ID JOIN rezervasyon ON reservation_no.ID = rezervasyon.ID WHERE 
                        giris_cikis_tarihleri.Check_In = ?''', (today_date,))
    today_reservations = cursor.fetchall()

    total_rooms = 53

    # Bloke, Gelecekler ve Toplam Oda butonlarının value değerlerini güncelle
    for key, value in table_data.items():
        if key in ["Bloke", "Gelecekler"]:
            value["value"] = str(len(today_reservations))
        elif key == "Toplam Oda":
            value["value"] = str(total_rooms)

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
        label_value.grid(row=row, column=1, padx=0, pady=0, sticky="e")

        row += 1

    conn = sqlite3.connect(RESERVATION_DB)
    cursor = conn.cursor()

    today_date = datetime.today().strftime("%Y-%m-%d")

    cursor.execute('''SELECT reservation_no.Reservation_number, reservation_no.Voucher_number, 
        reservation_no.Agency, Misafirler.M_Adi, Misafirler.M_Soyadi, giris_cikis_tarihleri.Check_In, 
        giris_cikis_tarihleri.Check_Out, rezervasyon.Oda_No FROM reservation_no JOIN Misafirler ON 
        reservation_no.ID = Misafirler.ID JOIN giris_cikis_tarihleri ON reservation_no.ID = 
        giris_cikis_tarihleri.ID JOIN rezervasyon ON reservation_no.ID = rezervasyon.ID WHERE 
        giris_cikis_tarihleri.Check_In = ?''', (today_date,))

    today_reservations = cursor.fetchall()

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
    room_buttons = {}
    for kat, odalar in katlar.items():
        frame_butonlar = tk.Frame(inner_frame, bg="#b0c4dd")
        frame_butonlar.pack(fill=tk.X, padx=10, pady=10)

        for oda in odalar:
            btn = tk.Button(frame_butonlar, text=oda, width=10, height=3)
            btn.config(command=lambda o=oda, b=btn: oda_sec(o, b))
            btn.config(relief=tk.RAISED, fg="white", font=("Arial", 10, "bold"))
            btn.pack(side=tk.LEFT, padx=2, pady=0)
            btn.bind("<Button-3>", lambda event, b=btn: right_click_handler(event, b))
            btn.bind("<Button-1>", lambda event, b=btn: click_handler(b))

            room_buttons[oda] = {"button": btn, "color": "#807fff"}  # Store the button and initial color

    # Update button colors based on reservations for today
    for oda, btn_info in room_buttons.items():
        btn_color = "#807fff"  # Default color
        for reservation in today_reservations:
            if oda in reservation:
                btn_color = "#ff00fd"  # Change color if there is a reservation for today

        btn_info["button"].config(bg=btn_color)  # Update the button color
        btn_info["color"] = btn_color  # Update the stored color state

    # Sağ tık menüsü
    def right_click_handler(event, _button):
        open_right_click_menu(event)

    # click_handler fonksiyonu
    def click_handler(button):
        try:
            for _oda, _btn_info in room_buttons.items():
                if btn_info["button"] == button:
                    print(f"Oda: {oda}, Renk Öncesi: {btn_info['color']}")
                    if check_rezervasyon(oda):
                        _btn_color = "#ff00fd"
                    else:
                        _btn_color = "#807fff"
                    btn_info["button"].config(bg=_btn_color)
                    btn_info["color"] = btn_color
                    print(f"Renk Sonrası: {btn_info['color']}")
                    break
        except Exception as e:
            print(f"Hata: {e}")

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

user_login.mainloop()
