from django.db import migrations, models
import django.db.models.deletion


ROOMS = [
    ("100A", "STD"), ("100B", "STD"), ("100C", "STD"), ("100D", "SUIT"),
    ("101", "SUIT"), ("102", "STUDIO"), ("103", "TWN"), ("104", "STD"),
    ("105", "TWN"), ("106", "ECO"), ("107", "STD"), ("108", "ECO"), ("109", "ECO"),
    ("201", "STUDIO"), ("202", "STUDIO"), ("203", "TWN"), ("204", "STD"),
    ("205", "TWN"), ("206", "ECO"), ("207", "STD"), ("208", "STD"), ("209", "QUAD"),
    ("301", "STUDIO"), ("302", "STUDIO"), ("303", "TWN"), ("304", "STD"),
    ("305", "TWN"), ("306", "ECO"), ("307", "STD"), ("308", "STD"), ("309", "QUAD"),
    ("401", "STUDIO"), ("402", "STUDIO"), ("403", "TWN"), ("404", "STD"),
    ("405", "TWN"), ("406", "ECO"), ("407", "STD"), ("408", "STD"), ("409", "QUAD"),
    ("501", "STUDIO"), ("502", "STUDIO"), ("503", "TWN"), ("504", "STD"),
    ("505", "TWN"), ("506", "ECO"), ("507", "STD"), ("508", "STD"), ("509", "ECO"),
    ("601A", "PENTHOUSE"), ("602B", "STD"), ("603C", "STD"), ("604D", "SUIT"),
]


def create_rooms(apps, schema_editor):
    # The initial 53-room catalog belongs only to the legacy/default Cheya DB.
    # Aston receives its own 22-room inventory through import_aston_inventory.
    if schema_editor.connection.alias != "default":
        return
    Room = apps.get_model("hotel", "Room")
    Room.objects.using(schema_editor.connection.alias).bulk_create(
        [Room(number=number, room_type=room_type) for number, room_type in ROOMS]
    )


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Room",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("number", models.CharField(max_length=10, unique=True, verbose_name="Oda numarası")),
                ("room_type", models.CharField(max_length=30, verbose_name="Oda tipi")),
            ],
            options={
                "verbose_name": "oda",
                "verbose_name_plural": "odalar",
                "ordering": ["number"],
            },
        ),
        migrations.CreateModel(
            name="Reservation",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("reservation_id", models.CharField(max_length=30, unique=True, verbose_name="Rezervasyon numarası")),
                ("guest_first_name", models.CharField(max_length=100, verbose_name="Ad")),
                ("guest_last_name", models.CharField(max_length=100, verbose_name="Soyad")),
                ("phone", models.CharField(blank=True, max_length=40, verbose_name="Telefon")),
                ("email", models.EmailField(blank=True, max_length=254, verbose_name="E-posta")),
                ("room_type", models.CharField(max_length=30, verbose_name="Rezervasyon oda tipi")),
                ("room_count", models.PositiveSmallIntegerField(default=1, verbose_name="Oda sayısı")),
                ("guest_count", models.PositiveSmallIntegerField(default=1, verbose_name="Kişi sayısı")),
                ("children_count", models.PositiveSmallIntegerField(default=0, verbose_name="Çocuk sayısı")),
                ("board", models.CharField(blank=True, max_length=40, verbose_name="Pansiyon")),
                ("price", models.DecimalField(decimal_places=2, default=0, max_digits=10, verbose_name="Fiyat")),
                ("currency", models.CharField(default="TRY", max_length=3, verbose_name="Para birimi")),
                ("check_in", models.DateField(verbose_name="Giriş tarihi")),
                ("check_out", models.DateField(verbose_name="Çıkış tarihi")),
                ("status", models.CharField(choices=[("Rezervasyon", "Rezervasyon"), ("Check-in", "Check-in"), ("Check-out", "Check-out")], default="Rezervasyon", max_length=20, verbose_name="Durum")),
                ("checked_out_at", models.DateTimeField(blank=True, null=True, verbose_name="Çıkış zamanı")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Oluşturulma zamanı")),
                ("room", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="reservations", to="hotel.room")),
            ],
            options={
                "verbose_name": "rezervasyon",
                "verbose_name_plural": "rezervasyonlar",
                "ordering": ["-created_at"],
                "indexes": [
                    models.Index(fields=["room", "status", "check_out"], name="hotel_room_status_idx"),
                    models.Index(fields=["check_in", "check_out"], name="hotel_stay_dates_idx"),
                ],
            },
        ),
        migrations.RunPython(create_rooms, migrations.RunPython.noop),
    ]
