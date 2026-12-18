from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("hotel", "0048_desk_folios"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="deskfolio",
            name="one_desk_folio_per_day_kind",
        ),
        migrations.AddField("deskfolio", "opening_date", models.DateField(blank=True, null=True)),
        migrations.AddField("deskfolio", "closing_date", models.DateField(blank=True, null=True)),
        migrations.AddField("deskfolio", "agency", models.CharField(blank=True, max_length=100)),
        migrations.AddField("deskfolio", "customer", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="desk_folios", to="hotel.customer")),
        migrations.AddField("deskfolio", "branch", models.CharField(blank=True, max_length=30)),
        migrations.AddField("deskfolio", "payment_type", models.CharField(blank=True, max_length=20)),
        migrations.AddField("deskfolio", "credit_type", models.CharField(blank=True, max_length=20)),
        migrations.AddField("deskfolio", "currency", models.CharField(choices=[("TRY", "TRY"), ("USD", "USD"), ("EUR", "EUR"), ("GBP", "GBP"), ("CHF", "CHF"), ("AUD", "AUD"), ("CAD", "CAD")], default="TRY", max_length=3)),
        migrations.AddField("deskfolio", "notes", models.CharField(blank=True, max_length=500)),
        migrations.AlterField(
            model_name="deskfolio",
            name="kind",
            field=models.CharField(choices=[("cash", "Peşin Folyo"), ("telephone", "Telefon Folyo"), ("custom", "Desk Folyo")], max_length=12),
        ),
        migrations.AlterField(
            model_name="deskfolio",
            name="number",
            field=models.CharField(max_length=4),
        ),
        migrations.AddConstraint(
            model_name="deskfolio",
            constraint=models.UniqueConstraint(fields=("business_date", "number"), name="one_desk_folio_number_per_day"),
        ),
    ]
