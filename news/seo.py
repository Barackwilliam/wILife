"""
Domain rasmi ya wILife kwa SEO.

Canonical, JSON-LD, sitemap na robots.txt zote zinatumia SITE_URL
(https://www.wlife.online), hata ukurasa ukisomwa kupitia anwani ya Render
(*.onrender.com) au domain bila www — vinginevyo Google inaona nakala.
SITE_URL ikikosekana (development, tests), host ya ombi inatumika.
"""

from django.conf import settings


def site_root(request=None):
    base = (getattr(settings, "SITE_URL", "") or "").rstrip("/")
    if base:
        return base
    if request is not None:
        return request.build_absolute_uri("/").rstrip("/")
    return ""


def absolute(request, path):
    if not path or path.startswith(("http://", "https://")):
        return path
    return site_root(request) + path


class PrivatePagesNoIndexMiddleware:
    """
    Kila ukurasa usio wa tovuti ya habari (app ya maisha binafsi: /app/,
    /login/, /register/, /password-reset/, admin...) unapata
    `X-Robots-Tag: noindex, nofollow`. Kurasa hizo zinaunganishwa kutoka
    kwenye tovuti ya habari ("Ingia wILife"), kwa hiyo Google ingeziorodhesha.
    robots.txt haizizuii kwa makusudi: Google lazima iweze kusoma noindex.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        match = getattr(request, "resolver_match", None)
        if (match is not None and match.namespace != "news"
                and "X-Robots-Tag" not in response
                and response.get("Content-Type", "").startswith("text/html")):
            response["X-Robots-Tag"] = "noindex, nofollow"
        return response


class CanonicalHostRedirectMiddleware:
    """
    301 kutoka anwani nyingine yoyote (wilife-*.onrender.com, wlife.online bila
    www) kwenda host ya SITE_URL (https://www.wlife.online), njia na query
    zikibaki zile zile. Canonical peke yake ni "ombi" kwa Google; 301 ndiyo
    inaunganisha nguvu ya viungo vyote kwenye anwani moja.

    Haiguswi:
    - GET/HEAD pekee ndizo zinahamishwa: webhooks (Telegram, WhatsApp) na
      pinger ya agent zinatumia POST/anwani ya Render na lazima zifanye kazi.
    - /agent/ na /healthz/ (pinger na health check ya Render).
    - host zisizo na nukta (localhost, testserver) na 127.0.0.1: bridge ya
      WhatsApp ndani ya container inaita Django kupitia localhost.
    - CANONICAL_HOST_REDIRECT=false kwenye env huzima kabisa.
    """

    SKIP_PREFIXES = ("/agent/", "/healthz/")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        target = self._target(request)
        if target:
            from django.http import HttpResponsePermanentRedirect
            return HttpResponsePermanentRedirect(target)
        return self.get_response(request)

    def _target(self, request):
        if not getattr(settings, "CANONICAL_HOST_REDIRECT", True):
            return None
        if request.method not in ("GET", "HEAD"):
            return None
        if request.path.startswith(self.SKIP_PREFIXES):
            return None
        from urllib.parse import urlsplit
        site = urlsplit((getattr(settings, "SITE_URL", "") or "").strip())
        want = (site.hostname or "").lower()
        if not want or "." not in want or want.endswith(".onrender.com"):
            return None                       # usihamishe kwenda anwani ya Render
        host = request.get_host().split(":")[0].lower().rstrip(".")
        if host == want or "." not in host or host.replace(".", "").isdigit():
            return None
        scheme = site.scheme or "https"
        return f"{scheme}://{site.netloc}{request.get_full_path()}"
