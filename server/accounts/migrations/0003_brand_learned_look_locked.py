from django.db import migrations, models


def lock_hand_set_colours(apps, schema_editor):
    # Before this, every colour on a brand was either read from its website or set by hand, and
    # nothing told them apart. A brand with no website can only have been set by hand: keep those
    # values ahead of anything the recorder learns. A brand with a website stays unlocked, so the
    # product's look (read while recording) now wins over the website's guess.
    Brand = apps.get_model("accounts", "Brand")
    defaults = {"primary": "#fb651e", "accent": "#16140f", "background": "#f5f5ee", "text": "#16140f"}
    for brand in Brand.objects.filter(website=""):
        keys = [f"colors.{k}" for k, v in (brand.colors or {}).items() if k in defaults and v != defaults[k]]
        if keys:
            brand.locked = keys
            brand.save(update_fields=["locked"])


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0002_brand_auto_refresh_brand_auto_refresh_publish_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="brand",
            name="learned_look",
            field=models.JSONField(blank=True, default=dict, help_text="The product's look as the recorder last read it from the live app."),
        ),
        migrations.AddField(
            model_name="brand",
            name="locked",
            field=models.JSONField(blank=True, default=list, help_text="Look values set by hand (colors.primary, fonts.heading...). Nothing learned replaces them."),
        ),
        migrations.RunPython(lock_hand_set_colours, migrations.RunPython.noop),
    ]
