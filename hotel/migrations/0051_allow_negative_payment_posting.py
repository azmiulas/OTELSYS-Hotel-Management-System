from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("hotel", "0050_merge_parking_and_desk_folios"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="roompayment",
            name="room_payment_valid_amount_rate",
        ),
        migrations.AddConstraint(
            model_name="roompayment",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(("exchange_rate__gt", 0))
                    & models.Q(("discount_percent__gte", 0))
                    & models.Q(("discount_percent__lt", 100))
                    & (
                        models.Q(("amount__gt", 0), ("total_currency__gt", 0), ("total_try__gt", 0))
                        | models.Q(("amount__lt", 0), ("total_currency__lt", 0), ("total_try__lt", 0))
                    )
                ),
                name="room_payment_valid_amount_rate",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="manualposting",
            name="manual_posting_valid_amount_rate",
        ),
        migrations.AddConstraint(
            model_name="manualposting",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(("exchange_rate__gt", 0))
                    & models.Q(("discount_percent__gte", 0))
                    & models.Q(("discount_percent__lte", 100))
                    & (
                        models.Q(("amount__gt", 0), ("total_currency__gte", 0), ("total_try__gte", 0))
                        | models.Q(("amount__lt", 0), ("total_currency__lte", 0), ("total_try__lte", 0))
                    )
                ),
                name="manual_posting_valid_amount_rate",
            ),
        ),
    ]
