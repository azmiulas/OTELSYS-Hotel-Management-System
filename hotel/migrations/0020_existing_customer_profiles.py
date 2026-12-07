from django.db import migrations


def create_profiles(apps, schema_editor):
    Customer = apps.get_model("hotel", "Customer")
    Guest = apps.get_model("hotel", "Guest")
    fields = (
        "first_name", "last_name", "nationality", "turkish_identity_number",
        "document_number", "document_type", "title", "birth_date", "marital_status",
        "gender", "residence_address", "birthplace", "registry_province", "registry_district",
    )
    for guest in Guest.objects.using(schema_editor.connection.alias).filter(customer__isnull=True).iterator():
        customer = Customer.objects.using(schema_editor.connection.alias).create(
            credit_type="", **{field: getattr(guest, field) for field in fields}
        )
        guest.customer_id = customer.pk
        guest.save(using=schema_editor.connection.alias, update_fields=["customer"])


class Migration(migrations.Migration):
    dependencies = [("hotel", "0019_customer_guest_customer")]
    operations = [migrations.RunPython(create_profiles, migrations.RunPython.noop)]
