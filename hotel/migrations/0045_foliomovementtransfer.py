# Generated for append-only room-to-master movement allocations.
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("hotel", "0044_reservationfolio"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="FolioMovementTransfer",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("amount_try", models.DecimalField(decimal_places=2, max_digits=14)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("audit_posting", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="folio_transfers", to="hotel.nightauditposting")),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="folio_movement_transfers", to=settings.AUTH_USER_MODEL)),
                ("master_folio", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="transfers", to="hotel.reservationfolio")),
                ("manual_posting", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="folio_transfers", to="hotel.manualposting")),
                ("payment", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="folio_transfers", to="hotel.roompayment")),
                ("source_room_plan", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="folio_transfers", to="hotel.reservationroomplan")),
            ],
            options={"ordering": ["created_at", "pk"]},
        ),
        migrations.AddConstraint(
            model_name="foliomovementtransfer",
            constraint=models.UniqueConstraint(condition=models.Q(("payment__isnull", False)), fields=("payment",), name="one_master_transfer_per_payment"),
        ),
        migrations.AddConstraint(
            model_name="foliomovementtransfer",
            constraint=models.UniqueConstraint(condition=models.Q(("manual_posting__isnull", False)), fields=("manual_posting",), name="one_master_transfer_per_manual_posting"),
        ),
        migrations.AddConstraint(
            model_name="foliomovementtransfer",
            constraint=models.UniqueConstraint(condition=models.Q(("audit_posting__isnull", False)), fields=("audit_posting",), name="one_master_transfer_per_audit_posting"),
        ),
        migrations.AddConstraint(
            model_name="foliomovementtransfer",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(("payment__isnull", False), ("manual_posting__isnull", True), ("audit_posting__isnull", True))
                    | models.Q(("payment__isnull", True), ("manual_posting__isnull", False), ("audit_posting__isnull", True))
                    | models.Q(("payment__isnull", True), ("manual_posting__isnull", True), ("audit_posting__isnull", False))
                ),
                name="folio_transfer_exactly_one_source",
            ),
        ),
    ]
