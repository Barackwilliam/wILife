import io
from datetime import datetime, timedelta, timezone as dt_tz
from types import SimpleNamespace
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from PIL import Image

from news.management.commands import storage_cleanup as sc
from news.models import Article, HeroPhoto

NOW = datetime(2026, 12, 8, tzinfo=dt_tz.utc)
OLD = NOW - timedelta(days=3)
URL = "https://abc.supabase.co/storage/v1/object/public/wilife-media/"


def jpeg(w, h, quality=100):
    buf = io.BytesIO()
    Image.effect_noise((w, h), 80).convert("RGB").save(buf, "JPEG", quality=quality)
    return buf.getvalue()


class PureTests(SimpleTestCase):
    def test_keys_in_text(self):
        text = f'<img src="{URL}habari/2026/10/a.webp"> na ({URL}habari/x.png?v=1) {URL}'
        self.assertEqual(sc.keys_in_text(text), {"habari/2026/10/a.webp", "habari/x.png"})
        self.assertEqual(sc.keys_in_text(None), set())

    def test_find_orphans_skips_used_new_and_other_prefixes(self):
        objects = [
            ("habari/used.webp", 10, OLD),
            ("habari/old.png", 20, OLD),
            ("habari/fresh.png", 30, NOW - timedelta(hours=1)),
            ("other/old.png", 40, OLD),
        ]
        got = sc.find_orphans(objects, {"habari/used.webp"}, NOW, timedelta(hours=24), "habari/")
        self.assertEqual(got, [("habari/old.png", 20)])

    def test_shrink_original(self):
        big = jpeg(3000, 1500)
        small = sc.shrink_original(big, 2400)
        self.assertIsNotNone(small)
        self.assertEqual(Image.open(io.BytesIO(small)).width, 2400)
        # Tayari ni nyepesi — haipunguzwi
        self.assertIsNone(sc.shrink_original(jpeg(300, 200, quality=40), 2400))


class FakeObj(SimpleNamespace):
    pass


@override_settings(USE_SUPABASE_STORAGE=True)
class CommandTests(TestCase):
    def setUp(self):
        a = Article.objects.create(title="A", slug="a", category="dunia")
        Article.objects.filter(pk=a.pk).update(cover_art="habari/a.webp", cover_image="habari/a-og.jpg")
        HeroPhoto.objects.create(image=f"{URL}habari/hero.jpg", credit="wILife")
        objs = [FakeObj(key=k, size=s, last_modified=OLD) for k, s in [
            ("habari/a.webp", 100), ("habari/a-og.jpg", 100), ("habari/hero.jpg", 100),
            ("habari/zamani.png", 5000),
        ]]
        self.bucket = mock.MagicMock()
        self.bucket.objects.filter.return_value = objs
        self.storage = mock.patch.object(sc, "default_storage", SimpleNamespace(bucket=self.bucket, location=""))
        self.storage.start()
        self.addCleanup(self.storage.stop)

    def test_dry_run_deletes_nothing(self):
        out = io.StringIO()
        call_command("storage_cleanup", stdout=out)
        self.assertIn("Yatima chini ya habari/: 1 files", out.getvalue())
        self.assertIn("habari/zamani.png", out.getvalue())
        self.bucket.delete_objects.assert_not_called()

    def test_delete_removes_only_orphans(self):
        call_command("storage_cleanup", "--delete", stdout=io.StringIO())
        self.bucket.delete_objects.assert_called_once_with(
            Delete={"Objects": [{"Key": "habari/zamani.png"}], "Quiet": True})


LOCMEM = {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}


@override_settings(USE_SUPABASE_STORAGE=False, MEDIA_FILES_OFFLINE=True,
                   CACHES={"default": {**LOCMEM, "LOCATION": "d"}, "covers": {**LOCMEM, "LOCATION": "c"}},
                   STORAGES={"default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
                             "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class BucketOffTests(TestCase):
    """MEDIA_FILES_OFFLINE (Supabase imefungwa): picha zote zinatoka Django, hakuna ombi linalofika bucket."""

    def setUp(self):
        from django.utils import timezone
        self.a = Article.objects.create(title="Picha bila bucket", slug="picha", category="tanzania",
                                        excerpt="x", body="y", status="published", published_at=timezone.now())
        Article.objects.filter(pk=self.a.pk).update(
            cover_art="habari/2026/11/picha.webp", cover_image="habari/2026/11/picha-og.jpg",
            cover_hd="habari/2026/11/picha-hd.webp", photo_hd_width=2400)
        self.a.refresh_from_db()

    def test_urls_point_to_django_not_bucket(self):
        self.assertTrue(self.a.art_url.startswith(f"/habari/picha/{self.a.pk}-sanaa.webp?v="))
        self.assertTrue(self.a.og_url.startswith(f"/habari/picha/{self.a.pk}.png?v="))
        self.assertEqual(self.a.srcset, "")
        page = self.client.get(self.a.get_absolute_url()).content.decode()
        self.assertNotIn("habari/2026/11/picha", page)

    def test_images_are_drawn_once_then_cached(self):
        real = Article.make_cover
        with mock.patch.object(Article, "make_cover", autospec=True, side_effect=real) as made:
            r = self.client.get(self.a.art_url)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r["Content-Type"], "image/webp")
            self.assertIn("immutable", r["Cache-Control"])
            self.client.get(self.a.art_url)
            self.assertEqual(made.call_count, 1)
            og = self.client.get(self.a.og_url)
            self.assertEqual(og["Content-Type"], "image/png")
            self.assertTrue(og.content.startswith(b"\x89PNG"))

    def test_database_copy_is_used_before_drawing(self):
        Article.objects.filter(pk=self.a.pk).update(cover_png=b"\x89PNG db")
        with mock.patch.object(Article, "make_cover") as made:
            r = self.client.get(self.a.og_url)
        self.assertEqual(r.content, b"\x89PNG db")
        made.assert_not_called()

    def test_match_cover_failure_falls_back_to_plain_art(self):
        real = Article.make_cover

        def flaky(self, use_match=True):
            if use_match:
                raise RuntimeError("nembo hazipatikani")
            return real(self, use_match=False)

        with mock.patch.object(Article, "make_cover", autospec=True, side_effect=flaky):
            r = self.client.get(self.a.art_url)
        self.assertEqual(r.status_code, 200)

    def test_drafts_stay_hidden(self):
        Article.objects.filter(pk=self.a.pk).update(status="draft")
        self.assertEqual(self.client.get(self.a.art_url).status_code, 404)

    def test_files_used_again_when_back_online(self):
        self.assertFalse(Article._file_ok(self.a.cover_art))
        with self.settings(MEDIA_FILES_OFFLINE=False):
            self.assertTrue(Article._file_ok(self.a.cover_art))
            self.assertIn("2400w", self.a.srcset)
