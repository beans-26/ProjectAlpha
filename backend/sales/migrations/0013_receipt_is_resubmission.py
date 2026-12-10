from django.db import migrations, models


def mark_existing_resubmissions(apps, schema_editor):
    # Before an order could carry several screenshots, only sequence 1 came with the order;
    # every later screenshot was a re-send after a rejection.
    ReceiptSubmission = apps.get_model("sales", "ReceiptSubmission")
    ReceiptSubmission.objects.filter(sequence__gt=1).update(is_resubmission=True)


class Migration(migrations.Migration):
    dependencies = [
        ("sales", "0012_online_closed_at"),
    ]

    operations = [
        migrations.AddField(
            model_name="receiptsubmission",
            name="is_resubmission",
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(mark_existing_resubmissions, migrations.RunPython.noop),
    ]
