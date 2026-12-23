"""Pull contact details out of HTML. Pure functions, no network."""
from __future__ import annotations

import html
import json
import re
from urllib.parse import unquote, urljoin, urlparse

EMAIL = re.compile(r"(?<![A-Za-z0-9._%+\-/@])([A-Za-z0-9][A-Za-z0-9._%+\-]{0,63}@(?:[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24})(?![A-Za-z0-9\-])")
# "name [at] company [dot] com": find the cheap "[at]" marker first, then look around it (a single big
# pattern backtracks badly on long pages).
AT_MARK = re.compile(r"\[\s*at\s*\]|\(\s*at\s*\)|\{\s*at\s*\}", re.I)
OBF_LOCAL = re.compile(r"([A-Za-z0-9][A-Za-z0-9._%+\-]{0,63})\s*$")
OBF_DOMAIN = re.compile(r"\s*((?:[A-Za-z0-9\-]{1,63}\s*(?:\[\s*dot\s*\]|\(\s*dot\s*\)|\{\s*dot\s*\}|\.)\s*){1,4}[A-Za-z]{2,24})", re.I)
CFEMAIL = re.compile(r'data-cfemail="([0-9a-fA-F]+)"|/cdn-cgi/l/email-protection#([0-9a-fA-F]+)')
HREF = re.compile(r"""<a\b[^>]*?\bhref\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))[^>]*>(.*?)</a>""", re.I | re.S)
TAGS = re.compile(r"<[^>]+>")
SCRIPT = re.compile(r"<(script|style|noscript|svg)\b[^>]*>.*?</\1>", re.I | re.S)
JSONLD = re.compile(r"""<script[^>]+type\s*=\s*["']application/ld\+json["'][^>]*>(.*?)</script>""", re.I | re.S)
PHONE_TEXT = re.compile(r"(?<![\w.\-/])(\+\d{1,3}[\s.\-]?(?:\(?\d{1,5}\)?[\s.\-]?){2,5}\d{2,4}|\(\d{3}\)\s?\d{3}[\s.\-]\d{4}|\d{3}[.\-]\d{3}[.\-]\d{4})(?![\w\-])")

JUNK_TLD = {"png", "jpg", "jpeg", "gif", "webp", "svg", "css", "js", "ico", "woff", "woff2", "ttf", "mp4", "pdf", "avif", "map", "json"}
JUNK_DOMAIN = {"example.com", "example.org", "example.net", "domain.com", "email.com", "yourdomain.com", "mysite.com",
               "company.com", "website.com", "sentry.io", "wixpress.com", "sentry-next.wixpress.com", "sentry.wixpress.com",
               "test.com", "yoursite.com", "mail.com", "address.com", "godaddy.com", "schema.org", "w3.org", "placeholder.com",
               "site.com", "name.com", "acme.com", "acme.org", "mydomain.com", "yourcompany.com", "companyname.com", "your-domain.com", "youremail.com", "errors.edge.bluehost.com"}
JUNK_LOCAL = {"you", "your", "yourname", "name", "user", "username", "email", "youremail", "your-email", "your.email",
              "john.doe", "jane.doe", "johndoe", "firstname.lastname", "example", "test", "xxx", "u003e"}
ROLE = ("info", "contact", "hello", "sales", "support", "office", "enquiries", "inquiries", "admin", "team", "mail",
        "hi", "help", "service", "kontakt", "press", "marketing", "booking", "bookings", "careers", "jobs", "hr", "billing")
FREE_MAIL = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "icloud.com", "aol.com", "gmx.de", "gmx.net",
             "web.de", "proton.me", "protonmail.com", "live.com", "msn.com", "yandex.ru", "mail.ru", "qq.com", "163.com"}

SOCIAL = {
    "linkedin": re.compile(r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/(?:company|in|school|showcase)/[^\s\"'<>?#]+", re.I),
    "facebook": re.compile(r"https?://(?:www\.|m\.|[a-z]{2}-[a-z]{2}\.)?facebook\.com/(?!sharer|share\.php|tr\b|tr\?|plugins|dialog|login|policies|privacy|help|legal|v\d)[^\s\"'<>?#]+", re.I),
    "instagram": re.compile(r"https?://(?:www\.)?instagram\.com/(?!p/|reel/|explore/|accounts/)[A-Za-z0-9_.]+", re.I),
    "x": re.compile(r"https?://(?:www\.|mobile\.)?(?:twitter|x)\.com/(?!intent\b|share\b|home\b|search\b|hashtag\b|i/|privacy\b|tos\b)[A-Za-z0-9_]{1,15}(?![A-Za-z0-9_.])", re.I),
    "youtube": re.compile(r"https?://(?:www\.)?youtube\.com/(?:@[^\s\"'<>?#/]+|channel/[^\s\"'<>?#/]+|c/[^\s\"'<>?#/]+|user/[^\s\"'<>?#/]+)", re.I),
    "tiktok": re.compile(r"https?://(?:www\.)?tiktok\.com/@[A-Za-z0-9_.]+", re.I),
    "github": re.compile(r"https?://(?:www\.)?github\.com/(?!features|pricing|about|login|join|sponsors|topics|site|contact|security)[A-Za-z0-9\-]+(?![A-Za-z0-9\-.])", re.I),
    "pinterest": re.compile(r"https?://(?:[a-z]{2,3}\.)?pinterest\.[a-z.]{2,6}/(?!pin/)[A-Za-z0-9_]+", re.I),
    "whatsapp": re.compile(r"https?://(?:wa\.me/\d+|(?:api|web)\.whatsapp\.com/send\?phone=\d+)", re.I),
    "telegram": re.compile(r"https?://(?:t\.me|telegram\.me)/(?!share\b)[A-Za-z0-9_+]+", re.I),
}
SOCIAL_URL = re.compile(r"https?://(?:[\w\-]{1,20}\.)?(?:linkedin\.com|facebook\.com|instagram\.com|twitter\.com|x\.com|youtube\.com|"
                        r"tiktok\.com|github\.com|pinterest\.[a-z.]{2,6}|wa\.me|whatsapp\.com|t\.me|telegram\.me)/[^\s\"'<>]{1,200}", re.I)
PRIORITY = ("contact", "kontakt", "contacto", "contatti", "contato", "about", "impressum", "imprint", "legal", "team",
            "ueber-uns", "uber-uns", "about-us", "who-we-are", "company", "support", "people", "staff", "mentions-legales",
            "nous-contacter", "get-in-touch", "reach-us", "locations", "privacy")


def _cf_decode(hexs: str) -> str:
    try:
        b = bytes.fromhex(hexs)
        return "".join(chr(c ^ b[0]) for c in b[1:])
    except ValueError:
        return ""


def clean_email(e: str) -> str | None:
    e = unquote(e).strip().strip(".,;:'\"<>()[]").lower()
    if e.startswith("mailto:"):
        e = e[7:]
    e = e.split("?")[0]
    if e.count("@") != 1 or len(e) > 100:
        return None
    local, dom = e.split("@")
    if not local or dom in JUNK_DOMAIN or local in JUNK_LOCAL or dom.rsplit(".", 1)[-1] in JUNK_TLD:
        return None
    if re.fullmatch(r"[0-9a-f]{20,}", local) or re.search(r"\d+x\d*$", local) or ".." in e:
        return None
    if any(dom.endswith(s) for s in (".sentry.io", ".wixpress.com", ".ingest.sentry.io")):
        return None
    return e if EMAIL.fullmatch(e) else None


def emails_from(raw: str) -> list[str]:
    out: list[str] = []
    text = html.unescape(raw)
    for a, b in CFEMAIL.findall(text):
        out.append(_cf_decode(a or b))
    out += EMAIL.findall(unquote(text))
    visible = TAGS.sub(" ", SCRIPT.sub(" ", text))
    for m in AT_MARK.finditer(visible):
        lm = OBF_LOCAL.search(visible[max(0, m.start() - 70):m.start()])
        dm = OBF_DOMAIN.match(visible[m.end():m.end() + 120])
        if lm and dm:
            dom = re.sub(r"\s*(?:\[\s*dot\s*\]|\(\s*dot\s*\)|\{\s*dot\s*\})\s*", ".", dom_raw := dm.group(1), flags=re.I)
            out.append(lm.group(1) + "@" + re.sub(r"\s+", "", dom))
    res = []
    for e in out:
        c = clean_email(e)
        if c and c not in res:
            res.append(c)
    return res


def norm_phone(p: str) -> str | None:
    p = unquote(p).strip()
    plus = p.lstrip().startswith("+") or p.lstrip().startswith("00")
    digits = re.sub(r"\D", "", p)
    if p.lstrip().startswith("00"):
        digits = digits[2:]
    if not 7 <= len(digits) <= 15 or len(set(digits)) < 3:
        return None
    return ("+" if plus else "") + digits


def phones_from(raw: str) -> list[str]:
    out: list[str] = []
    for m in re.findall(r"""href\s*=\s*["']?(?:tel|callto):([^"'>\s]+)""", raw, re.I):
        n = norm_phone(m)
        if n and n not in out:
            out.append(n)
    visible = html.unescape(TAGS.sub(" ", SCRIPT.sub(" ", raw)))
    for m in PHONE_TEXT.findall(visible):
        n = norm_phone(m)
        if n and n not in out and not any(n.lstrip("+").endswith(o.lstrip("+")) or o.lstrip("+").endswith(n.lstrip("+")) for o in out):
            out.append(n)
    return out


def socials_from(raw: str) -> dict[str, list[str]]:
    text = html.unescape(raw).replace("\\/", "/")
    text = "\n".join(SOCIAL_URL.findall(text))  # only candidate links: much less text for the patterns below
    res: dict[str, list[str]] = {}
    for name, rx in SOCIAL.items():
        seen = []
        for u in rx.findall(text):
            u = u.rstrip("/.,);").replace("http://", "https://")
            if u.lower() not in [s.lower() for s in seen]:
                seen.append(u)
        if seen:
            res[name] = seen[:5]
    return res


def _walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)


def jsonld_from(raw: str) -> dict:
    info: dict = {}
    for block in JSONLD.findall(raw):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        for o in _walk(data):
            t = o.get("@type")
            ts = t if isinstance(t, list) else [t]
            if o.get("address") and "address" not in info:
                a = o["address"]
                if isinstance(a, list) and a:
                    a = a[0]
                if isinstance(a, dict):
                    parts = [a.get(k) for k in ("streetAddress", "postalCode", "addressLocality", "addressRegion", "addressCountry")]
                    parts = [(p.get("name") if isinstance(p, dict) else p) for p in parts]
                    s = ", ".join(str(p).strip() for p in parts if p)
                    if s:
                        info["address"] = s
                elif isinstance(a, str) and a.strip():
                    info["address"] = a.strip()
            if any(x in ("Organization", "LocalBusiness", "Corporation", "Store", "Restaurant", "ProfessionalService",
                         "MedicalBusiness", "NGO", "EducationalOrganization") for x in ts if x):
                if o.get("name") and "name" not in info and isinstance(o["name"], str):
                    info["name"] = o["name"].strip()
            for k, dst in (("telephone", "phones"), ("email", "emails")):
                v = o.get(k)
                for x in (v if isinstance(v, list) else [v]):
                    if isinstance(x, str) and x.strip():
                        info.setdefault(dst, []).append(x.strip())
    return info


def meta(raw: str) -> tuple[str | None, str | None]:
    t = re.search(r"<title[^>]*>(.*?)</title>", raw, re.I | re.S)
    d = re.search(r"""<meta[^>]+(?:name|property)\s*=\s*["'](?:description|og:description)["'][^>]*content\s*=\s*["']([^"']*)["']""", raw, re.I) \
        or re.search(r"""<meta[^>]+content\s*=\s*["']([^"']*)["'][^>]*(?:name|property)\s*=\s*["'](?:description|og:description)["']""", raw, re.I)
    clean = lambda s: re.sub(r"\s+", " ", html.unescape(s)).strip()[:300] or None  # noqa: E731
    return (clean(t.group(1)) if t else None, clean(d.group(1)) if d else None)


def has_form(raw: str) -> bool:
    low = raw.lower()
    if "<form" not in low:
        return any(k in low for k in ("hsforms", "hbspt.forms", "typeform.com/to", "jotform.com", "formspree.io", "calendly.com/"))
    for f in re.findall(r"<form\b.*?</form>", raw, re.I | re.S):
        if re.search(r"<textarea\b", f, re.I) or (re.search(r"""type\s*=\s*["']?email""", f, re.I) and re.search(r"message|comment|enquiry|inquiry|nachricht", f, re.I)):
            return True
    return bool(re.search(r"hsforms|hbspt\.forms|typeform\.com/to|jotform\.com|wpcf7|gform_wrapper|formspree\.io|calendly\.com/", raw, re.I))


def links_from(raw: str, base: str) -> list[tuple[int, str]]:
    """Internal links worth visiting, best first."""
    host = urlparse(base).netloc.lower().removeprefix("www.")
    scored: dict[str, int] = {}
    for m in HREF.finditer(raw):
        href = html.unescape(m.group(1) or m.group(2) or m.group(3) or "").strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:", "callto:")):
            continue
        u = urljoin(base, href).split("#")[0]
        p = urlparse(u)
        if p.scheme not in ("http", "https") or p.netloc.lower().removeprefix("www.") != host:
            continue
        if re.search(r"\.(pdf|jpe?g|png|gif|zip|mp4|docx?|xlsx?|webp|svg|css|js|xml|ics)$", p.path, re.I):
            continue
        hay = (p.path + " " + TAGS.sub(" ", m.group(4) or "")).lower()
        score = 0
        for i, kw in enumerate(PRIORITY):
            if kw in hay:
                score = max(score, 100 - i)
        if score and p.path.count("/") > 3:
            score -= 30
        if score > 0 and (u not in scored or scored[u] < score):
            scored[u] = score
    return sorted(((s, u) for u, s in scored.items()), key=lambda x: (-x[0], len(x[1])))


def rank_emails(emails: list[str], site_host: str) -> list[str]:
    site = site_host.lower().removeprefix("www.")
    base = ".".join(site.split(".")[-2:])

    def key(e: str):
        local, dom = e.split("@")
        own = 0 if (dom == site or dom.endswith("." + base) or dom == base) else (1 if dom in FREE_MAIL else 2)
        role = next((i for i, r in enumerate(ROLE) if local == r or local.startswith(r)), 50)
        return (own, role, len(e))
    return sorted(emails, key=key)
