# Website Contact Scraper — extract emails, phone numbers & social links from websites (Python)

Paste a list of websites and get **one clean row per website** with every contact detail the site publishes: emails, phone numbers, social media profiles, the contact page, whether there is a contact form, and the postal address. Built for lead lists, CRM enrichment and outreach.

- **Emails** — from the page text, `mailto:` links, structured data, Cloudflare-protected emails and common obfuscations like `name [at] company [dot] com`. Junk is removed (image file names, tracking addresses, `you@example.com` placeholders)
- **Best email first** — addresses on the company's own domain and general inboxes (`info@`, `contact@`, `hello@`, `sales@`) are ranked on top; the single best one is in `email`
- **Mail-server check** — tells you whether the email's domain can receive mail and who hosts it (Google Workspace, Microsoft 365, Zoho, Proofpoint…)
- **Phones** — from `tel:` links, structured data and visible text, normalised to digits with `+` country code when given
- **Social profiles** — LinkedIn, Facebook, Instagram, X (Twitter), YouTube, TikTok, GitHub, Pinterest, WhatsApp, Telegram; share buttons and tracking links are skipped
- **Contact page & form** — URL of the contact page and whether the site has a contact form
- **Company name & address** — from the site's structured data when present
- **Fast and cheap** — no browser, no proxies; thousands of websites per run
- **Pay only for websites with contacts** — sites with nothing found, dead domains and blocked sites cost nothing


## Run it

**Hosted (no setup)** — the same code runs as an Apify Actor: **[apify.com/fireflyai/website-contact-scraper](https://apify.com/fireflyai/website-contact-scraper)**. Paste websites, press Start, download JSON / CSV / Excel, or call it from code:

```bash
curl -X POST "https://api.apify.com/v2/acts/fireflyai~website-contact-scraper/run-sync-get-dataset-items?token=YOUR_APIFY_TOKEN" \
  -H "content-type: application/json" \
  -d '{"websites": ["stripe.com", "basecamp.com"]}'
```

**As a library** — `src/extract.py` is pure standard-library Python (regex based, no dependencies):

```python
import urllib.request
from src import extract as X

html = urllib.request.urlopen(urllib.request.Request("https://basecamp.com", headers={"User-Agent": "Mozilla/5.0"})).read().decode("utf-8", "replace")
print(X.rank_emails(X.emails_from(html), "basecamp.com"))
print(X.phones_from(html))
print(X.socials_from(html))
```

## What can you do with it?

- **Lead generation** — turn a list of company domains (from Google Maps, a directory, a spreadsheet, a trade-show list) into emails, phones and LinkedIn pages
- **CRM enrichment** — fill missing contact fields for accounts you already have
- **Agencies** — find local businesses with no contact form, no social profiles or a free-mail address: easy pitch
- **Link building & PR** — find the right inbox for hundreds of sites at once
- **AI agents** — a simple tool for "how do I contact the company behind this website?"

## Input

| Field | What it does |
|---|---|
| `websites` (required) | Websites or bare domains, one per line |
| `maxPagesPerSite` | Home page plus the most promising pages — contact, about, imprint, team (default 5) |
| `checkMailServer` | MX lookup for the best email's domain (default on) |
| `includeSitesWithoutContacts` | Also return rows for sites where nothing was found (default off) |
| `concurrency` | Websites worked on in parallel (default 10) |

```json
{
  "websites": ["buffer.com", "plausible.io", "https://www.hetzner.com"],
  "maxPagesPerSite": 5
}
```

## Output

One item per website:

```json
{
  "website": "https://buffer.com/",
  "domain": "buffer.com",
  "status": "ok",
  "finalUrl": "https://buffer.com/",
  "companyName": "Buffer",
  "title": "Buffer: Social media management for everyone",
  "description": "Use Buffer to manage your social media…",
  "email": "hello@buffer.com",
  "emails": ["hello@buffer.com", "legal@buffer.com", "privacy@buffer.com"],
  "phone": "+18007787879",
  "phones": ["+18007787879"],
  "address": null,
  "contactPage": "https://buffer.com/contact",
  "hasContactForm": false,
  "contactFormPage": null,
  "linkedin": "https://www.linkedin.com/company/bufferapp",
  "facebook": "https://www.facebook.com/bufferapp",
  "instagram": "https://www.instagram.com/buffer",
  "x": "https://x.com/buffer",
  "youtube": "https://www.youtube.com/@buffer",
  "tiktok": "https://www.tiktok.com/@buffer",
  "github": "https://github.com/bufferapp",
  "pinterest": null,
  "whatsapp": null,
  "telegram": null,
  "socialProfiles": ["https://www.linkedin.com/company/bufferapp", "…"],
  "emailSources": {"hello@buffer.com": "https://buffer.com/legal"},
  "emailDomainHasMx": true,
  "mailProvider": "Google Workspace",
  "pagesChecked": 5,
  "scrapedAt": "2026-12-20T18:20:00+00:00"
}
```

`emailSources` shows the page each email was found on. A run summary is saved under `SUMMARY` in the run's key-value store, and the list of websites with no contacts or that could not be reached (with the reason) under `NO_CONTACTS`.

## Notes and limits

- Websites that draw their whole content with JavaScript, or that block automated visitors (HTTP 403), may return nothing. They are listed in `NO_CONTACTS` with the reason.
- The mail-server check confirms the *domain* accepts mail; it does not verify that an individual mailbox exists.
- Phone numbers are returned as published. A number without a country code is not guessed.
- Only information that the website itself publishes is collected. Use it in line with the laws that apply to you (GDPR, CAN-SPAM and similar) — business contact data only, honour opt-outs.

## FAQ

**How many websites can I run at once?** Thousands. 1,000 websites take roughly 5 minutes with the default settings.

**Can I chain it after another Actor?** Yes — feed it the `website` column from a Google Maps scraper, a directory scraper or our [Startup Funding Leads (SEC Form D)](https://apify.com/fireflyai/startup-funding-leads-sec-form-d) Actor, via Apify integrations or the API.

**Why is a site missing from the results?** Nothing was found or the site could not be reached. Check `NO_CONTACTS`, or turn on `includeSitesWithoutContacts`.

**Something looks wrong?** Open an issue in this repository with the website.

## Related

- [ATS Jobs Scraper](https://github.com/chingfeng2021/greenhouse-lever-ashby-jobs-scraper) — Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Recruitee jobs in one schema
- [Bulk Domain Availability Checker](https://apify.com/fireflyai/bulk-domain-availability-checker)

## License

MIT
