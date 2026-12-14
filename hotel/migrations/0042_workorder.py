import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
import django.utils.timezone


class Migration(migrations.Migration):
    dependencies = [
        ("hotel", "0041_reservation_activity_log"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="WorkOrder",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("service_status", models.CharField(choices=[("O.O.O", "O.O.O"), ("O.O.S", "O.O.S")], default="O.O.O", max_length=10)),
                ("work_type", models.CharField(blank=True, choices=[("Oda Tamirat", "Oda Tamirat"), ("Oda Temizlik", "Oda Temizlik"), ("Yemek Servis", "Yemek Servis")], max_length=40)),
                ("priority", models.CharField(choices=[("Düşük", "Düşük"), ("Normal", "Normal"), ("Önemli", "Önemli"), ("Acil", "Acil")], default="Normal", max_length=20)),
                ("department", models.CharField(blank=True, choices=[("Housekeeping", "Housekeeping"), ("Teknik Servis", "Teknik Servis")], max_length=30)),
                ("document_number", models.CharField(blank=True, db_index=True, max_length=40)),
                ("description", models.TextField(blank=True)),
                ("reported_by", models.CharField(blank=True, max_length=150)),
                ("reported_at", models.DateField(default=django.utils.timezone.localdate)),
                ("technician", models.CharField(blank=True, max_length=150)),
                ("action_taken", models.TextField(blank=True)),
                ("start_date", models.DateField()),
                ("end_date", models.DateField()),
                ("completed", models.BooleanField(default=False)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
                ("room", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="work_orders", to="hotel.room")),
            ],
            options={"verbose_name": "iş emri", "verbose_name_plural": "iş emirleri", "ordering": ["-created_at", "-pk"]},
        ),
        migrations.CreateModel(
            name="WorkOrderAttachment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("file", models.FileField(upload_to="work-orders/%Y/%m/")),
                ("original_name", models.CharField(blank=True, max_length=255)),
                ("uploaded_at", models.DateTimeField(auto_now_add=True)),
                ("work_order", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="attachments", to="hotel.workorder")),
            ],
        ),
    ]
