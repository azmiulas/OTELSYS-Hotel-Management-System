from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("hotel", "0018_room_plan_master_folio_isolation"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="nightauditposting",
            name="one_posting_per_audit_reservation",
        ),
        migrations.AddConstraint(
            model_name="nightauditposting",
            constraint=models.UniqueConstraint(
                fields=("audit", "reservation"),
                condition=models.Q(room_plan__isnull=True),
                name="one_legacy_posting_per_audit_reservation",
            ),
        ),
        migrations.AddConstraint(
            model_name="nightauditposting",
            constraint=models.UniqueConstraint(
                fields=("audit", "room_plan"),
                condition=models.Q(room_plan__isnull=False),
                name="one_posting_per_audit_room_plan",
            ),
        ),
    ]
