# OTELSYS - Hotel Management System

OTELSYS is a hotel Property Management System. The existing Tkinter desktop app (`otelsys.py`) is kept intact; this repository now also includes the first Django web milestone for room operations and reservations.

## Django web app

The web app provides a responsive room dashboard, reservation list/create/detail pages, and authenticated check-in/check-out actions. Hovering over, focusing or selecting a room shows its available details; empty rooms show their number and type. Folder-shaped room cards open on hover or keyboard focus, instantly when reduced motion is enabled, show the room number and guest count, and display a B marker for pending arrivals assigned to that room on the current business day, including arrivals assigned to an occupied room. Housekeeping status appears as a narrow strip inside the card (dirty red, clean white, DND gold); successful night audit marks checked-in rooms dirty and preserves unoccupied rooms' housekeeping status, while only checked-in rooms due to depart for the current business day turn fully red. Checking out marks that room dirty and returns its card to the free-room color with a red strip. Other cards retain their reservation-state colors. Right-clicking a room (or pressing Shift+F10 / the context-menu key when focused) opens its action menu. The housekeeping status submenu opens beside the menu and only offers applicable transitions: clean rooms can become dirty, occupied clean rooms can also be marked DND, dirty rooms can be marked clean, and DND rooms can be changed to clean or dirty. Walk-in opens a new reservation; check-in shows a guest form for each person and requires at least one completed guest per room, with others entered together or added later. A room check-in cancellation returns the reservation and removes its guest registrations; canceling one of multiple guest check-ins removes only that guest and leaves the room checked in. Nationality is selected by country code (TC for Türkiye); Turkish guests must provide their Turkish identity number. Residence address, birthplace, and registry details are optional. Group check-in accepts manually selected reservations in different rooms, validates every room and saves the whole group together. Oda Bakım tracks Temiz, Kirli, and DND status for the existing rooms; all current rooms start Kirli on first deployment, new rooms also default to Kirli, and bulk "Tümü Temiz" preserves DND rooms. It uses Django authentication; operational pages require a signed-in staff account. The first migration seeds the 53 room numbers and room types currently present in the desktop app. No desktop database or guest records are imported.

An occupied or reserved room's folder contains a white ruled document showing the first registered guest's name, or the reservation holder's name if no guest has been registered, and the reservation's agency. The agency is optional on new reservations; existing reservations can be updated in Django admin. Empty rooms have no document.

On mobile, the room dashboard uses compact square cards so the current room catalogue fits on screen; exceptionally small screens, additional rooms or messages can still make the page scroll rather than hide content.

The room dashboard's Koyu mod button switches between light and dark themes and remembers the choice in the browser. Other screens retain their existing appearance.

Ön Büro → Otel Durum opens the Blokaj screen.

On mobile and touch-only tablets, each room card has a three-dot button for its action menu. On touchscreens, one tap selects the room and shows its information, while two taps open its folio or reservation form; touching the card does not open the menu. On wider mouse-driven screens, the three dots are hidden and the menu remains available by right-click or keyboard shortcut.

Group check-in is no longer shown on the room dashboard; its existing page remains available at its direct URL.

The Boş Oda, Temiz Boş and Kirli Boş filters exclude rooms shown as reserved as well as today's assigned arrivals; their counts use the same rule.

The room dashboard's Oda Blokaj action asks for the number of nights, immediately checks the selected room in with a temporary zero-price ODA BLOKAJ record, then opens the reservation editor. Checked-in reservation details (including name, dates and price) can be edited; guest records can be added later from the stay details.

The dashboard's Gelecekler, Gelenler, Gidecekler, Gidenler and Kalanlar counters open a reservation-search dialog with five corresponding lists and a link to the selected room's folio. Lists use the active business day; Kalanlar includes checked-in stays, including those due to leave. Check-out now records its business day for Gidenler; older check-outs without a recorded business day are not included.

On the Blokaj screen, the E.Ödeme checkbox filters arrivals to reservations with a recorded payment; clearing it restores the full arrivals list. The active filter is shown beneath the list.

Gelecekler can filter pending reservations by arrival date, show all reservations, display registered guests beneath their reservation, and open the Blokaj screen in a new tab. Its amount is the total accommodation price, including stored nightly prices. Pending reservations can be edited; changing their price or currency replaces any stored nightly prices with the entered price for all nights. The Blokaj screen lists arrivals beside a seven-day room plan, or a 30-day plan when Aylık Göster is selected. Reservation selection updates the assigned-room panel without reloading the page. It supports single- and multi-room assignment and checks availability for the full stay. Assigning a different room type requires confirmation and preserves the reservation's room type, price, nightly rates and other assigned rooms. Right-click an empty room/date cell to create a reservation for that room and date; right-click an occupied cell to lock or unlock that reservation's room assignment for the selected day. Drag an unlocked reservation to an empty room/date cell to change its room after confirmation; the destination must be available for the full stay.

For checked-in stays, Misafir ekle opens the customer entry screen in a new tab. Eski opens customer search, where column filters and the room selector include previous stays; choosing a customer links the same profile to the new stay without changing the historical guest record. Yeni in customer search opens the same form; from Ön Büro it creates an independent customer profile, while from a stay it adds the customer to that stay. For multi-room reservations, staff select each guest's actual room; existing multi-room guest records remain unassigned when the room is unknown and are not matched by room search. Existing single-room guest records are linked to the reservation's room. Existing guest records are migrated to separate customer profiles without automatically merging people. Birthplace and residence address remain optional. Province and district choices use the bundled MIT-licensed Satisla location dataset. Photo/document, merge, other customer tabs and report actions are not implemented.

Increasing the room quantity in Oda Tipi adds separate rows in Oda without assigning room numbers. Each row has its own dates, board, fixed price and currency; its planned guest count is displayed but is not changed by these edits. G.Fiyat is immediately available on new rows, even before the reservation is saved. Applying nightly prices updates only that row's draft and the accommodation total; Kaydet persists them together with the row's current dates and board. Editing a shared price plan from one room isolates that room's pricing without changing the other rooms or their guest counts. Entering a fixed price replaces only that room's nightly schedule. Saved unassigned rows let staff select a room of the planned type; availability is checked against that row's dates.

The room information popup shows the agency, reservation number and holder, guest count and list, stay dates and board. Reservation group names and arrival/departure times are not currently stored.

For single-room reservations, Reg.Kart in the room menu, folio and reservation's Oda or Müşteri tab opens a printable guest registration form in a new tab. It lists recorded guests and blank slots up to the reservation's guest count; when no guests are recorded, it uses the reservation holder's name. On multi-room reservations, the room menu can open a room-specific card only when all guests are recorded and assigned to rooms; per-room planned guest counts are not yet stored.

The Müşteri tab shows guest slots per room on new and saved reservations. New room slots appear immediately as room and guest counts change; names and plates entered there are saved with the reservation. Existing guest records and empty slot drafts save when leaving the field, without changing customer profiles. Unsaved data hidden by a reduced room or guest count must be restored and cleared before saving. M.Detay opens guest details or creates a customer and stay record from the first empty slot. M.Arama can associate a saved customer profile with an existing row or the first empty row; a profile missing required stay-registration details cannot be selected until completed. M.Sil preserves customer profiles and only removes registered guests while the reservation is pending. Body temperature and room cancellation remain unavailable. Existing guest plates fall back to their customer profile until a stay-specific plate is saved.

Reg.Kart's E-posta Gönder downloads the form as a PDF and opens the device's email application; staff must attach the downloaded file manually. PDF generation uses the Apache-licensed Roboto font (`font-roboto`). If a form contains unsupported characters or right-to-left text, use the browser's print-to-PDF option instead; the application reports this rather than producing a misleading PDF.

Room check-in cancellation is permitted only on the active business day on which the room was checked in, and only when the reservation has no payment records. The actual check-in business date is recorded separately from the planned arrival date. Stays checked in before this date was tracked cannot be cancelled because their actual check-in day is unknown.

The workspace navigation is a draft: Oda Planı, Rezervasyon, Oda Bakım, Kasa, Gün Sonu and Yardım link to screens, while the other entries are disabled until their behavior is implemented. The Blokaj item in the desktop Ön Büro menu and the mobile navigation drawer opens the same room-assignment screen. On narrow screens the navigation and account controls are in the menu drawer; the business day remains visible in the header. Yardım checks availability, reservation blocks and room status, prepares pre-reservations and room moves, and offers housekeeping and eligible check-out actions. Changes require explicit confirmation. Check-in still uses the existing guest-registration form. Reservation creation and payment open over the current screen; other screen links open in new browser tabs. Refresh an existing tab to see changes made in another tab. Oda payments can be recorded against a reservation in TL, USD, EUR, GBP, CHF, AUD or CAD, with foreign-currency TL equivalents calculated using the TCMB daily ForexBuying rate, a payment method and optional discount; the rate and bulletin date are saved with each payment. When TCMB has not published a newer rate or is temporarily unavailable, the most recently fetched rate is used for up to seven days and its original bulletin date is shown. A reservation's currency rate is captured when the reservation is created and remains fixed for its nightly charges. Existing foreign-currency reservations without a saved rate are shown as audit problems; the Kur action is disabled pending a later implementation.

To enable natural-language interpretation in Yardım, set `GEMINI_API_KEY` in the server environment and optionally `GEMINI_MODEL` (default `gemini-2.5-flash`). Without a key, the existing rule-based commands remain available. Requests to Gemini contain only the current staff message and hotel business date, not database records, guest details, payment information, tool results or conversation history. Gemini selects a supported intent; application code handles availability and all data access, and confirmation remains mandatory for changes. API errors are shown without performing an operation. Gemini API usage may incur charges.

Pre-reservations and upgrade price differences use room-type tariff periods entered in Django admin. A single-room pre-reservation is not guaranteed until a payment is recorded. Paid upgrades update nightly rates without recording a payment; complimentary upgrades preserve the previous rates.

Gün Sonu opens a desktop-style workspace with Gelmeyenler, Checkout Olacaklar, Sorunlu Folyolar, Basılacak Fiyatlar and Basılmış Fiyat categories. It blocks completion while there is an unchecked-in arrival, an unregistered guest slot, a due checkout, a missing nightly price/rate or an unresolved opening balance. Selecting a missing-customer row and opening its reservation takes staff to the Müşteri tab; removing the empty slot there updates the same reservation data, so the warning disappears when Gün Sonu is refreshed. A missing-price folio opens Misafir Kartı, where its price can be entered through Fiyat; if the zero price is intentional, staff can approve that folio or approve all currently unpriced folios as complimentary. Individual check-in can still be completed without saving guest information; staff can add it later. Operational date defaults and validations, including reservations, check-in eligibility, room status, Kasa and reports, use the active business date. It advances only after a successful nightly audit. Payments are assigned to that business date and retain their actual timestamp for the ledger. An unpaid no-show can be cancelled; a reservation with a payment can instead be explicitly marked as a billable no-show. Check-in without guest details does not automatically mark a reservation no-show. Existing stays flagged by the data migration require staff to enter their current balance (including historical payments) before their first audit. The review screen posts one nightly charge per occupied room using its reservation's fixed currency rate, saves the audited amount/rate, and moves the business date forward only after the transaction succeeds. Charges are shown separately from cash receipts in Kasa and added to reservation balances; payments decrease the balance, while nightly charges increase it. Each audit date can be posted only once.

The new reservation form stores check-in/out times, an optional agency reference, board, payment type, source and credit type. These classifications do not yet apply credit rules or affect billing; agency management, channel-manager imports and price-list selection are not implemented. Existing reservations retain their original values and unknown classifications remain blank.

The reservation entry agency selector offers Agoda, Booking.com, Expedia, Hotelbeds, Odamax (ETS), Trip.com and Walkin. Existing reservations retain their previously saved agency.

Reservation entry also records optional commission and group selections (without commission calculation), and a reservation status. Guarantee, optional, temp and waitlist reservations consume availability even without prepayment; cancel releases the inventory. Only pending reservations without payments can be cancelled from the reservation screen. Older reservations without a recorded status retain their existing payment-based availability behavior.

Saved payments appear in the dated Kasa ledger with currency totals and TL equivalents. After a successful Gün Sonu, cash, card and bank transfer totals start at zero for the new business day; previous payments remain available by selecting their date, and reservation balances are not reset. Refresh an existing Kasa tab after Gün Sonu to see the new business day. The room action menu shows the planned options; unavailable actions are disabled, while existing actions remain available according to the room's reservation status. Rooms marked DND appear orange and dirty rooms appear red on Oda Planı regardless of reservation status; their existing reservation details and actions remain available. Dirty rooms also appear red with white text in Oda Bakım.

Clicking a room selects it; double-clicking opens the compact Misafir Kartı for a reserved room or a Walk-in reservation dialog for an empty room. The selected room and its type are prefilled and the card remains highlighted behind the dialog. Saving creates a reservation, not a check-in; guest identity details are entered during check-in. Keyboard users can open a focused room with Enter. Misafir Kartı shows saved guests, payments and charges, with paging for longer lists. For checked-in stays, Posting records a manual charge with an account, currency and discount; its discounted TL amount is included in the folio balance. Exchange rates are taken from TCMB as for payments. Save / Report and the other disabled folio controls remain placeholders.

Posting is also available from a checked-in room's action menu and the workspace toolbar. On the room plan, the toolbar uses the selected room; without a selection it opens a list of checked-in stays. On a stay's detail page it opens that stay directly.

The Folyo button opens a printable preview of all saved payment, night-audit and manual posting movements. Totals show all listed movements, while the balance uses the same opening-balance rules as Misafir Kartı. Print opens the browser print dialog; grouping, Excel and email are not implemented.

For a checked-in stay due to depart on or before the active business day, the checkout date can be extended in Misafir Kartı. The new date must be after both the previous checkout date and the business day, and the room must not conflict with another active reservation. New nights use existing nightly rates where present and otherwise the reservation's saved nightly price; charges are posted during night audit.

The reservation screen uses a compact desktop-style layout. New reservations retain their existing fields and save validation; the reservation button in Misafir Kartı opens the same layout with existing data read-only. Greyed-out options, tabs and reports are visual placeholders and do not save data; the existing accommodation detail remains accessible.

The first “Oda Tip” section shows an inventory-based room-type selector, room count, guest count, price and currency in one compact row. Room assignment and child count are not displayed on this screen; new reservations default to no assigned room and zero children. Existing reservations retain their saved room type even if that type is no longer in the room inventory. The other tabs and row action buttons remain disabled.

The separate “Oda” tab contains the room assignment table and picker. It lists available rooms for the selected room type and stay dates, or all available rooms on request. Selecting a room by double-click or by choosing it and pressing “Tamam” returns it to the table. The search shows floor, dirty-day count (blank when its history is unknown), available-room person count, and housekeeping status; its toolbar and room-feature picker follow the desktop layout. Availability and reservation allocations are fetched together instead of querying once per night, tariffs are skipped for room search, and a loading message is shown while rooms are retrieved. Room-feature filters remain disabled until room features are assigned.

On Oda Planı, open a room's action menu and choose “Oda Durum Değiştir” to set Temiz, Kirli or DND. Both Oda Planı and Oda Bakım use the same stored status and refresh visible status indicators every 15 seconds, including changes made by another user; connectivity errors are shown on the page.

Yardım ekranındaki çevrimiçi fiyat aracı, Cheya Hotel & Suites Beşiktaş için Google Hotels üzerinden bulunan tekliflerin gecelik TL ortalamasını seçilen tarihler ve yetişkin sayısına göre gösterir. Genel otel fiyat ortalaması oda tiplerinin her birinde referans olarak listelenir; bu değer gerçekleşmiş ADR değildir ve Google Hotels'in kapsadığı kaynaklarla sınırlıdır. SerpApi hesabı/API anahtarı gerekir: sunucu ortamında `SERPAPI_API_KEY` tanımlayın. API anahtarı kaynak koduna veya kullanıcı arayüzüne eklenmemelidir. Sorgu sonuçları 15 dakika önbellekte tutulur.

### Run locally

Requires Python 3.10+.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Open `http://127.0.0.1:8000/` and sign in with the superuser created above. Local runs use SQLite (`db.sqlite3`).

### Supabase PostgreSQL

Set `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`, `DJANGO_ALLOWED_HOSTS`, and `DATABASE_URL` in the deployment environment. To enable online hotel rate comparisons, also set `SERPAPI_API_KEY` using a key from SerpApi. `DATABASE_URL` should be the Supabase PostgreSQL connection URI with SSL enabled (for example, `?sslmode=require`). Then run `python manage.py migrate` and serve with a production WSGI/ASGI server. See `.env.example` for variable names; never commit live credentials.

### Deploy to Render

The `render.yaml` Blueprint deploys the current Django branch as a web service using the Supabase database URL. In Render, choose **New → Blueprint**, connect this GitHub repository, and select `azmiulas-django-web-migration`. When prompted, enter the Supabase `DATABASE_URL` and a strong initial administrator username, email, and password. These values are stored as Render environment secrets; do not put them in Git or chat. Render generates `DJANGO_SECRET_KEY` automatically.

The first service start applies database migrations and creates the initial administrator. After the first successful deploy, remove the three `DJANGO_BOOTSTRAP_ADMIN_*` values from the service environment; the administrator account remains in the database. Render's free web service may spin down after inactivity, so the first visit can take longer. The deployed operations pages still require login.

Guest photos are stored in the database with the customer profile, not in Render's ephemeral filesystem. The customer screen accepts JPEG or PNG photos up to 10 MB and 25 megapixels; photo access requires login. Mobile browsers may offer the camera for capture.

### Tests

```powershell
python manage.py test
```

### Translations

The application uses Django's Turkish/English locale support and saves the chosen language in a browser cookie. New interface text must be marked for translation, with an English translation added to `locale/en/LC_MESSAGES/django.po` and compiled to `django.mo`; untranslated strings remain in Turkish. Templates use `{% load i18n %}` and `{% translate %}` or `{% blocktranslate %}`; Python uses Django's `gettext` / `gettext_lazy`. Update the catalog with `python manage.py makemessages -l en`, translate new entries, and compile with `python manage.py compilemessages`. Do not send guest or payment data to translation services.

## Migration scope

The desktop app remains runnable with `python otelsys.py`. The web milestone covers room status, housekeeping, reservation create/list/detail, guest entry at check-in, check-out, reservation-linked payments and manual folio charges. Invoices and other disabled operations remain follow-up migration work.

## Locked UI preservation standards

The following room-dashboard and navigation areas are user-approved locked UI standards. Treat them as preservation requirements in future work. Do not move, resize, restyle, replace or change their behavior unless the user explicitly authorizes a change to the specific area. Implement new work independently wherever possible and run relevant regression checks whenever a change could affect a locked area.

- **OTELSYS Ön Büro header and navigation drawer:** preserve their current appearance, dimensions, placement and behavior.
- **Business date and time:** preserve the current mobile position and alignment.
- **Gemini launcher:** preserve its current position, size and behavior.
- **Oda Durumu section:** preserve the colors, Group Check-in area, filters and Yeni Rezervasyon control beneath the heading.
- **Room-plan placement:** preserve the overall room layout immediately below the upper separator.
- **Room context menu:** preserve its current size and opening position.
- **Single-click room details:** preserve the current trigger, timing and behavior that opens the room file/details and its blue information popup.
- **Blue information popup:** preserve appearance, dimensions, position, trigger, timing and open/close behavior. Its text content may be edited or expanded when requested.
- **Double-click room routing:** an occupied room opens folio details; an empty room opens Walk-in; a pink reservation-state room opens Check-in.
- **Bottom exchange-rates section:** preserve its current position and layout.
- **Guest information screen:** preserve the existing guest information screen reached by selecting a guest row from either Folio Detail or Reservation M Detail. Both entry points use the same screen; preserve its current design, dimensions, field layout, alignment and opening behavior unless the user explicitly authorizes a change.
- **Check-in sonrası oda ekranına güvenli dönüş:** başarılı bireysel check-in işleminden sonra kullanıcı mutlaka oda ekranına yönlendirilir. Geçici veya eksik misafir kaydı, oda kartlarının/konaklama sayısının oluşturulması sırasında HTTP 500 hatasına neden olamaz. Eksik ilişkiler güvenli biçimde ele alınır ve bu akış için regresyon testi korunur.
- **Reservation room selection and assignment:** lock the existing room-selection area, its layout, controls, selection behavior and save/data links. Do not redesign, move, replace or change its behavior unless the user explicitly authorizes a change to this specific area. Preserve consistency between `ReservationRoomPlan`, `Reservation.room` and `ReservationAdditionalRoom`; the selected room must appear consistently in the Gelecekler arrivals list and room dashboard cards. Keep regression coverage for all three views/data links.
- **Gemini project checklist heading:** center `OTELSYS PROJE CHECKLIST` within the full usable inner width of its own Gemini reply bubble, equally spaced from the bubble's left and right inner edges. Keep checklist ticks, item titles, descriptions and separators left-aligned.
- **Reservation → Müşteri guest table:** preserve the current customer-tab placement, table geometry, row spacing and striping, column order, labels and action controls. Keep the columns in this order: TIP, ODA, SIRA, AD, SOYAD, M.DETAY, CHECK-IN, CHECK-OUT, KAYIT ZAMANI, M.ARAMA, M.SİL, REG.KART, ODA İPTAL. The “İlk rezervasyon kişi sayısı” value must always be sourced from `Reservation.original_guest_count` and remain historical/immutable; subsequently added operational guest rows continue the row sequence without changing that value. Dynamic room, guest, date and row data remain live; this lock preserves the approved presentation and behavior, not an assertion that cross-screen data synchronization is complete.

These standards are also exposed through the Gemini project-status query. A lock is a development rule, not a technical immutability mechanism. It does not mean Gemini automatically learns from a UI change; the project-status registry and this developer reference must be updated when a new durable standard is approved.
