"""
Futa nakala za picha za mfumo zilizokaa kwenye database (cover_png / cover_thumb).

Bila bucket, news.views.cover inazichora picha hizi inapoombwa na kuziweka kwenye cache ya diski, kwa hiyo
nakala za database hazihitajiki tena na zilikuwa zinajaza Supabase. UPDATE moja tu — hakuna picha inayosomwa.
Picha zilizopakiwa na mhariri (cover_original / cover_art) haziguswi.
"""

from django.db import migrations
from django.db.models import Q


def drop(apps, schema_editor):
    Article = apps.get_model("news", "Article")
    Article.objects.filter(Q(cover_png__isnull=False) | Q(cover_thumb__isnull=False)).update(
        cover_png=None, cover_thumb=None)


class Migration(migrations.Migration):

    dependencies = [
        ("news", "0036_article_light_base_manager"),
    ]

    operations = [
        migrations.RunPython(drop, migrations.RunPython.noop),
    ]
