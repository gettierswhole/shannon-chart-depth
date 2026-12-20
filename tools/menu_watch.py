# Weekly watch of the venues' own websites for menus (owner's decision, 20 Dec 2026: "Do 1 and 3").
# Usage: menu_watch.py <repo root>
#
# Reads food-<stretch>.json (the public venue cards). For every venue whose card links to its own site
# (not Facebook, Instagram, Google or a booking/ordering platform), it:
#   1. fetches each menu link already on the card and keeps a fingerprint (sha256 of the PDF bytes, or of
#      the page's visible text), the server's Last-Modified, any date inside a PDF, and a date in the address;
#   2. fetches the site's home page and any menu-like page it links to, and lists menu-like links
#      (PDFs, or pages whose address or link text says menu, food, lunch, dinner, ...) not yet on the card.
# It writes archive/menuwatch/state.json (kept between runs) and archive/menuwatch/report.json (this run).
# It changes no venue card: a Claude task reads the report, looks at each find, and queues card changes.
#
# Manners: obeys robots.txt, one request at a time with 3 s between requests to the same host, 20 s timeout,
# at most 12 requests per venue, and says who it is in the User-Agent.
import json, os, re, sys, time, hashlib, datetime, urllib.request, urllib.robotparser, urllib.error
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse, urldefrag

UA = "ShannonChartDepth-menuwatch/1.0 (+https://leehughes.ie)"
OFFSITE = ("facebook.com", "instagram.com", "google.", "goo.gl", "just-eat", "deliveroo", "ubereats", "tripadvisor",
           "dishcult", "opentable", "resdiary", "bookatable", "sevenrooms", "vuyo", "flipdish", "foodinn", "buyfood",
           "everdish", "wanderlog", "ireland-guide", "visitwestmeath", "discoverireland", "fernhill.ie", "thelandmarkhotel.com/christmas", "youtube", "tiktok", "twitter", "x.com", "linkedin", "wa.me")
MENU_WORD = re.compile(r"menu|food|lunch|dinner|breakfast|brunch|carvery|takeaway|take-away|eat|dining|kitchen|"
                       r"sunday|evening|a-la-carte|carte|specials|bar-food|barfood|order", re.I)
SKIP_WORD = re.compile(r"privacy|cookie|terms|gift|voucher|career|job|wedding|room|spa|accommodation|login|cart|"
                       r"account|wp-json|feed|xmlrpc|mailto:|tel:|javascript:", re.I)
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
STRETCHES = ("derg", "mid", "ree", "key")
last_hit, robots = {}, {}


def offsite(u):
    h = urlparse(u).netloc.lower()
    return any(x in h for x in OFFSITE)


def allowed(u):
    p = urlparse(u); root = f"{p.scheme}://{p.netloc}"
    if root not in robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            req = urllib.request.Request(root + "/robots.txt", headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=15) as r:
                rp.parse(r.read(200000).decode("utf-8", "replace").splitlines())
        except Exception:
            rp.parse([])  # no robots.txt read: allowed
        robots[root] = rp
    return robots[root].can_fetch(UA, u)


def fetch(u):
    host = urlparse(u).netloc
    wait = 3 - (time.time() - last_hit.get(host, 0))
    if wait > 0: time.sleep(wait)
    last_hit[host] = time.time()
    if not allowed(u): return {"status": "robots"}
    req = urllib.request.Request(u, headers={"User-Agent": UA, "Accept": "text/html,application/pdf,*/*"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            body = r.read(15_000_000)
            return {"status": r.status, "final": r.geturl(), "type": (r.headers.get("Content-Type") or "").split(";")[0].strip().lower(),
                    "lastmod": r.headers.get("Last-Modified"), "body": body}
    except urllib.error.HTTPError as e:
        return {"status": e.code}
    except Exception as e:
        return {"status": "error", "error": type(e).__name__}


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True); self.text = []; self.links = []; self._skip = 0; self._a = None
    def handle_starttag(self, t, a):
        if t in ("script", "style", "noscript", "svg"): self._skip += 1
        if t == "a":
            self._a = [dict(a).get("href") or "", []]
    def handle_endtag(self, t):
        if t in ("script", "style", "noscript", "svg") and self._skip: self._skip -= 1
        if t == "a" and self._a:
            self.links.append((self._a[0], " ".join(self._a[1]).strip())); self._a = None
    def handle_data(self, d):
        if self._skip: return
        d = d.strip()
        if d:
            self.text.append(d)
            if self._a is not None: self._a[1].append(d)


def date_in_url(u):
    s = urldefrag(u)[0].lower()
    m = re.search(r"(20[2-3]\d)[-_/ .]?(0[1-9]|1[0-2])(?!\d)", s)
    if m: return f"{m[1]}-{m[2]}"
    for i, mo in enumerate(MONTHS):
        m = re.search(mo + r"[a-z]*[-_ .]?(20[2-3]\d)", s)
        if m: return f"{m[1]}-{i + 1:02d}"
    m = re.search(r"(?<!\d)(20[2-3]\d)(?!\d)", s)
    return m[1] if m else None


def pdf_date(b):
    m = re.search(rb"/ModDate\s*\(D:(\d{4})(\d{2})", b) or re.search(rb"/CreationDate\s*\(D:(\d{4})(\d{2})", b)
    return f"{m[1].decode()}-{m[2].decode()}" if m else None


def fingerprint(r):
    b = r.get("body") or b""
    if r.get("type") == "application/pdf" or b[:5] == b"%PDF-":
        return "pdf", hashlib.sha256(b).hexdigest(), pdf_date(b), []
    p = Page()
    try: p.feed(b.decode("utf-8", "replace"))
    except Exception: pass
    text = re.sub(r"\s+", " ", " ".join(p.text))
    return "html", hashlib.sha256(text.encode()).hexdigest(), None, p.links


def menu_links(base, links, site, card):
    """Menu-like links: a PDF, or an address or link text that says "menu". Same site, no query strings
    (language copies), not a sub-page of a menu page already on the card."""
    out = {}
    prefixes = [c.rstrip("/") + "/" for c in card if not c.lower().endswith(".pdf")]
    for href, txt in links:
        if not href or SKIP_WORD.search(href): continue
        u = urldefrag(urljoin(base, href))[0]
        if not u.startswith("http") or "?" in u: continue
        if urlparse(u).netloc.replace("www.", "") != site: continue
        path = urlparse(u).path.lower()
        pdf = path.endswith(".pdf")
        t = (txt or "").lower()
        if not (("menu" in path or "menu" in t) and not t.startswith("close")) and not (pdf and MENU_WORD.search(path + " " + t)):
            continue
        if SKIP_WORD.search(t) or path in ("", "/"): continue
        if any(u.startswith(p) for p in prefixes): continue
        out[u] = (txt or "")[:80]
    return dict(list(out.items())[:10])


def main():
    root = sys.argv[1]
    d = os.path.join(root, "archive", "menuwatch"); os.makedirs(d, exist_ok=True)
    sp = os.path.join(d, "state.json")
    state = json.load(open(sp)) if os.path.exists(sp) else {"urls": {}, "found": {}}
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    report = {"at": now, "venues": 0, "changed": [], "new": [], "dead": [], "unreadable": [], "dates": {}}
    seen = set()
    for s in STRETCHES:
        for v in json.load(open(os.path.join(root, f"food-{s}.json")))["venues"]:
            if not v.get("id") or v["id"] in seen: continue
            seen.add(v["id"])
            menus = v.get("menus") or []
            own = [u for _, u in menus if u.startswith("http") and not offsite(u)]
            if not own: continue
            report["venues"] += 1
            site = urlparse(own[0]).netloc.replace("www.", "")
            on_card = {urldefrag(u)[0] for _, u in menus}
            budget = 12
            pages = {}
            for label, u in menus:
                if offsite(u) or budget <= 0: continue
                budget -= 1
                r = fetch(u)
                st = state["urls"].setdefault(u, {"firstSeen": now})
                st["venue"], st["label"], st["status"], st["checked"] = v["id"], label, r["status"], now
                if r["status"] in (404, 410) or r["status"] == "error" and r.get("error") in ("URLError",):
                    report["dead"].append({"venue": v["id"], "name": v["name"], "stretch": s, "label": label, "url": u, "status": r["status"]})
                    continue
                if r["status"] != 200:
                    report["unreadable"].append({"venue": v["id"], "name": v["name"], "url": u, "status": r["status"]}); continue
                kind, h, pdd, links = fingerprint(r)
                pages[r.get("final") or u] = links
                if st.get("hash") and st["hash"] != h:
                    st["lastChanged"] = now
                    report["changed"].append({"venue": v["id"], "name": v["name"], "stretch": s, "label": label, "url": u, "kind": kind})
                st.update(hash=h, kind=kind, lastmod=r.get("lastmod"), pdfDate=pdd, urlDate=date_in_url(u))
                report["dates"][u] = {"url": st["urlDate"], "pdf": pdd, "lastmod": r.get("lastmod"), "firstSeen": st["firstSeen"], "lastChanged": st.get("lastChanged")}
            home = f"{urlparse(own[0]).scheme}://{urlparse(own[0]).netloc}/"
            if home not in pages and budget > 0:
                budget -= 1
                r = fetch(home)
                if r["status"] == 200:
                    pages[home] = fingerprint(r)[3]
            cands = {}
            for base, links in list(pages.items()):
                cands.update(menu_links(base, links, site, on_card))
            # one level down: a menu page found on the home page may list the PDFs
            for u in [c for c in cands if not c.lower().endswith('.pdf')][:3]:
                if budget <= 0 or u in pages or u.lower().split("?")[0].endswith(".pdf"): continue
                budget -= 1
                r = fetch(u)
                if r["status"] == 200:
                    links = fingerprint(r)[3]
                    pages[u] = links
                    cands.update(menu_links(u, links, site, on_card))
            for u, txt in cands.items():
                if u in on_card or u.rstrip("/") in {x.rstrip("/") for x in on_card}: continue
                f = state["found"].setdefault(u, {"firstSeen": now, "venue": v["id"]})
                f["lastSeen"] = now
                report["new"].append({"venue": v["id"], "name": v["name"], "stretch": s, "url": u, "text": txt,
                                      "urlDate": date_in_url(u), "firstSeen": f["firstSeen"], "pdf": u.lower().split("?")[0].endswith(".pdf")})
    json.dump(state, open(sp, "w"), indent=1, sort_keys=True)
    json.dump(report, open(os.path.join(d, "report.json"), "w"), indent=1)
    print(f"venues {report['venues']}, changed {len(report['changed'])}, new {len(report['new'])}, dead {len(report['dead'])}, unreadable {len(report['unreadable'])}")


if __name__ == "__main__":
    main()
