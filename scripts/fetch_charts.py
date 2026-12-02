#!/usr/bin/env python3
"""Collect this week's official charts and save them for the Peak Positions site.

Writes:
  data/charts.json             latest week of every chart
  data/archive/<chart-id>.json every week seen so far: {"weeks": {"YYYY-MM-DD": [[rank, title, artist], ...]}}

A chart that fails to load keeps its previous data, with the error noted, so one
site changing its layout never blanks the others.
"""
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"], 1)}


def get(url, pause=1.5):
    """Fetch a page; on 'too many requests' or a server error, wait and try again."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en,ja;q=0.8"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
            time.sleep(pause)  # be polite between requests
            return BeautifulSoup(raw, "lxml")
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == 3:
                raise
            retry = e.headers.get("Retry-After", "")
            wait = int(retry) if retry.isdigit() else 30 * (attempt + 1)
            print(f"  {e.code} from {url}; waiting {min(wait, 120)}s", file=sys.stderr)
            time.sleep(min(wait, 120))


def num(s):
    m = re.search(r"\d+", s or "")
    return int(m.group()) if m else None


def clean(s):
    return re.sub(r"\s+,", ",", re.sub(r"\s+", " ", s or "").strip())


def dmy(text):
    """'30 November 2026' or 'November 30, 2026' -> '2026-11-30'."""
    m = re.search(r"(\d{1,2}) ([A-Za-z]+) (\d{4})", text)
    if m and m.group(2).lower() in MONTHS:
        return f"{m.group(3)}-{MONTHS[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"
    m = re.search(r"([A-Za-z]+) (\d{1,2}), (\d{4})", text)
    if m and m.group(1).lower() in MONTHS:
        return f"{m.group(3)}-{MONTHS[m.group(1).lower()]:02d}-{int(m.group(2)):02d}"
    return None


# ---------- Billboard (billboard.com) ----------
def billboard(slug):
    s = get(f"https://www.billboard.com/charts/{slug}/")
    picker = s.select_one("#chart-date-picker")
    week = picker.get("data-date") if picker else dmy(s.get_text(" "))
    out = []
    for row in s.select("div.o-chart-results-list-row-container"):
        ul = row.select_one("ul.o-chart-results-list-row")
        h3 = row.select_one("h3#title-of-a-story")
        if not ul or not h3:
            continue
        artist_el = h3.find_next_sibling("span")
        toks = [t.strip() for t in ul.stripped_strings]
        rank = num(toks[0]) if toks else None

        def after(label):
            for i, t in enumerate(toks[:-1]):
                if t == label:
                    return num(toks[i + 1])
            return None
        out.append({"rank": rank, "title": clean(h3.get_text()), "artist": clean(artist_el.get_text(" ")) if artist_el else "",
                    "lw": after("LW"), "peak": after("PEAK"), "weeks": after("WEEKS ON CHART")})
    return week, out


# ---------- UK Official Charts ----------
def uk(path):
    s = get(f"https://www.officialcharts.com/charts/{path}/")
    text = re.sub(r"\s+", " ", s.get_text(" "))
    m = re.search(r"\d{1,2} [A-Za-z]+ \d{4} ?[-–] ?(\d{1,2} [A-Za-z]+ \d{4})", text)
    week = dmy(m.group(1)) if m else None
    out, seen = [], set()
    for it in s.select("div.chart-item"):
        key = it.select_one(".chart-key strong") or it.select_one(".position strong")
        name = it.select_one("a.chart-name")
        artist = it.select_one("a.chart-artist")
        if not key or not name:
            continue
        rank = num(key.get_text())
        if rank is None or rank in seen:
            continue
        seen.add(rank)
        title_spans = [sp for sp in name.find_all("span", recursive=False) if "movement-icon" not in (sp.get("class") or [])]
        title = clean(" ".join(sp.get_text(" ") for sp in title_spans)) or clean(name.get_text(" "))

        def stat(cls):
            li = it.select_one(f".stats li.{cls}")
            return num(li.get_text(" ")) if li else None
        out.append({"rank": rank, "title": title, "artist": clean(artist.get_text(" ")) if artist else "",
                    "lw": stat("movement"), "peak": stat("peak"), "weeks": stat("weeks")})
    return week, out


# ---------- ARIA ----------
def aria(path):
    s = get(f"https://www.aria.com.au/charts/{path}")
    h = s.find(["h1", "h2"], string=re.compile(r"week of", re.I))
    week = dmy(h.get_text(" ")) if h else dmy(s.get_text(" "))
    out, seen = [], set()
    for it in s.select(".c-chart-item"):
        toks = [t.strip() for t in it.stripped_strings]
        if len(toks) < 3:
            continue
        rank = num(toks[0])
        if rank is None or rank in seen:
            continue
        seen.add(rank)

        def before(label):
            for i, t in enumerate(toks):
                if t.lower() == label and i > 0:
                    return num(toks[i - 1])
            return None
        out.append({"rank": rank, "title": toks[1], "artist": toks[2],
                    "lw": before("last week"), "peak": before("peak"), "weeks": before("weeks in")})
    return week, out


# ---------- Oricon weekly ----------
def oricon(kind, pages=3):
    out, week = [], None
    base = f"https://www.oricon.co.jp/rank/{kind}/w/"
    first = get(base, pause=8)
    links = sorted({a["href"] for a in first.select("a[href]") if re.fullmatch(rf"/rank/{kind}/w/\d{{4}}-\d{{2}}-\d{{2}}/", a["href"])})
    if links:
        week = re.search(r"\d{4}-\d{2}-\d{2}", links[-1]).group()
    for p in range(1, pages + 1):
        s = first if p == 1 else get(f"{base}{week}/p/{p}/", pause=8)
        for e in s.select("section.box-rank-entry"):
            n = e.select_one("p.num")
            t = e.select_one("h2.title")
            a = e.select_one("p.name")
            if not n or not t:
                continue
            peak = None
            for li in e.select("ul.list li"):
                if "最高順位" in li.get_text():
                    peak = num(li.get_text())
            status = e.select_one("p.status")
            out.append({"rank": num(n.get_text()), "title": clean(t.get_text()), "artist": clean(a.get_text()) if a else "",
                        "lw": None, "peak": peak, "weeks": None,
                        "new": bool(status and "new" in (status.get("class") or []))})
    # the URL date is the Monday the chart is published; title shows the sales week
    return week, out


# ---------- Billboard Japan Hot 100 ----------
def billboard_japan():
    s = get("https://www.billboard-japan.com/charts/detail?a=hot100")
    m = re.search(r"(\d{4})/(\d{2})/(\d{2})\s*公開", s.get_text(" "))
    week = f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None
    out = []
    for tr in s.select("table tr"):
        r = tr.select_one(".rank_detail p.rank") or tr.select_one("td.rank_td span")
        t = tr.select_one("p.musuc_title")
        if not r or not t:
            continue
        a = tr.select_one("p.artist_name")
        last = tr.select_one("span.last")
        weeks = tr.select_one("span.charts_in")
        out.append({"rank": num(r.get_text()), "title": clean(t.get_text()), "artist": clean(a.get_text()) if a else "",
                    "lw": num(last.get_text()) if last else None, "peak": None,
                    "weeks": num(weeks.get_text()) if weeks else None})
    return week, out


# ---------- Melon Global-K Chart (artists, daily) ----------
# Melon's robots.txt allows /global-k-chart for all crawlers (its other chart pages are off limits).
# The page builds its list with JavaScript, so it is loaded in a headless browser.
def melon_global_k():
    import os
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        exe = os.environ.get("CHROMIUM_PATH")
        browser = pw.chromium.launch(**({"executable_path": exe} if exe else {}))
        try:
            page = browser.new_page(user_agent=UA, locale="ko-KR")
            page.goto("https://www.melon.com/global-k-chart", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_selector('li[data-testid="chart-item"]', timeout=45000)
            page.wait_for_timeout(1500)
            html = page.content()
        finally:
            browser.close()
    time.sleep(1.5)
    s = BeautifulSoup(html, "lxml")
    m = re.search(r"(20\d\d)\.(\d\d)\.(\d\d)", s.get_text(" "))
    day = f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None
    out = []
    for it in s.select('li[data-testid="chart-item"]'):
        btn = it.find("button", attrs={"aria-label": re.compile("위,")})
        if not btn:
            continue
        parts = [x.strip() for x in btn["aria-label"].split(",")]
        rank = num(parts[0])
        artist = re.sub(r"\s*상세보기$", "", ", ".join(parts[2:])).strip()
        move, lw, new = parts[1] if len(parts) > 1 else "", None, False
        n = num(move)
        if "신규" in move:
            new = True
        elif "상승" in move and n:
            lw = rank + n
        elif "하락" in move and n:
            lw = rank - n
        elif "변동 없음" in move:
            lw = rank
        if rank and artist:
            out.append({"rank": rank, "title": "", "artist": artist, "lw": lw, "peak": None, "weeks": None, "new": new})
    return day, out


CHARTS = [
    # id, name, country, kind, fetcher
    ("billboard-hot-100", "Billboard Hot 100", "US", "songs", lambda: billboard("hot-100")),
    ("billboard-200", "Billboard 200", "US", "albums", lambda: billboard("billboard-200")),
    ("billboard-global-200", "Billboard Global 200", "Global", "songs", lambda: billboard("billboard-global-200")),
    ("billboard-global-excl-us", "Billboard Global Excl. US", "Global", "songs", lambda: billboard("billboard-global-excl-us")),
    ("uk-singles", "Official Singles Chart", "UK", "songs", lambda: uk("singles-chart")),
    ("uk-albums", "Official Albums Chart", "UK", "albums", lambda: uk("albums-chart")),
    ("aria-singles", "ARIA Top 50 Singles", "Australia", "songs", lambda: aria("singles-chart")),
    ("aria-albums", "ARIA Top 50 Albums", "Australia", "albums", lambda: aria("albums-chart")),
    ("billboard-japan-hot-100", "Billboard Japan Hot 100", "Japan", "songs", billboard_japan),
    ("oricon-singles", "Oricon Weekly Singles", "Japan", "songs", lambda: oricon("js")),
    ("oricon-albums", "Oricon Weekly Albums", "Japan", "albums", lambda: oricon("ja")),
    ("billboard-canadian-hot-100", "Billboard Canadian Hot 100", "Canada", "songs", lambda: billboard("canadian-hot-100")),
    ("billboard-global-k-songs", "Billboard Global K-Songs", "South Korea", "songs", lambda: billboard("billboard-korea-global-k-songs")),
    ("melon-global-k", "Melon Global-K Chart (artists, daily)", "South Korea", "artists", melon_global_k),
]


def latest_monday_jst():
    """Oricon dates each weekly chart by the Monday it is published (Japan time)."""
    from datetime import timedelta
    now = datetime.now(timezone(timedelta(hours=9)))
    return (now - timedelta(days=now.weekday())).date().isoformat()


def main():
    only = set(sys.argv[1:])
    DATA.mkdir(exist_ok=True)
    (DATA / "archive").mkdir(exist_ok=True)
    path = DATA / "charts.json"
    prev = {c["id"]: c for c in json.loads(path.read_text()).get("charts", [])} if path.exists() else {}
    charts, failures, changed = [], 0, False
    for cid, name, country, kind, fetch in CHARTS:
        if only and cid not in only:
            if cid in prev:
                charts.append(prev[cid])
            continue
        old = prev.get(cid, {})
        if cid.startswith("oricon") and old.get("entries") and old.get("week") == latest_monday_jst() and not old.get("error"):
            charts.append(old)  # Oricon publishes weekly and rate-limits; skip when we already have this week
            print(f"skip {cid}: already have week {old['week']}")
            continue
        rec = {"id": cid, "name": name, "country": country, "kind": kind}
        try:
            week, entries = fetch()
            entries = [e for e in entries if e.get("rank") and (e.get("title") or e.get("artist"))]
            if len(entries) < 10:
                raise ValueError(f"only {len(entries)} entries parsed; the page layout may have changed")
            entries.sort(key=lambda e: e["rank"])
            same = old.get("week") == week and old.get("entries") == entries
            rec.update(week=week, entries=entries, fetched=old.get("fetched") if same else datetime.now(timezone.utc).isoformat(timespec="minutes"))
            changed = changed or not same or "error" in old
            print(f"ok   {cid}: {len(entries)} entries, week {week}")
            arch_path = DATA / "archive" / f"{cid}.json"
            arch = json.loads(arch_path.read_text()) if arch_path.exists() else {"weeks": {}}
            if week:
                arch["weeks"][week] = [[e["rank"], e["title"], e["artist"]] for e in entries]
                arch_path.write_text(json.dumps(arch, ensure_ascii=False, separators=(",", ":"), sort_keys=True))
        except Exception as e:  # keep last good data
            failures += 1
            print(f"FAIL {cid}: {e}", file=sys.stderr)
            rec.update({k: old[k] for k in ("week", "entries", "fetched") if k in old})
            rec["error"] = str(e)[:200]
            changed = changed or old.get("error") != rec["error"]
        charts.append(rec)
    if not changed and path.exists():
        print("no chart changed; leaving data as it is")
        return 0
    out = {"updated": datetime.now(timezone.utc).isoformat(timespec="minutes"), "charts": charts}
    path.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    print(f"wrote {path} ({failures} failed)")
    return 1 if failures == len(charts) else 0


if __name__ == "__main__":
    sys.exit(main())
