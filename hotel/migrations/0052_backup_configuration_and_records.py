# Generated for persistent OTELSYS backup configuration and history.
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
import django.utils.timezone


class Migration(migrations.Migration):
    dependencies = [
        ("hotel", "0051_allow_negative_payment_posting"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="BackupConfiguration",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("enabled", models.BooleanField(default=False, verbose_name="Yedekleme etkin")),
                ("destination", models.CharField(choices=[("database_staging", "Mevcut PostgreSQL alanı (geçici)"), ("private_object_storage", "Özel bulut depolama"), ("company_sftp", "Firma sunucusu (SFTP)"), ("both_external", "Bulut ve firma sunucusu")], default="database_staging", max_length=32, verbose_name="Yedek hedefi")),
                ("retention_days", models.PositiveSmallIntegerField(default=30, verbose_name="Saklama süresi (gün)")),
                ("schedule", models.CharField(default="Günlük", max_length=80, verbose_name="Plan")),
                ("destination_label", models.CharField(blank=True, max_length=160, verbose_name="Hedef açıklaması")),
                ("company_server_host", models.CharField(blank=True, max_length=255, verbose_name="Firma sunucusu adresi")),
                ("company_server_username", models.CharField(blank=True, max_length=128, verbose_name="SFTP kullanıcı adı")),
                ("secret_reference", models.CharField(blank=True, help_text="Parola veya anahtarın kendisi değil; sunucu ortamındaki secret değişkeninin adı.", max_length=160, verbose_name="Gizli anahtar referansı")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="Son güncelleme")),
                ("updated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="updated_backup_configurations", to=settings.AUTH_USER_MODEL)),
            ],
            options={"verbose_name": "Yedekleme yapılandırması", "verbose_name_plural": "Yedekleme yapılandırması"},
        ),
        migrations.CreateModel(
            name="BackupRecord",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(db_index=True, default=django.utils.timezone.now, verbose_name="Başlangıç")),
                ("completed_at", models.DateTimeField(blank=True, null=True, verbose_name="Tamamlanma")),
                ("status", models.CharField(choices=[("running", "Devam ediyor"), ("succeeded", "Başarılı"), ("failed", "Başarısız"), ("restore_tested", "Geri yükleme test edildi")], db_index=True, default="running", max_length=20, verbose_name="Durum")),
                ("destination_label", models.CharField(blank=True, max_length=160, verbose_name="Hedef")),
                ("archive_name", models.CharField(blank=True, max_length=255, verbose_name="Arşiv dosyası")),
                ("archive_size_bytes", models.PositiveBigIntegerField(blank=True, null=True, verbose_name="Boyut (bayt)")),
                ("sha256", models.CharField(blank=True, max_length=64, verbose_name="SHA-256")),
                ("encrypted", models.BooleanField(default=False, verbose_name="Şifreli")),
                ("storage_object_key", models.CharField(blank=True, max_length=512, verbose_name="Depolama nesne anahtarı")),
                ("restore_tested_at", models.DateTimeField(blank=True, null=True, verbose_name="Son geri yükleme testi")),
                ("error_code", models.CharField(blank=True, max_length=80, verbose_name="Hata kodu")),
                ("error_summary", models.TextField(blank=True, verbose_name="Hata özeti")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="created_backup_records", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"], "verbose_name": "Veritabanı yedeği", "verbose_name_plural": "Veritabanı yedekleri"},
        ),
    ]
