from django.db import migrations


def rudi_gemini(apps, schema_editor):
    """Mmiliki ameomba Gemini itumike (16 Des 2026): chaguo la Groq linarudi Gemini 3.8 Flash.
    Groq inabaki kuwa akiba pale Gemini ikishindwa, na chaguo linaweza kubadilishwa tena
    kwenye ukurasa wa "Agiza habari"."""
    EditorSettings = apps.get_model("news", "EditorSettings")
    EditorSettings.objects.filter(ai_model__startswith="groq:").update(ai_model="gemini:gemini-3.8-flash")


class Migration(migrations.Migration):

    dependencies = [
        ("news", "0038_gemini_model_mpya"),
    ]

    operations = [
        migrations.RunPython(rudi_gemini, migrations.RunPython.noop),
    ]
