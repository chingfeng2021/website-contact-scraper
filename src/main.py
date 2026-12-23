from __future__ import annotations

import asyncio
import ipaddress
import socket
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx
from apify import Actor

from . import extract as X

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
HEADERS = {"User-Agent": UA, "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8", "Accept-Language": "en-US,en;q=0.8"}
MAX_BYTES = 1_500_000
GUESS = ("/contact", "/contact-us", "/about", "/impressum")


def norm_site(s: str) -> str | None:
    s = s.strip()
    if not s:
        return None
    if "@" in s and "/" not in s:
        s = s.split("@")[-1]
    if not s.lower().startswith(("http://", "https://")):
        s = "https://" + s
    p = urlparse(s)
    if not p.netloc or "." not in p.netloc:
        return None
    return f"{p.scheme.lower()}://{p.netloc.lower()}{p.path or '/'}"


async def is_public(host: str) -> bool:
    """Refuse private / loopback / link-local targets."""
    host = host.split(":")[0]
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        return True  # let the fetch report the DNS failure
    for i in infos:
        ip = ipaddress.ip_address(i[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            return False
    return True


async def fetch(client: httpx.AsyncClient, url: str) -> tuple[str | None, str, str | None]:
    """-> (html, final_url, error)"""
    try:
        async with client.stream("GET", url) as r:
            if r.status_code >= 400:
                return None, str(r.url), f"HTTP {r.status_code}"
            ctype = r.headers.get("content-type", "")
            if ctype and not any(t in ctype for t in ("html", "text/plain", "xml")):
                return None, str(r.url), "not HTML"
            buf = b""
            async for chunk in r.aiter_bytes():
                buf += chunk
                if len(buf) > MAX_BYTES:
                    break
            enc = r.encoding or "utf-8"
            try:
                return buf.decode(enc, "replace"), str(r.url), None
            except LookupError:
                return buf.decode("utf-8", "replace"), str(r.url), None
    except httpx.TimeoutException:
        return None, url, "timeout"
    except httpx.ConnectError as e:
        msg = str(e).lower()
        return None, url, "domain not found" if ("name or service" in msg or "nodename" in msg or "resolve" in msg or "no address" in msg) else "connection failed"
    except (httpx.HTTPError, ValueError) as e:
        return None, url, type(e).__name__


async def mx_lookup(client: httpx.AsyncClient, domain: str, cache: dict) -> dict:
    if domain in cache:
        return cache[domain]
    res = {"hasMx": None, "mailProvider": None}
    try:
        d = None
        for url in ("https://cloudflare-dns.com/dns-query", "https://dns.google/resolve"):
            try:
                r = await client.get(url, params={"name": domain, "type": "MX"},
                                     headers={"Accept": "application/dns-json"}, timeout=10)
                d = r.json()
                break
            except Exception:
                continue
        if d is None:
            raise LookupError(domain)
        hosts = [a["data"].split()[-1].rstrip(".").lower() for a in d.get("Answer") or [] if a.get("type") == 15]
        hosts = [h for h in hosts if h]
        res["hasMx"] = bool(hosts) if d.get("Status") in (0, 3) else None
        j = " ".join(hosts)
        for needle, name in (("google", "Google Workspace"), ("outlook.com", "Microsoft 365"), ("zoho", "Zoho"),
                             ("protonmail", "Proton"), ("mimecast", "Mimecast"), ("pphosted", "Proofpoint"),
                             ("secureserver", "GoDaddy"), ("mailgun", "Mailgun"), ("yandex", "Yandex"),
                             ("ovh", "OVH"), ("ionos", "IONOS"), ("kundenserver", "IONOS"), ("icloud", "iCloud"),
                             ("fastmail", "Fastmail"), ("messagingengine", "Fastmail"), ("amazonaws", "Amazon SES")):
            if needle in j:
                res["mailProvider"] = name
                break
    except Exception:
        pass
    cache[domain] = res
    return res


async def scrape_site(client: httpx.AsyncClient, site: str, max_pages: int, mx_cache: dict, check_mx: bool) -> dict:
    host = urlparse(site).netloc
    row: dict = {"website": site, "domain": host.removeprefix("www."), "status": "ok"}
    if not await is_public(host):
        row["status"] = "skipped: not a public address"
        return row
    page, final, err = await fetch(client, site)
    if page is None and site.startswith("https://") and err not in ("domain not found",):
        page, final, err2 = await fetch(client, "http://" + site[8:])
        err = err if page is None else None
    if page is None:
        row["status"] = f"failed: {err}"
        return row
    if not await is_public(urlparse(final).netloc):
        row["status"] = "skipped: not a public address"
        return row

    emails: dict[str, str] = {}
    phones: dict[str, str] = {}
    socials: dict[str, list[str]] = {}
    info: dict = {}
    contact_page, form_page = None, None
    pages_done: list[str] = []

    def absorb(raw: str, url: str) -> None:
        nonlocal contact_page, form_page
        pages_done.append(url)
        for e in X.emails_from(raw):
            emails.setdefault(e, url)
        ld = X.jsonld_from(raw)
        for e in ld.get("emails", []):
            c = X.clean_email(e)
            if c:
                emails.setdefault(c, url)
        for p in ld.get("phones", []):
            n = X.norm_phone(p)
            if n:
                phones.setdefault(n, url)
        for p in X.phones_from(raw):
            if not any(p.lstrip("+").endswith(o.lstrip("+")) or o.lstrip("+").endswith(p.lstrip("+")) for o in phones):
                phones.setdefault(p, url)
        for k, v in X.socials_from(raw).items():
            cur = socials.setdefault(k, [])
            for u in v:
                if u.lower() not in [c.lower() for c in cur]:
                    cur.append(u)
        for k in ("name", "address"):
            if ld.get(k) and k not in info:
                info[k] = ld[k]
        if form_page is None and X.has_form(raw):
            form_page = url

    absorb(page, final)
    title, desc = X.meta(page)
    links = X.links_from(page, final)
    for s, u in links:
        if s >= 96:  # contact-ish
            contact_page = u
            break
    todo = [u for _, u in links if u.rstrip("/") != final.rstrip("/")][: max(0, max_pages - 1)]
    if not todo and max_pages > 1:
        root = f"{urlparse(final).scheme}://{urlparse(final).netloc}"
        todo = [root + g for g in GUESS][: max_pages - 1]
    if todo:
        results = await asyncio.gather(*(fetch(client, u) for u in todo))
        for (raw, furl, _e), u in zip(results, todo):
            if raw is not None and urlparse(furl).netloc.removeprefix("www.") == urlparse(final).netloc.removeprefix("www."):
                absorb(raw, furl)
                if contact_page is None and any(k in u.lower() for k in ("contact", "kontakt")):
                    contact_page = furl

    ranked = X.rank_emails(list(emails), urlparse(final).netloc)[:20]
    row.update({
        "finalUrl": final,
        "companyName": info.get("name"),
        "title": title,
        "description": desc,
        "email": ranked[0] if ranked else None,
        "emails": ranked,
        "phone": next(iter(phones), None),
        "phones": list(phones)[:10],
        "address": info.get("address"),
        "contactPage": contact_page,
        "hasContactForm": form_page is not None,
        "contactFormPage": form_page,
    })
    for k in X.SOCIAL:
        row[k] = (socials.get(k) or [None])[0]
    row["socialProfiles"] = [u for v in socials.values() for u in v[:3]]
    row["emailSources"] = {e: emails[e] for e in ranked}
    if check_mx and ranked:
        mx = await mx_lookup(client, ranked[0].split("@")[1], mx_cache)
        row["emailDomainHasMx"], row["mailProvider"] = mx["hasMx"], mx["mailProvider"]
    else:
        row["emailDomainHasMx"], row["mailProvider"] = None, None
    row["pagesChecked"] = len(pages_done)
    return row


def has_contacts(row: dict) -> bool:
    return bool(row.get("emails") or row.get("phones") or row.get("socialProfiles"))


async def main() -> None:
    async with Actor:
        inp = await Actor.get_input() or {}
        raw_sites = [s for s in (inp.get("websites") or []) if isinstance(s, str)]
        sites, seen = [], set()
        for s in raw_sites:
            n = norm_site(s)
            if n and n not in seen:
                seen.add(n)
                sites.append(n)
        if not sites:
            await Actor.fail(status_message="Input 'websites' is empty. Add at least one website or domain.")
            return
        max_pages = min(15, max(1, int(inp.get("maxPagesPerSite") or 5)))
        include_empty = bool(inp.get("includeSitesWithoutContacts"))
        check_mx = inp.get("checkMailServer", True)
        conc = min(30, max(1, int(inp.get("concurrency") or 10)))

        scraped_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        sem = asyncio.Semaphore(conc)
        mx_cache: dict = {}
        stats = {"websites": len(sites), "withContacts": 0, "withEmail": 0, "withoutContacts": 0, "failed": 0}
        empty: list[dict] = []
        limits = httpx.Limits(max_connections=conc * 4, max_keepalive_connections=conc)

        async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=10), headers=HEADERS, follow_redirects=True,
                                     max_redirects=6, limits=limits, verify=False) as client:
            async def one(site: str) -> None:
                async with sem:
                    try:
                        row = await asyncio.wait_for(scrape_site(client, site, max_pages, mx_cache, check_mx), timeout=90)
                    except asyncio.TimeoutError:
                        row = {"website": site, "domain": urlparse(site).netloc.removeprefix("www."), "status": "failed: timeout"}
                    except Exception as e:  # one bad site must not kill the run
                        row = {"website": site, "domain": urlparse(site).netloc.removeprefix("www."),
                               "status": f"failed: {type(e).__name__}"}
                row["scrapedAt"] = scraped_at
                if has_contacts(row):
                    stats["withContacts"] += 1
                    stats["withEmail"] += bool(row.get("emails"))
                    await Actor.push_data(row)
                else:
                    stats["failed" if row["status"] != "ok" else "withoutContacts"] += 1
                    empty.append({"website": row["website"], "status": row["status"] if row["status"] != "ok" else "no contacts found"})
                    if include_empty:
                        await Actor.push_data(row)
                    Actor.log.info(f"{site}: {empty[-1]['status']}")

            await asyncio.gather(*(one(s) for s in sites))

        await Actor.set_value("SUMMARY", stats)
        await Actor.set_value("NO_CONTACTS", empty)
        msg = (f"{stats['withContacts']}/{len(sites)} websites with contacts ({stats['withEmail']} with email); "
               f"{stats['withoutContacts']} without, {stats['failed']} unreachable")
        await Actor.set_status_message(msg)
        Actor.log.info(msg)
