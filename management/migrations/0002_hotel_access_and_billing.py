from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("management", "0001_initial")]
    operations = [
        migrations.CreateModel(name="SubscriptionPlan", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("name", models.CharField(max_length=80, unique=True)),
            ("code", models.SlugField(max_length=40, unique=True)),
            ("annual_price", models.DecimalField(decimal_places=2, default=0, max_digits=12)),
            ("currency", models.CharField(default="TRY", max_length=3)),
            ("trial_days", models.PositiveSmallIntegerField(default=15)),
            ("is_active", models.BooleanField(default=True)),
            ("description", models.TextField(blank=True)),
        ], options={"ordering": ["annual_price", "name"]}),
        migrations.CreateModel(name="HotelUserAccess", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("user_id", models.PositiveBigIntegerField(db_index=True)),
            ("role", models.CharField(choices=[("manager", "Otel Yöneticisi"), ("front_office", "Ön Büro"), ("accounting", "Muhasebe"), ("staff", "Personel")], default="staff", max_length=24)),
            ("is_active", models.BooleanField(default=True)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("hotel", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="user_access", to="management.hotel")),
        ]),
        migrations.AddConstraint(model_name="hoteluseraccess", constraint=models.UniqueConstraint(fields=("hotel", "user_id"), name="unique_hotel_user_access")),
        migrations.CreateModel(name="HotelSubscription", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("status", models.CharField(choices=[("trial", "Deneme"), ("active", "Aktif"), ("past_due", "Ödeme Bekliyor"), ("expired", "Süresi Doldu"), ("suspended", "Askıya Alındı")], default="trial", max_length=16)),
            ("starts_at", models.DateField()), ("ends_at", models.DateField()),
            ("trial_ends_at", models.DateField(blank=True, null=True)),
            ("auto_renew", models.BooleanField(default=False)), ("notes", models.TextField(blank=True)),
            ("created_at", models.DateTimeField(auto_now_add=True)), ("updated_at", models.DateTimeField(auto_now=True)),
            ("hotel", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="subscriptions", to="management.hotel")),
            ("plan", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="subscriptions", to="management.subscriptionplan")),
        ], options={"ordering": ["-starts_at"]}),
        migrations.CreateModel(name="HotelPayment", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("amount", models.DecimalField(decimal_places=2, max_digits=12)), ("currency", models.CharField(default="TRY", max_length=3)),
            ("payment_date", models.DateField()), ("method", models.CharField(default="bank_transfer", max_length=24)),
            ("reference", models.CharField(blank=True, max_length=120)), ("receipt_file", models.CharField(blank=True, max_length=500)),
            ("status", models.CharField(choices=[("pending", "Onay Bekliyor"), ("approved", "Onaylandı"), ("rejected", "Reddedildi")], default="pending", max_length=12)),
            ("reviewed_by_user_id", models.PositiveBigIntegerField(blank=True, null=True)), ("reviewed_at", models.DateTimeField(blank=True, null=True)),
            ("review_note", models.TextField(blank=True)), ("created_at", models.DateTimeField(auto_now_add=True)),
            ("hotel", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="payments", to="management.hotel")),
            ("subscription", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="payments", to="management.hotelsubscription")),
        ], options={"ordering": ["-payment_date", "-created_at"]}),
    ]
