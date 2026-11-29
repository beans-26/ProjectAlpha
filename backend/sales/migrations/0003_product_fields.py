"""Add description, image, and is_available to Product and populate sample descriptions."""

from django.db import migrations, models


def populate_descriptions(apps, schema_editor):
    Product = apps.get_model("sales", "Product")
    descriptions = {
        "COF-101": "Single-origin dark roast beans brewed fresh to order.",
        "BEV-204": "Ceremonial-grade Uji matcha whisked with creamy oat milk.",
        "BAK-301": "Flaky laminated butter croissant baked every morning.",
        "FOD-410": "Warm ciabatta sandwich with smoked turkey, provolone, and herb aioli.",
        "BEV-118": "18-hour slow-steeped cold brew coffee in a chilled grab-and-go bottle.",
        "BAK-319": "Rich cocoa muffin folded with dark chocolate chunks.",
    }
    for sku, desc in descriptions.items():
        Product.objects.filter(sku=sku, description="").update(description=desc)


class Migration(migrations.Migration):

    dependencies = [
        ("sales", "0002_seed_sample_data"),
    ]

    operations = [
        migrations.AddField(
            model_name="product",
            name="description",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="product",
            name="image",
            field=models.ImageField(blank=True, null=True, upload_to="products/"),
        ),
        migrations.AddField(
            model_name="product",
            name="is_available",
            field=models.BooleanField(default=True),
        ),
        migrations.RunPython(populate_descriptions, migrations.RunPython.noop),
    ]
