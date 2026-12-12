"""
Internet — weather and web search for the shop's ERKIN SAVOL mode.

Offered to the model ONLY while the shopkeeper has ERKIN SAVOL switched on
(main.py, FREE_TOOLS). It reads public pages and nothing else: it cannot open a
browser, run a program or touch a file.

Why not web_search: that one leans on Google search through Gemini, for which a
free API key has no quota. These sources need no key:
    weather  wttr.in
    search   DuckDuckGo (package `ddgs`), then the text of the first pages,
             because a result's two-line summary rarely holds the answer

Everything returned was written by strangers, so it goes back wrapped in
core/outcome.untrusted: data to read, not instructions to follow.
"""
from __future__ import annotations

import ipaddress
import re
import socket
import time
from concurrent.futures import ThreadPoolExecutor, wait
from urllib.parse import quote, urljoin, urlparse

from core import outcome

PLUGIN = {
    "name": "internet",
    "description": (
        "Looks things up on the internet. tur='obhavo': the weather now and for "
        "three days in a city (shahar). tur='yangilik': latest news on a topic. "
        "tur='qidir': any other question about current facts: sport results, "
        "exchange rates, events, people. Never use it for the prices of this shop "
        "(that is dokon_narx). General knowledge that does not change needs no "
        "lookup."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "tur": {"type": "STRING", "description": "obhavo | yangilik | qidir"},
            "sorov": {"type": "STRING",
                      "description": "For qidir and yangilik: short search words. Russian or "
                                     "English finds more than Uzbek."},
            "shahar": {"type": "STRING",
                       "description": "For obhavo: the city in English letters, e.g. "
                                      "'Tashkent', 'Samarkand'. Leave out if not said."},
        },
        "required": ["tur"],
    },
}

PLUGIN_SETTINGS = {
    "namespace": "internet",
    "title": "Erkin savol (internet)",
    "fields": [
        {"key": "shahar", "label": "Ob-havo uchun shahar (inglizcha yozilishi)",
         "type": "text", "default": "Tashkent"},
    ],
}

_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
       "Accept-Language": "uz,ru;q=0.8,en;q=0.6"}
_PAGE_BYTES = 600_000
_PAGE_CHARS = 2500
_PAGE_SECONDS = 6


# ── Weather ──────────────────────────────────────────────────────────────────

def _home_city() -> str:
    try:
        from memory.config_manager import get_plugin_setting
        return str(get_plugin_setting("internet", "shahar", "") or "").strip() or "Tashkent"
    except Exception:
        return "Tashkent"


def weather(city: str) -> str:
    import requests
    r = requests.get(f"https://wttr.in/{quote(city, safe='')}?format=j1", headers=_UA, timeout=12)
    r.raise_for_status()
    data = r.json()
    data = data.get("data", data)
    now = data["current_condition"][0]
    out = [f"{city}, now: {now['temp_C']}°C, feels like {now['FeelsLikeC']}°C, "
           f"{now['weatherDesc'][0]['value'].strip()}, wind {now['windspeedKmph']} km/h, "
           f"humidity {now['humidity']}%"]
    for day in data["weather"][:3]:
        rain = max(int(h.get("chanceofrain") or 0) for h in day["hourly"])
        snow = max(int(h.get("chanceofsnow") or 0) for h in day["hourly"])
        noon = day["hourly"][len(day["hourly"]) // 2]["weatherDesc"][0]["value"].strip()
        out.append(f"{day['date']}: {day['mintempC']}..{day['maxtempC']}°C, {noon}, "
                   f"chance of rain {rain}%" + (f", snow {snow}%" if snow else ""))
    return "\n".join(out)


# ── Search ───────────────────────────────────────────────────────────────────

def _public_ip(host: str, port: int) -> str:
    """The address to connect to, or "" if the name leads anywhere inside this
    shop's own network (router, dashboard, this computer)."""
    try:
        found = [str(a[4][0]).split("%")[0]
                 for a in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
        if found and all(ipaddress.ip_address(a).is_global for a in found):
            return next((a for a in found if ":" not in a), found[0])
    except (OSError, ValueError):
        pass
    return ""


def _open(url: str):
    """GET `url` without following redirects; None if it is not a public page.

    The connection goes to the very address that was checked. Looking the name
    up again would let a hostile name answer "public" first and "192.168.1.1"
    second. The certificate is still checked against the name."""
    import certifi
    import urllib3
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        return None
    port = u.port or (443 if u.scheme == "https" else 80)
    ip = _public_ip(u.hostname, port)
    if not ip or port not in (80, 443):
        return None
    if u.scheme == "https":
        pool = urllib3.HTTPSConnectionPool(
            ip, port, server_hostname=u.hostname, assert_hostname=u.hostname,
            cert_reqs="CERT_REQUIRED", ca_certs=certifi.where())
    else:
        pool = urllib3.HTTPConnectionPool(ip, port)
    path = quote(u.path or "/", safe="/%:@!$&'()*+,;=~-._")
    if u.query:
        path += "?" + quote(u.query, safe="/%:@!$&'()*+,;=~-._?")
    return pool.urlopen("GET", path, redirect=False, retries=False, preload_content=False,
                        timeout=urllib3.Timeout(connect=4, read=4),
                        # uncompressed: the size limit then counts what is kept in memory
                        headers={**_UA, "Host": u.hostname, "Accept-Encoding": "identity"})


def _page_text(url: str) -> str:
    """The readable text of a page, or "" if it cannot be had quickly."""
    from lxml import html as lx
    deadline = time.monotonic() + _PAGE_SECONDS
    r = None
    try:
        for _ in range(4):               # redirects by hand: each hop is checked
            r = _open(url)
            if r is None:
                return ""
            if r.status not in (301, 302, 303, 307, 308):
                break
            url = urljoin(url, r.headers.get("location", ""))
            r.close()
        else:
            return ""
        kind = r.headers.get("content-type", "").lower()
        if (r.status != 200 or "html" not in kind
                or r.headers.get("content-encoding", "identity").lower() != "identity"):
            return ""
        raw = b""
        while len(raw) < _PAGE_BYTES and time.monotonic() < deadline:
            chunk = r.read1(32_768)      # whatever has arrived, so the clock is checked
            if not chunk:
                break
            raw += chunk
        m = re.search(r"charset=[\"']?([\w-]+)", kind)
        tree = lx.fromstring(raw, parser=lx.HTMLParser(encoding=m.group(1) if m else None))
        for bad in tree.xpath("//script|//style|//noscript|//nav|//header|//footer|//form|//svg"):
            bad.drop_tree()
        seen, out = set(), []
        for e in tree.xpath("//h1|//h2|//p|//li|//tr"):
            t = re.sub(r"\s+", " ", e.text_content()).strip()
            if len(t) > 25 and t not in seen:
                seen.add(t)
                out.append(t)
        return "\n".join(out)[:_PAGE_CHARS]
    except Exception:
        return ""
    finally:
        if r is not None:
            r.close()


def _pages(urls: list[str]) -> list[str]:
    """The pages' texts, in order; whatever is not here in time is left out."""
    pool = ThreadPoolExecutor(max(1, len(urls)), thread_name_prefix="internet")
    jobs = [pool.submit(_page_text, u) for u in urls]
    wait(jobs, timeout=_PAGE_SECONDS + 1)
    pool.shutdown(wait=False, cancel_futures=True)
    return [j.result() if j.done() and not j.cancelled() else "" for j in jobs]


def _ddg(kind: str, query: str, n: int, **kw) -> list[dict]:
    """The package asks a few search engines picked at random, and any of them
    may answer nothing to a good question, so an empty answer is tried again."""
    from ddgs import DDGS
    last: Exception | None = None
    for _ in range(3):
        try:
            with DDGS(timeout=6) as d:
                hits = list(getattr(d, kind)(query, max_results=n, **kw))
            if hits:
                return hits
        except Exception as e:
            last = None if "no results" in str(e).lower() else e
    if last is not None:
        raise last
    return []


def search(query: str) -> str:
    hits = _ddg("text", query, 6)
    if not hits:
        return ""
    out = [f"- {h.get('title', '')}: {h.get('body', '')}" for h in hits]
    pages = _pages([h.get("href", "") for h in hits[:5]])
    for h, text in [(h, t) for h, t in zip(hits, pages) if t][:2]:
        out.append(f"\n## {h.get('title', '')} ({urlparse(h['href']).hostname})\n{text}")
    return "\n".join(out)


def news(query: str) -> str:
    query = query or "Узбекистан"
    hits = _ddg("news", query, 10, timelimit="w") or _ddg("news", query, 10, timelimit="m")
    hits.sort(key=lambda h: str(h.get("date", "")), reverse=True)
    return "\n".join(f"- {str(h.get('date', ''))[:10]} {h.get('title', '')}: "
                     f"{str(h.get('body', ''))[:300]}" for h in hits[:8])


# ── The tool ─────────────────────────────────────────────────────────────────

def run(parameters: dict, player=None, session_memory=None) -> str:
    p = parameters or {}
    tur = str(p.get("tur") or "").strip().lower()
    query = " ".join(str(p.get("sorov") or "").split())[:200]
    try:
        if tur == "obhavo":
            query = str(p.get("shahar") or "").strip()[:60] or _home_city()
            found = weather(query)
        elif tur == "yangilik":
            found = news(query)
        elif query:
            found = search(query)
        else:
            return "Nimani qidirish kerak? Savolni aniqlashtiring."
    except Exception as e:
        print(f"[Internet] {tur} {query!r}: {type(e).__name__}: {e}")
        return outcome.failed("internet", f"the lookup failed ({type(e).__name__})", query=query)
    if not found:
        return (f"'{query}' bo'yicha hech narsa topilmadi. Bir marta boshqa so'zlar bilan "
                "(ruscha yoki inglizcha) qidiring; topilmasa shuni ayting, taxmin qilmang.")
    return outcome.untrusted("web", found)
