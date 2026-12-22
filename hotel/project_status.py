"""Authoritative registry of OTELSYS work explicitly verified and locked.

Only add an item here after implementation, testing, and explicit user approval.
Drafts, experiments, and in-progress work must never appear in this registry.
Locked UI standards are documented here for project-status answers and in the
README for developers. They are preservation requirements, not a claim that
the UI is technically immutable.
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
    (
        "Ön Büro üst alanı ve navigasyon",
        "OTELSYS Ön Büro başlığı ile üst alanın ve navigasyon çekmecesinin "
        "mevcut görünümü, ölçüleri, yerleşimi ve davranışı korunur.",
    ),
    (
        "İş günü ve saat konumu",
        "Mobil ekranda iş günü/tarih-saat bilgisinin mevcut konumu ve hizası "
        "kilitlidir; izinsiz taşınmaz veya yeniden düzenlenmez.",
    ),
    (
        "Gemini düğmesinin konumu",
        "Gemini açma düğmesinin üst alandaki mevcut konumu, ölçüsü ve "
        "davranışı korunur.",
    ),
    (
        "Oda Durumu alanı ve oda planı yerleşimi",
        "Oda Durumu başlığının altındaki renkler, Grup Check-in alanı, filtreler "
        "ve Yeni Rezervasyon kontrolü ile oda planının üst ayırıcının hemen "
        "altındaki mevcut konumu korunur.",
    ),
    (
        "Oda sağ-tık menüsü",
        "Sağ-tık menüsünün boyutu ve açılma konumu korunur.",
    ),
    (
        "Oda tek tıklama ve mavi bilgi penceresi",
        "Tek tıklama oda dosyası/detay bilgisini ve mavi bilgi penceresini "
        "mevcut tetikleme, zamanlama, görünüm, boyut, konum ve açılıp kapanma "
        "davranışıyla gösterir. Pencerenin metin içeriği genişletilebilir "
        "ve düzenlenebilir; diğer özellikleri izinsiz değiştirilmez.",
    ),
    (
        "Oda çift tıklama yönlendirmesi",
        "Dolu oda çift tıklanınca folyo detay ekranı; boş oda çift tıklanınca "
        "Walk-in ekranı; pembe rezervasyon durumundaki oda çift tıklanınca "
        "Check-in ekranı açılır. Bu yönlendirme ayrımı korunur.",
    ),
    (
        "Alt döviz kurları alanı",
        "Ekranın altındaki döviz kurları bölümünün mevcut konumu ve yerleşimi "
        "korunur.",
    ),
    (
        "Misafir Bilgi ekranı",
        "Folyo Detay ekranındaki misafir satırından veya Rezervasyon M Detay ekranındaki misafir satırından açılan Misafir Bilgi ekranının mevcut tasarımı, ölçüleri, alan yerleşimi, hizaları ve açılma davranışı kilitlidir. Her iki giriş noktası aynı misafir bilgi ekranını kullanır; kullanıcı açıkça izin vermedikçe bu ekran yeniden tasarlanmaz veya mevcut düzeni değiştirilmez.",
    ),
    (
        "Check-in iptali sonrası oda rezervasyona geri döner",
        "Check-in iptalinde oda planının mevcut durumu plan.status yerine "
        "plan.effective_status üzerinden değerlendirilir. NULL durumlu fakat "
        "ana rezervasyondan CHECKED_IN miras alan oda planı açıkça RESERVED "
        "yapılır; rezervasyonun toplu durumu NULL planları yanlışlıkla CHECKED_OUT "
        "sayamaz. Oda planından atanmış oda, Reservation.room veya "
        "ReservationAdditionalRoom boş olsa bile Oda Durumu ekranında görünür. "
        "İptal sonrası oda pembe Rezervasyon durumuna geri dönmeli; boş/müsait "
        "olarak kaybolmamalıdır. Tek oda ve plan-only oda ataması için regresyon "
        "testi zorunludur. Bu kural oda durum ekranının kilitli renk ve davranış "
        "standardını korur.",
    ),
    (
        "Check-in formu: rezervasyon sahibi dolu + ikinci misafir boş",
        "Tek oda rezervasyonunda check-in formu açılırken iki kişilik rezervasyonda "
        "tam iki misafir kartı gösterilir: Misafir 1 Soyad/Ad alanları rezervasyon "
        "başlık adından (ör. Kamil Murtazaoğlu) ön doldurulur; Misafir 2 tüm alanları "
        "boş bırakılır. Ana rezervasyon durumu CHECKED_IN görünse bile tek oda "
        "ReservationRoomPlan.effective_status RESERVED ise oda yeniden check-in "
        "bekliyor kabul edilir. İkinci boş kart veya eksik kimlik bilgileri check-in "
        "işlemini engellemez; yalnızca geçerli ve tamamlanmış misafir formları Guest "
        "kaydı olarak kaydedilir. Check-in onayında bekleyen oda planı CHECKED_IN "
        "yapılır. Çok odalı oda-bazlı check-in davranışı ve diğer kilitli kurallar "
        "değiştirilmez.",
    ),
    (
        "Check-in sonrası oda ekranına güvenli dönüş",
        "Başarılı bireysel check-in işleminden sonra kullanıcı mutlaka oda ekranına yönlendirilir. Geçici veya eksik misafir kaydı, oda kartlarının/konaklama sayısının oluşturulması sırasında HTTP 500 hatasına neden olamaz. Eksik ilişkiler güvenli biçimde ele alınır ve bu akış için regresyon testi korunur.",
    ),
    (
        "Rezervasyon oda seçimi ve oda atama alanı",
        "Rezervasyon ekranındaki oda seçimi, oda tipi/oda numarası seçimi, "
        "oda planına kaydetme ve seçilen odanın Gelecekler listesi ile oda "
        "kartlarında doğru görünmesi onaylanmış akıştır. Bu alanın mevcut "
        "yerleşimi, kontrolleri, seçim davranışı, kayıt bağlantıları ve "
        "ekranlar arası veri tutarlılığı kilitlidir. Kullanıcı açıkça bu "
        "alana değişiklik izni vermedikçe yeniden tasarlanmaz, taşınmaz, "
        "kontrolleri değiştirilmez veya çalışan davranışı bozulacak şekilde "
        "başka akışlarla birleştirilmez. İlgili her geliştirmede oda planı, "
        "Reservation.room ve ReservationAdditionalRoom tutarlılığı ile "
        "Gelecekler ve oda kartı gösterimi regresyon testleriyle korunur.",
    ),
    (
        "Çok odalı rezervasyonda misafir detay ekranına erişim",
        "Rezervasyon oda planına bağlı misafir detay bağlantısı oda planı kimliğini "
        "ve misafir satırı numarasını taşır. Oda planındaki ilk planlanan kişi "
        "sayısı, ek misafir satırının müşteri kartını açmasını engellemez. "
        "İkinci misafir satırının Müşteri Bilgi ekranını açması doğrulanmıştır. "
        "Bu kilit, doğru oda planı üzerinden müşteri detay ekranının açılmasını "
        "kapsar. Müşteri Bilgi ekranında girilen/kaydedilen kişi bilgilerinin "
        "Rezervasyon > Müşteri ve Folyo Detay ekranlarında karşılıklı güncellenmesi "
        "ayrıca doğrulanmış ve ayrı bir kilitli standart olarak kaydedilmiştir. "
        "Bu madde yalnızca müşteri kartına erişim davranışını tarif eder.",
    ),
    (
        "Kişi bilgilerinin Rezervasyon ve Folyo Detay arasında senkronizasyonu",
        "Bir misafirin kişi bilgileri Rezervasyon > Müşteri ekranından veya Folyo "
        "Detay üzerinden düzenlendiğinde diğer ekran da aynı güncel bilgileri "
        "göstermelidir. Ad, soyad ve misafir formunda kaydedilen kişi bilgileri "
        "tek ve tutarlı misafir kaydını yansıtır; ekranlardan biri eski bilgiyle "
        "kalamaz. Bu karşılıklı güncelleme davranışı kullanıcı tarafından "
        "doğrulanmış ve kilitlenmiştir. Yeni geliştirmeler bu senkronizasyonu "
        "bozamaz; ilgili kayıt ve ekran regresyon testleri korunmalıdır.",
    ),
    (
        "Misafir sayısı ve geçmiş kayıt ayrımı",
        "Rezervasyondaki ilk rezerve edilen kişi sayısı Reservation.original_guest_count "
        "alanından gelir ve kesinlikle değiştirilemez. Misafir satırı ekleme veya "
        "çıkarma bu tarihsel sayıyı hiçbir koşulda artırmaz ya da azaltmaz. "
        "Operasyonel satır sayısı ayrıdır; satır ekleme/çıkarma sonrasında "
        "Rezervasyon > Müşteri ve Folyo Detay ekranları aynı güncel operasyonel "
        "satır sayısını birlikte göstermelidir. İlk sayı 2 iken eklemede iki "
        "ekranda 3 satır, boş satır silmede iki ekranda yeniden 2 satır görünür; "
        "ilk rezervasyon sayısı her durumda 2 kalır. Folyo Detay operasyonel "
        "misafir satırlarını gösterir; çıkış yapmış dolu misafir satırları "
        "Rezervasyon ekranında geçmiş kaydı olarak kırmızı gösterilir, boş "
        "satırlar tamamlanmış misafir gibi işaretlenmez. Kırmızı geçmiş satırında "
        "Check-in ve Check-out tarihleri beyaz/disabled tarih kutuları olarak "
        "gösterilmez; aynı sütunlarda okunur GG.AA.YYYY metni olarak kalır. "
        "Check-out metni önce Guest.check_out_date, bu alan boşsa Guest.checked_out_at "
        "tarihinden üretilir. Tarihler salt okunur kalır; geçmiş kaydın diğer "
        "işlemleri ve kırmızı görünümü değişmez.",
    ),
    (
        "Rezervasyon > Müşteri sekmesi misafir tablosu",
        "Rezervasyon düzenleme ekranındaki Müşteri sekmesinin mevcut görünümü, "
        "yerleşimi, tablo genişliği, satır aralıkları, satır renklendirmesi, "
        "başlıkları, sütun sırası ve işlem kontrolleri kilitlidir. Tablo sütun "
        "sırası TIP, ODA, SIRA, AD, SOYAD, M.DETAY, CHECK-IN, CHECK-OUT, "
        "KAYIT ZAMANI, M.ARAMA, M.SİL, REG.KART ve ODA İPTAL olarak korunur. "
        "Tablonun üstündeki 'İlk rezervasyon kişi sayısı' değeri daima "
        "Reservation.original_guest_count alanından gelir ve kesinlikle "
        "değiştirilemez. Sonradan eklenen operasyonel misafir satırları SIRA "
        "alanında devam eder. Satır ekleme/çıkarma sonrasında Rezervasyon > "
        "Müşteri ve Folyo Detay ekranları aynı operasyonel satır sayısını "
        "birlikte günceller; ekranlardan biri eski sayı ile kalamaz. İlk sayı "
        "2 iken eklemede iki ekranda 3 satır, boş satır silmede iki ekranda "
        "yeniden 2 satır görünür; tarihsel ilk rezervasyon sayısı daima 2 kalır. "
        "Dinamik oda, kişi, tarih ve satır verileri güncel kayıtlardan gösterilir. "
        "M.SİL yalnızca seçilen boş misafir satırını kaldırır; ana rezervasyon "
        "formunu göndermemeli, sayfayı/rezervasyon penceresini kapatmamalı veya "
        "Kaydet/Yeni/Sil/Vazgeç ve diğer araç çubuğu düğmelerini gizlememelidir. "
        "Satır kaldırıldıktan sonra yalnızca müşteri tablosu güncellenir. "
        "Ad/soyad alanlarının odak kaybında çalışan mevcut kişi bilgisi otomatik "
        "senkronizasyonu korunur; bu davranış M.SİL işlemiyle karıştırılmaz. "
        "Bu kilit ekranın sunumunu ve doğrulanmış satır sayısı davranışını "
        "korur; gerçek misafir profilinin kalıcılığı ve oda planına bağlanması "
        "ayrıca doğrulanmalıdır.",
    ),
    (
        "Rezervasyon Kaydet sonrası Folyo Detay'a dönüş",
        "Rezervasyon ekranında Kaydet işlemi başarılı biçimde tamamlandığında aynı "
        "rezervasyonun Folyo Detay ekranına dönülür. Ayrı sekmede açılan rezervasyon "
        "penceresi kapanır; tarayıcı pencereyi kapatmayı engellerse aynı rezervasyonun "
        "Folyo Detay adresine yönlendirilir. Modal/iframe içindeki rezervasyon ekranı "
        "kaydedildiğinde üst pencere Folyo Detay'a geçer. Kaydet başarısızsa pencere "
        "kapanmaz ve hata ekranda kalır. Bu yönlendirme, kişi bilgisi otomatik "
        "senkronizasyonunu, ilk rezervasyon kişi sayısı kilidini ve M.SİL'in yalnızca "
        "satır silme davranışını değiştiremez.",
    ),
    (
        "Rezervasyon grup adı ile gerçek misafir listesinin ayrılması",
        "Rezervasyonun ana/grup adı (örneğin Kamil Murtazaoğlu) rezervasyon "
        "başlığı/grup etiketi olarak korunur; gerçek konaklayan misafir sayılmaz "
        "ve Guest kaydı gibi oda kartı veya Folyo Detay Misafir Listesi'ne "
        "eklenmez. Rezervasyona ait gerçek Guest kayıtları varsa, oda kartı ve "
        "Folyo Detay misafir listeleri yalnızca ilgili rezervasyon/oda planına "
        "bağlı gerçek misafir kayıtlarını gösterir. Kayıtlı misafir başka bir "
        "odaya atanmışsa veya seçili odada henüz misafir yoksa grup adı o boş "
        "listeye yedek misafir olarak eklenmez. Rezervasyon adı ve grup bilgisi "
        "kendi alanlarında değişmeden kalır. Yalnızca rezervasyonda henüz hiçbir "
        "Guest kaydı yoksa eski yedek başlık gösterimi kullanılabilir; bu "
        "gösterim gerçek misafir kaydı veya kişi sayımı değildir. Bu kural oda "
        "kartı ve Folyo Detay için kilitlidir; regresyon testleri korunur.",
    ),
    (
        "Ülke otomatik tamamlama klavye seçimi ve sonraki alana geçiş",
        "Ülke arama alanına yazılan kod veya isimle eşleşen seçenekler listelenir. "
        "Aşağı/yukarı ok tuşları seçenekler arasında gezinir. Kullanıcı bir "
        "seçeneği ok tuşuyla vurguladıktan sonra Tab tuşuna bastığında vurgulanan "
        "ülke seçilir ve formdaki sonraki boş, etkin alana odaklanılır. Shift+Tab "
        "geri gezinme davranışını korur. Bu standart misafir bilgi formları ve "
        "aynı ülke seçici bileşenini kullanan tüm ekranlarda geçerlidir. "
        "Fareyle seçim ve mobil dokunmatik kullanım da çalışmaya devam eder. "
        "Bu klavye akışı kullanıcı açıkça izin vermedikçe değiştirilemez; "
        "regresyon testleri korunur.",
    ),
    (
        "Gemini proje checklist başlık hizası",
        "OTELSYS PROJE CHECKLIST başlığı, ekranın veya sohbet panelinin değil, "
        "Gemini yanıt baloncuğunun kendi kullanılabilir iç genişliğine göre "
        "yatayda tam ortalanır; baloncuğun sol ve sağ iç kenarlarına eşit "
        "uzaklıkta görünür. Yeşil tikler, checklist maddeleri, açıklamalar ve "
        "ayırıcı çizgiler soldan hizalı kalır.",
    ),
)

LOCKED_UI_CHANGE_POLICY = (
    "Rezervasyon oda seçimi/atama alanı da kilitli standarttır; kullanıcı bu "
    "alana açıkça değişiklik izni vermedikçe yerleşimi, kontrolleri, seçim ve "
    "kayıt davranışı değiştirilmez. Oda planı ile ana rezervasyon oda bağlantıları "
    "ve Gelecekler/oda kartı görünümü birlikte korunur. "
    "Kilitli alanlar, kullanıcı ilgili alanı açıkça değiştirmeye izin vermedikçe "
    "yeniden tasarlanmaz, taşınmaz, boyutlandırılmaz veya davranışı değiştirilmez. "
    "Rezervasyon > Müşteri sekmesindeki misafir tablosunun görünümü, "
    "TIP/ODA/SIRA/AD/SOYAD/M.DETAY/CHECK-IN/CHECK-OUT/KAYIT ZAMANI/"
    "M.ARAMA/M.SİL/REG.KART/ODA İPTAL sütun sırası ve işlem kontrolleri de "
    "kullanıcı açıkça izin vermedikçe değiştirilmez. 'İlk rezervasyon kişi "
    "sayısı' göstergesi Reservation.original_guest_count alanını yansıtır; "
    "ek misafir satırları bu tarihsel değeri hiçbir koşulda değiştiremez. "
    "Satır ekleme/çıkarma sonrasında Rezervasyon > Müşteri ve Folyo Detay "
    "ekranlarının operasyonel satır sayısı birlikte güncellenir ve eşit kalır. "
    "Ülke otomatik tamamlama klavye akışı da kilitlidir: ok tuşlarıyla " 
    "seçenek vurgulama, Tab ile seçimi onaylayıp sonraki boş etkin alana " 
    "ilerleme ve Shift+Tab ile geri gezinme korunur. "    "Yeni özellikler mümkün olduğunca bu alanlardan bağımsız uygulanır. "
    "Kilitli alanlara dokunabilecek her değişiklikte ilgili regresyon kontrolleri "
    "yapılır. Mavi bilgi penceresinin metin içeriği bu korumanın dışındadır ve "
    "kullanıcı isteğiyle güncellenebilir. Gemini PROJE CHECKLIST başlığı "
    "daima yanıt baloncuğunun iç genişliğine göre ortalı; maddeler, açıklamalar "
    "ve ayırıcılar soldan hizalı tutulur."
)


OPEN_PROJECT_ITEMS = (
    (
        "Misafirin doğru oda planına bağlanması ve tüm yaşam döngüsü testleri — AÇIK",
        "Kişi bilgilerinin Rezervasyon > Müşteri ve Folyo Detay ekranlarında "
        "karşılıklı güncellenmesi kilitlidir ve tamamlanmıştır. Açık kalan iş; "
        "her misafirin doğru Reservation, ReservationRoomPlan ve satır numarasına "
        "kalıcı bağlandığının veritabanı düzeyinde doğrulanması, çok odalı "
        "rezervasyonlarda doğru odada görünmesi ve ekleme/boş satır silme/"
        "check-in/check-out akışlarının regresyon testleriyle birlikte "
        "tamamlanmasıdır. Bu kalan işler kişi bilgisi senkronizasyonu kilidini "
        "geri açmaz veya değiştirmez.",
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
        "kilitli alanlar",
        "kilitlenen arayuz",
        "arayuz standartlari",
    )
    return any(phrase in normalized for phrase in phrases)


def project_status_reply():
    """Return completed/locked work as a plain-text checklist for Gemini chat."""
    lines = [
        "OTELSYS PROJE CHECKLIST",
        "",
    ]
    for title, detail in LOCKED_PROJECT_ITEMS:
        lines.extend((
            f"✅ {title}",
            detail,
            "",
            "────────────────────────",
            "",
        ))
    lines.extend((
        "DEVAM EDEN / HENÜZ KİLİTLENMEYEN İŞLER",
        "",
    ))
    for title, detail in OPEN_PROJECT_ITEMS:
        lines.extend((f"⏳ {title}", detail, ""))
    lines.extend((
        "Kilitli alanlar için geliştirme standardı",
        LOCKED_UI_CHANGE_POLICY,
        "",
        "Bu liste yalnızca test edilip onaylanmış ve kilitlenmiş işleri gösterir. "
        "Taslaklar, denemeler ve devam eden çalışmalar bu listede yer almaz.",
    ))
    return "\n".join(lines)
