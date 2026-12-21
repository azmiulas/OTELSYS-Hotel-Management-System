from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("hotel", "0056_reservation_guest_draft_dates"),
    ]

    operations = [
        migrations.AlterField(
            model_name="guest",
            name="citizenship",
            field=models.CharField(blank=True, choices=[("TR", "T.C. vatandaşı"), ("OTHER", "Yabancı")], max_length=5, verbose_name="Vatandaşlık durumu"),
        ),
        migrations.AlterField(
            model_name="guest",
            name="nationality",
            field=models.CharField(blank=True, max_length=100, verbose_name="Uyruk"),
        ),
        migrations.AlterField(
            model_name="guest",
            name="document_number",
            field=models.CharField(blank=True, max_length=50, verbose_name="Kimlik / pasaport numarası"),
        ),
        migrations.AlterField(
            model_name="guest",
            name="document_type",
            field=models.CharField(blank=True, max_length=50, verbose_name="Kimlik tipi"),
        ),
        migrations.AlterField(
            model_name="guest",
            name="title",
            field=models.CharField(blank=True, max_length=50, verbose_name="Ünvan"),
        ),
        migrations.AlterField(
            model_name="guest",
            name="last_name",
            field=models.CharField(blank=True, max_length=100, verbose_name="Soyad"),
        ),
        migrations.AlterField(
            model_name="guest",
            name="first_name",
            field=models.CharField(blank=True, max_length=100, verbose_name="Ad"),
        ),
        migrations.AlterField(
            model_name="guest",
            name="birth_date",
            field=models.DateField(blank=True, null=True, verbose_name="Doğum tarihi"),
        ),
        migrations.AlterField(
            model_name="guest",
            name="marital_status",
            field=models.CharField(blank=True, max_length=50, verbose_name="Medeni hal"),
        ),
        migrations.AlterField(
            model_name="guest",
            name="gender",
            field=models.CharField(blank=True, max_length=50, verbose_name="Cinsiyet"),
        ),
    ]
