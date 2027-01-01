"""Szuka kodów ABI: Steam, strony z listami i wyniki wyszukiwarki. Zapisuje codes.json."""
import json, os, re, time, urllib.request, urllib.parse
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from xml.etree import ElementTree

STEAM = "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/?appid=2073620&count=30&maxlength=0"
STRONY = [
    "https://timesaver.gg/blog/arena-breakout-infinite-codes",
    "https://www.gamsgo.com/blog/arena-breakout-codes",
    "https://www.topuplive.com/news/arena-breakout-infinite-redeem-codes.html",
]
ZNANE = {"S8JAN5": "2026-12-25", "THANKS4LOOT": "2026-11", "GIMMEVICHBI": "2026-11"}
KOD = re.compile(r"\b(?=[A-Z0-9]*[A-Z])(?=[A-Z0-9]*\d)[A-Z0-9]{6,20}\b")
KONTEKST = re.compile(r"code|redeem", re.I)
DATA = r"(\d{4}-\d{2}-\d{2}|[A-Z][a-z]+ \d{1,2}, \d{4})"
KONIEC = re.compile(r"(?:expir\w*|valid until)\D{0,15}?" + DATA, re.I)

def pobierz(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf-8", "replace")

def postep(tekst):
    """Zgłasza postęp jako status commita, który odczytuje strona."""
    repo, sha, token = (os.environ.get(k) for k in ("GITHUB_REPOSITORY", "GITHUB_SHA", "GH_TOKEN"))
    if not (repo and sha and token):
        return
    dane = json.dumps({"state": "success", "context": "postep", "description": tekst[:140]}).encode()
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/statuses/{sha}", data=dane,
                                 headers={"Authorization": f"Bearer {token}", "User-Agent": "kody-abi"})
    try:
        urllib.request.urlopen(req, timeout=10).close()
        time.sleep(3)  # żeby strona zdążyła pokazać tę pozycję
    except Exception as e:
        print("Postęp:", e)

def iso(t):
    for f in ("%Y-%m-%d", "%B %d, %Y"):
        try:
            return datetime.strptime(t, f).date().isoformat()
        except ValueError:
            pass
    return "nie podano"

def linie(html):
    html = re.sub(r"(?s)<(script|style).*?</\1>", " ", html)
    html = re.sub(r"(?i)</?(p|li|tr|h\d|div|br)\b[^>]*>|\[/?(p|\*|h\d|list)\]", "\n", html)
    return [l.strip() for l in unescape(re.sub(r"<[^>]+>|\[[^\]]*\]|https?://\S+", " ", html)).split("\n") if l.strip()]

def analizuj(html, url, publikacja="nie podano"):
    wygasle, ostatni = False, -9
    for i, l in enumerate(linie(html)):
        if len(l) < 80 and re.search(r"expired", l, re.I):
            wygasle = True
        elif len(l) < 80 and re.search(r"active|working", l, re.I):
            wygasle = False
        if KONTEKST.search(l):
            ostatni = i
        if wygasle or i - ostatni > 5:
            continue
        k = KONIEC.search(l)
        for kod in KOD.findall(l):
            yield kod, publikacja, iso(k.group(1)) if k else "nie podano", url

def z_wyszukiwarki():
    q = urllib.parse.quote(f"Arena Breakout Infinite redeem codes {datetime.now():%B %Y}")
    xml = ElementTree.fromstring(pobierz(f"https://www.bing.com/search?format=rss&q={q}"))
    return [u for u in (e.findtext("link") for e in xml.iter("item")) if u and "infinite" in u.lower()][:6]

def main():
    teraz = datetime.now(timezone.utc)
    try:
        with open("codes.json", encoding="utf-8") as f:
            stare = {c["kod"]: c for c in json.load(f)["kody"]}
    except (OSError, ValueError, KeyError):
        stare = {}
    znane_wczesniej = set(stare) | set(ZNANE)
    for kod, pub in ZNANE.items():
        stare.setdefault(kod, {"kod": kod, "publikacja": pub, "waznosc": "nie podano",
                               "zrodlo": "", "sprawdzony": True, "wykryto": "2027-01-01"})
    znaleziska, ok = [], []
    strony = list(STRONY)
    postep("0|0|Bing: szukam adresów")
    try:
        strony += [u for u in z_wyszukiwarki() if u not in strony]
    except Exception as e:
        print("Wyszukiwarka:", e)
    razem = len(strony) + 1
    postep(f"0|{razem}|Steam: wiadomości ABI")
    try:
        for n in json.loads(pobierz(STEAM))["appnews"]["newsitems"]:
            d = datetime.fromtimestamp(n["date"], timezone.utc).date().isoformat()
            znaleziska += analizuj(n["contents"], n["url"], d)
        ok.append("Steam")
    except Exception as e:
        print("Steam:", e)
    for nr, u in enumerate(strony, 1):
        postep(f"{nr}|{razem}|{urllib.parse.urlparse(u).netloc}")
        try:
            znaleziska += analizuj(pobierz(u), u)
            ok.append(urllib.parse.urlparse(u).netloc)
        except Exception as e:
            print(u, e)
    postep(f"{razem}|{razem}|Zapisuję wyniki")
    for kod, pub, waz, url in znaleziska:
        c = stare.setdefault(kod, {"kod": kod, "publikacja": pub, "waznosc": waz,
                                   "zrodlo": url, "sprawdzony": False,
                                   "wykryto": teraz.date().isoformat()})
        if c["waznosc"] == "nie podano":
            c["waznosc"] = waz
    kody = [c for c in stare.values()
            if c["waznosc"] == "nie podano" or c["waznosc"] >= teraz.date().isoformat()]
    kody.sort(key=lambda c: c["wykryto"], reverse=True)
    nowe = [c for c in kody if c["kod"] not in znane_wczesniej]
    if nowe:
        with open("nowe.txt", "w", encoding="utf-8") as f:
            f.write("".join(f"- `{c['kod']}` (ważność: {c['waznosc']}) {c['zrodlo']}\n" for c in nowe))
    with open("codes.json", "w", encoding="utf-8") as f:
        json.dump({"sprawdzono": teraz.isoformat(timespec="seconds"), "zrodla": ok, "kody": kody},
                  f, ensure_ascii=False, indent=1)

if __name__ == "__main__":
    main()
