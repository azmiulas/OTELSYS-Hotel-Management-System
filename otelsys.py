import sqlite3
from tkinter import messagebox

def init_databases():
    """Veritabanı tablolarını otomatik oluşturan fonksiyon."""
    try:
        # Kullanıcı veritabanı bağlantısı
        conn_users = sqlite3.connect('users.db')
        cur_users = conn_users.cursor()
        cur_users.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                role TEXT NOT NULL
            )
        ''')
        # Örnek admin kullanıcısı (varsayılan)
        cur_users.execute('''
            INSERT OR IGNORE INTO users (username, password, role)
            VALUES ('admin', 'admin123', 'Administrator')
        ''')
        conn_users.commit()
        conn_users.close()

        # Rezervasyon ve operasyon veritabanı bağlantısı
        conn_res = sqlite3.connect('rezervasyonlar.db')
        cur_res = conn_res.cursor()
        cur_res.execute('''
            CREATE TABLE IF NOT EXISTS Misafirler (
                misafir_id INTEGER PRIMARY KEY AUTOINCREMENT,
                ad TEXT NOT NULL,
                soyad TEXT NOT NULL,
                uyruk TEXT,
                pasaport_no TEXT
            )
        ''')
        cur_res.execute('''
            CREATE TABLE IF NOT EXISTS rez_durumlar (
                durum_id INTEGER PRIMARY KEY AUTOINCREMENT,
                durum_kodu TEXT UNIQUE NOT NULL,
                aciklama TEXT
            )
        ''')
        # Temel durum kodları
        durumlar = [('C', 'Clean'), ('D', 'Dirty'), ('OOO', 'Out of Order'), ('BLQ', 'Blocked')]
        for kod, aciklama in durumlar:
            cur_res.execute('INSERT OR IGNORE INTO rez_durumlar (durum_kodu, aciklama) VALUES (?, ?)', (kod, aciklama))

        cur_res.execute('''
            CREATE TABLE IF NOT EXISTS rezervasyon (
                reservation_no INTEGER PRIMARY KEY AUTOINCREMENT,
                misafir_id INTEGER,
                oda_no TEXT NOT NULL,
                giris_tarihi TEXT NOT NULL,
                cikis_tarihi TEXT NOT NULL,
                durum_kodu TEXT DEFAULT 'C',
                FOREIGN KEY (misafir_id) REFERENCES Misafirler(misafir_id),
                FOREIGN KEY (durum_kodu) REFERENCES rez_durumlar(durum_kodu)
            )
        ''')
        cur_res.execute('''
            CREATE TABLE IF NOT EXISTS payment (
                payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
                reservation_no INTEGER NOT NULL,
                tutar REAL NOT NULL,
                doviz_cinsi TEXT DEFAULT 'TL',
                islem_tarihi TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (reservation_no) REFERENCES rezervasyon(reservation_no)
            )
        ''')
        cur_res.execute('''
            CREATE TABLE IF NOT EXISTS posting (
                posting_id INTEGER PRIMARY KEY AUTOINCREMENT,
                reservation_no INTEGER NOT NULL,
                departman TEXT NOT NULL,
                tutar REAL NOT NULL,
                FOREIGN KEY (reservation_no) REFERENCES rezervasyon(reservation_no)
            )
        ''')
        conn_res.commit()
        conn_res.close()
    except sqlite3.Error as e:
        messagebox.showerror("Veritabanı Hatası", f"Sistem başlatılamadı: {e}")

def check_rezervasyon(reservation_no):
    """Rezervasyon kontrolü yapan düzeltilmiş fonksiyon."""
    conn = None
    try:
        conn = sqlite3.connect('rezervasyonlar.db')
        cursor = conn.cursor()
        query = "SELECT oda_no, giris_tarihi, cikis_tarihi FROM rezervasyon WHERE reservation_no = ?"
        cursor.execute(query, (reservation_no,))
        result = cursor.fetchone()
        return result
    except sqlite3.Error as e:
        print(f"Sorgu hatası: {e}")
        return None
    finally:
        if conn:
            conn.close()

def open_payment_window(reservation_no):
    """Ödeme ekranını başlatan ve tetikleyen fonksiyon."""
    res_data = check_rezervasyon(reservation_no)
    if res_data:
        print(f"Rezervasyon No {reservation_no} için ödeme ekranı açılıyor. Oda: {res_data[0]}")
    else:
        messagebox.showwarning("Uyarı", "Geçersiz rezervasyon numarası!")

if __name__ == "__main__":
    print("OTELSYS Başlatılıyor...")
    init_databases()
    print("Veritabanları başarıyla oluşturuldu ve bağlandı.")
    open_payment_window(9999)
