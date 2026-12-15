from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("hotel", "0016_foliochangelog"),
    ]

    operations = [
        migrations.AddField(
            model_name="reservationnightlyrate",
            name="channel",
            field=models.CharField(
                choices=[("ECO", "ECO"), ("MANUEL", "Manuel")],
                default="ECO",
                max_length=20,
                verbose_name="Kanal yönetimi",
            ),
        ),
    ]
