"""
Msaada wa jedwali kubwa kwenye Django admin (news na core).

- Kurasa za 50 badala ya 100, na bila COUNT ya pili ya jedwali zima
  (`show_full_result_count = False`): ukurasa unafunguka haraka hata rekodi zikiwa maelfu.
- `list_defer`: sehemu nzito (maandishi marefu, JSON) hazisomwi kwenye orodha; zinasomwa
  ukifungua rekodi moja tu. Hii inapunguza egress ya Supabase.
- Kutafuta kwa namba (ID) au kwa kubandika anwani ya ukurasa (https://.../habari/dunia/<slug>/).
"""

from urllib.parse import urlsplit

from django.contrib import admin
from django.utils.html import format_html


class LargeTableAdmin(admin.ModelAdmin):
    list_per_page = 50
    show_full_result_count = False
    list_defer = ()

    def _is_changelist(self, request):
        match = getattr(request, "resolver_match", None)
        return bool(match and (match.url_name or "").endswith("_changelist"))

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if self.list_defer and self._is_changelist(request):
            qs = qs.defer(*self.list_defer)
        return qs

    def get_search_results(self, request, queryset, search_term):
        term = (search_term or "").strip()
        # Anwani iliyobandikwa: tafuta kwa slug yake (sehemu ya mwisho ya njia)
        if "/" in term and any(f.name == "slug" for f in self.model._meta.fields):
            parts = [p for p in urlsplit(term).path.split("/") if p]
            if parts:
                return queryset.filter(slug=parts[-1]), False
        qs, dup = super().get_search_results(request, queryset, search_term)
        if term.isdigit() and len(term) < 10:
            qs = qs | queryset.filter(pk=int(term))
        return qs, dup


def badge(color, label):
    return format_html('<span style="color:#fff;background:{};padding:2px 9px;border-radius:9px;'
                       'font-size:11px;font-weight:700;white-space:nowrap">{}</span>', color, label)
