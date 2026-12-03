import datetime as dt
import datetime
import sqlite3
import tkinter as tk
import tkinter.font as tkfont
from datetime import date, timedelta
from datetime import datetime
from tkinter import Button
from tkinter import messagebox
from tkinter import ttk
from functools import partial
import pycountry
from tkcalendar import DateEntry

logged_in = False

user_login = tk.Tk()
user_login.title("User Login")
user_login.configure(bg='#f0f0f0')

conn = sqlite3.connect('users.db')
cursor = conn.cursor()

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
