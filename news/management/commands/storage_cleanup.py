"""
Safisha bucket ya picha (Supabase Storage) ili ishuke chini ya kiwango cha free plan.

    python manage.py storage_cleanup                      # dry-run: inaonyesha tu, haifuti kitu
    python manage.py storage_cleanup --delete             # futa files ambazo hakuna habari inayozitumia
    python manage.py storage_cleanup --shrink-originals   # dry-run: picha asili ngapi zinaweza kupunguzwa
    python manage.py storage_cleanup --shrink-originals --delete   # punguza picha asili nzito (JPEG, max 2400px)

"Yatima" ni file lililo chini ya --prefix (default habari/) ambalo halitajwi na uga wowote wa picha wa
Article, wala halionekani kama URL ndani ya maandishi yoyote (body ya habari, URL ya HeroPhoto n.k.).
Files mapya kuliko --min-age-hours hayaguswi, ili picha inayopakiwa sasa hivi isifutwe kabla ya kuhifadhiwa.
"""

import io
import re
from datetime import timedelta

from django.apps import apps
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError
from django.db import models
from django.utils import timezone

FILE_FIELDS = ("cover_image", "cover_art", "cover_original", "cover_hd")
PUBLIC_MARK = "/storage/v1/object/public/"
_URL_KEY = re.compile(r"/storage/v1/object/public/[^/\s\"'<>)]+/([^\s\"'<>)?#]+)")


def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def keys_in_text(text):
    """Funguo za bucket zinazotajwa kama URL za umma ndani ya maandishi."""
    return set(_URL_KEY.findall(text or ""))


def find_orphans(objects, referenced, now, min_age, prefix):
    """
    objects: [(key, size, last_modified)]. Inarudisha [(key, size)] ya files za kufuta:
    chini ya prefix, hazitumiki, na ni za zamani kuliko min_age.
    """
    cutoff = now - min_age
    return [(k, s) for k, s, m in objects
            if k.startswith(prefix) and k not in referenced and m <= cutoff]


def referenced_keys():
    """Kila file ambalo database inalitaja: uga wa picha wa Article + URL ndani ya maandishi."""
    from news.models import Article

    keys = set()
    for row in Article.objects.values_list(*FILE_FIELDS):
        keys.update(name for name in row if name)
    # URL za bucket ndani ya maandishi (body, HeroPhoto.image, nembo n.k.) — database inachuja, si Python.
    for model in apps.get_models():
        text_fields = [f.name for f in model._meta.get_fields()
                       if isinstance(f, (models.CharField, models.TextField)) and not f.choices]
        for name in text_fields:
            for value in model._default_manager.filter(**{f"{name}__contains": PUBLIC_MARK}).values_list(name, flat=True):
                keys |= keys_in_text(value)
    return keys


def list_bucket():
    bucket = default_storage.bucket
    location = (getattr(default_storage, "location", "") or "").strip("/")
    strip = f"{location}/" if location else ""
    for obj in bucket.objects.filter(Prefix=strip):
        yield obj.key[len(strip):], obj.size, obj.last_modified


def delete_keys(keys):
    bucket = default_storage.bucket
    location = (getattr(default_storage, "location", "") or "").strip("/")
    full = [f"{location}/{k}" if location else k for k in keys]
    done = 0
    for i in range(0, len(full), 500):
        chunk = full[i:i + 500]
        try:
            bucket.delete_objects(Delete={"Objects": [{"Key": k} for k in chunk], "Quiet": True})
        except Exception:
            for k in chunk:                      # kama DeleteObjects haikubaliki, moja moja
                bucket.Object(k).delete()
        done += len(chunk)
    return done


def shrink_original(data, max_width):
    """Picha asili kama JPEG nyepesi (upana <= max_width). None kama haipunguzi kwa angalau 20%."""
    from news import photos

    img = photos._open(data)
    if img.width > max_width:
        img = photos._resize(img, max_width)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85, optimize=True, progressive=True)
    out = buf.getvalue()
    return out if len(out) < len(data) * 0.8 else None


class Command(BaseCommand):
    help = "Find (and with --delete remove) unused files in the media bucket; optionally shrink heavy originals."

    def add_arguments(self, parser):
        parser.add_argument("--delete", action="store_true", help="Kweli futa/punguza (bila hii ni dry-run)")
        parser.add_argument("--prefix", default="habari/", help="Folda ya kusafisha (default habari/)")
        parser.add_argument("--min-age-hours", type=int, default=24, help="Usiguse files mapya kuliko hivi")
        parser.add_argument("--shrink-originals", action="store_true",
                            help="Punguza picha asili (cover_original) nzito kuwa JPEG")
        parser.add_argument("--max-original-kb", type=int, default=700,
                            help="Picha asili kubwa kuliko hii ndizo zinapunguzwa")

    def handle(self, *args, **opt):
        if not getattr(settings, "USE_SUPABASE_STORAGE", False):
            raise CommandError("Storage bucket haijawekwa (SUPABASE_S3_* env vars).")
        dry = not opt["delete"]
        prefix = opt["prefix"]

        objects = list(list_bucket())
        total = sum(s for _, s, _ in objects)
        self.stdout.write(f"Bucket: files {len(objects)}, jumla {human(total)}")
        by_top = {}
        for k, s, _ in objects:
            top = k.split("/", 1)[0] + "/" if "/" in k else k
            n, size = by_top.get(top, (0, 0))
            by_top[top] = (n + 1, size + s)
        for top, (n, size) in sorted(by_top.items(), key=lambda x: -x[1][1]):
            self.stdout.write(f"  {top:<20} {n:>6} files  {human(size):>10}")

        referenced = referenced_keys()
        orphans = find_orphans(objects, referenced, timezone.now(),
                               timedelta(hours=opt["min_age_hours"]), prefix)
        orphan_size = sum(s for _, s in orphans)
        self.stdout.write(f"\nYatima chini ya {prefix}: {len(orphans)} files, {human(orphan_size)}")
        for k, s in sorted(orphans, key=lambda x: -x[1])[:10]:
            self.stdout.write(f"  {human(s):>10}  {k}")

        if orphans and not dry:
            n = delete_keys([k for k, _ in orphans])
            self.stdout.write(self.style.SUCCESS(f"Imefuta files {n} ({human(orphan_size)})."))

        saved = 0
        if opt["shrink_originals"]:
            saved = self._shrink(objects, opt["max_original_kb"] * 1024, dry)

        after = total - orphan_size - saved
        self.stdout.write(f"\nBaada ya kusafisha bucket {'ingebaki' if dry else 'imebaki'} na takriban {human(after)}.")
        if dry:
            self.stdout.write(self.style.WARNING("Dry-run: hakuna kilichofutwa. Ongeza --delete kufuta kweli."))

    def _shrink(self, objects, limit, dry):
        from news import photos
        from news.models import Article

        sizes = {k: s for k, s, _ in objects}
        heavy = [a for a in Article.objects.exclude(cover_original="").only("pk", "slug", "cover_original")
                 if sizes.get(a.cover_original.name, 0) > limit]
        self.stdout.write(f"\nPicha asili nzito (> {human(limit)}): {len(heavy)}, "
                          f"{human(sum(sizes[a.cover_original.name] for a in heavy))}")
        if dry:
            return 0
        saved = 0
        for a in heavy:
            old = a.cover_original.name
            try:
                with default_storage.open(old, "rb") as f:
                    data = f.read()
                small = shrink_original(data, photos.HD_W)
            except Exception as exc:                 # picha iliyoharibika — iache
                self.stdout.write(f"  ruka {old}: {exc}")
                continue
            if small is None:
                continue
            stem = old.rsplit("/", 1)[-1].rsplit(".", 1)[0]
            a.cover_original.save(f"{stem}.jpg", ContentFile(small), save=False)
            Article.objects.filter(pk=a.pk).update(cover_original=a.cover_original.name)
            default_storage.delete(old)             # baada ya database kuelekeza file jipya
            saved += len(data) - len(small)
        self.stdout.write(self.style.SUCCESS(f"Picha asili zimepunguzwa: {human(saved)} zimeokolewa."))
        return saved
