"""Nieuws, strip, weerspreuk en weer. Elke bron mag uitvallen zonder dat de krant uitvalt."""
from __future__ import annotations
import html, io, json, logging, random, re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
import requests
from defusedxml import ElementTree as ET
from PIL import Image

log = logging.getLogger("kader")
KOP = {"User-Agent": "KaderKrant/1.0 (huiselijk gebruik; 1 keer per dag)"}
MAX_BYTES = 6_000_000


def haal(url, **kw):
    with requests.get(url, headers=KOP, timeout=20, stream=True, **kw) as r:
        r.raise_for_status()
        buf = b""
        for stuk in r.iter_content(65536):
            buf += stuk
            if len(buf) > MAX_BYTES:
                raise ValueError("antwoord te groot")
        return buf


# ---------- nieuws ----------
RUBRIEKEN = [
    ("Politiek", "VRT NWS", "feed", "https://www.vrt.be/vrtnws/nl.rss.articles.xml"),
    ("Techniek", "TechPulse", "feed", "https://www.techpulse.be/feed/"),
    ("Geneeskunde", "De Specialist", "pagina", "https://www.despecialist.eu/nl/"),
]
POLITIEK = re.compile(r"regering|minister|premier|kamer\b|parlement|begroting|verkiezing|staatshervorming|"
                      r"de wever|rousseau|bouchez|vooruit|cd&v|n-va|\bmr\b|groen\b|open vld|vlaams belang|pvda|federale|"
                      r"senaat|coalitie|ontslagnemend|vakbond|pensioen", re.I)
BUITENLAND = re.compile(r"trump|poetin|\bvs\b|amerikaan|brits|frankrijk|frans|duits|oekra|isra|china|nederland|senaatscommissie", re.I)

# Voorkeuren: omschrijving voor Gemini, en trefwoorden die deze titels vooraan zetten (ook als Gemini niet antwoordt).
VOORKEUR = {
    "Politiek": ("federale Belgische politiek of de begroting", re.compile(
        r"federa(?:al|le)\b|begroting|besparing|saneren|sanering|staatsschuld|meerwaardebelasting|btw\b|indexsprong|arizona|"
        r"kernkabinet|de wever|minister van (?:financi|begroting)|belgische regering|\bkamer\b", re.I)),
    "Techniek": ("artificiële intelligentie (AI) of robotica", re.compile(
        r"\bAI\b|artifici[eë]le intelligentie|kunstmatige intelligentie|chatbot|chatgpt|openai|anthropic|\bclaude\b|\bgemini\b|"
        r"copilot|taalmodel|deepfake|robot|humano[iï]de", re.I)),
    "Geneeskunde": ("financiën van artsen en zorg (honoraria, tarieven, budget) of de hervorming van de nomenclatuur", re.compile(
        r"nomenclatuur|ereloon|erelonen|honorari|supplement(?:en)?\b|tarie(?:f|ven)|remgeld|groeinorm|financier|budget|begroting|"
        r"besparing|medicomut|tariefakkoord|akkoord artsen|derdebetaler|indexering|fiscaal|fiscale|belasting|pensioen", re.I)),
}


def voorkeur_eerst(rub, titels, aantal=15):
    pas = VOORKEUR[rub][1].search
    return ([t for t in titels if pas(t)] + [t for t in titels if not pas(t)])[:aantal]


def _schoon(t):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", t or ""))).strip()


def lees_feed(data: bytes, nu: datetime, max_dagen=3):
    uit = []
    for el in ET.fromstring(data).iter():
        if el.tag.rsplit("}", 1)[-1] not in ("item", "entry"):
            continue
        v = {}
        for k in el:
            naam = k.tag.rsplit("}", 1)[-1]
            v.setdefault(naam, k.get("href") if naam == "link" and k.get("href") else (k.text or ""))
        d = v.get("pubDate") or v.get("published") or v.get("updated")
        try:
            wanneer = parsedate_to_datetime(d) if "," in d else datetime.fromisoformat(d.strip().replace("Z", "+00:00"))
        except Exception:
            continue
        if wanneer.tzinfo is None:
            wanneer = wanneer.replace(tzinfo=timezone.utc)
        titel, link = _schoon(v.get("title")), v.get("link", "")
        if not titel or nu - wanneer > timedelta(days=max_dagen) or "/partnerinfo/" in link:
            continue
        uit.append((wanneer, titel))
    uit.sort(reverse=True)
    return [t for _, t in uit]


def lees_specialist(data: bytes):
    uit = []
    for link, tekst in re.findall(r'<a[^>]+href="([^"]*/nl/nieuws/[^"]+\.html)"[^>]*>(.*?)</a>',
                                  data.decode("utf-8", "replace"), re.S):
        t = _schoon(tekst)
        if 20 <= len(t) <= 140 and "/medisch-nieuws/" not in link and t not in uit:
            uit.append(t)
    return uit


def kies_nieuws(ha, geheugen, nu, opties):
    lijsten = {}
    for rub, bron, soort, url in RUBRIEKEN:
        try:
            data = haal(url)
            titels = lees_feed(data, nu) if soort == "feed" else lees_specialist(data)
        except Exception as e:
            log.warning("%s: niet opgehaald (%s)", bron, e)
            titels = []
        al = set(geheugen.get("titels", []))
        titels = [t for t in titels if t not in al and len(t) <= 130]
        if rub == "Politiek":
            pol = [t for t in titels if POLITIEK.search(t) or VOORKEUR[rub][1].search(t)]
            titels = [t for t in pol if not BUITENLAND.search(t)] or pol
        lijsten[rub] = voorkeur_eerst(rub, titels)
    keuze = gemini(ha, lijsten, opties) if opties.get("gemini", True) else {}
    uit = []
    for rub, bron, _, _ in RUBRIEKEN:
        L = lijsten[rub]
        if L:
            n = keuze.get(rub, 1)
            uit.append((rub, bron, L[n - 1 if 1 <= n <= len(L) else 0]))
    return uit


def gemini(ha, lijsten, opties):
    """Gemini geeft alleen nummers terug: het kan dus geen titel verzinnen of herschrijven."""
    vol = {r: L for r, L in lijsten.items() if len(L) > 1}
    if not vol:
        return {}
    opdracht = ("Kies per rubriek het nummer van de belangrijkste titel voor een Belgisch gezin. "
                "Sluit een titel duidelijk aan bij de voorkeur van die rubriek, kies dan de belangrijkste daarvan; anders de belangrijkste van alle. "
                "Geen reclame, tests, tips of geruchten. Kies geen twee titels over hetzelfde. Antwoord direct.\n")
    velden = {}
    for r, L in vol.items():
        opdracht += f"\n{r.upper()} (voorkeur: {VOORKEUR[r][0]}):\n" + "\n".join(f"{i}. {t}" for i, t in enumerate(L, 1)) + "\n"
        velden[r.lower()] = {"required": True, "selector": {"number": {"min": 1, "max": len(L)}}}
    import time
    for poging in range(opties.get("pogingen", 4)):
        try:
            d = ha.dienst("ai_task", "generate_data", {
                "entity_id": opties.get("ai_entity", "ai_task.google_ai_task"),
                "task_name": "Krantentitels", "instructions": opdracht, "structure": velden})["data"]
            return {r: int(d[r.lower()]) for r in vol}
        except Exception as e:
            log.warning("Gemini, poging %d mislukt: %s", poging + 1, e)
            time.sleep(opties.get("wacht", 60) if poging < opties.get("pogingen", 4) - 1 else 0)
    return {}


# ---------- xkcd ----------
def past(breedte, hoogte, dubbel):
    """Alleen brede strips waarvan de tekst na schalen groot genoeg blijft."""
    b = breedte / (2 if dubbel else 1)
    return breedte / hoogte >= 1.35 and b <= 640


def strip_ophalen(geheugen, rng=random):
    nieuwste = json.loads(haal("https://xkcd.com/info.0.json"))
    gezien, afgekeurd = set(geheugen.get("xkcd", [])), set(geheugen.get("xkcd_nee", []))
    nr = [nieuwste["num"]] if nieuwste["num"] not in gezien | afgekeurd else []
    pool = [n for n in range(1100, nieuwste["num"]) if n not in gezien | afgekeurd and n != 1190]
    nr += rng.sample(pool, min(12, len(pool)))
    for n in nr:
        try:
            info = nieuwste if n == nieuwste["num"] else json.loads(haal(f"https://xkcd.com/{n}/info.0.json"))
            url = info["img"]
            if not re.fullmatch(r"https://imgs\.xkcd\.com/comics/[\w().-]+\.(png|jpg)", url) or info.get("extra_parts"):
                raise ValueError("bijzondere strip")
            dubbel = True
            try:
                data = haal(re.sub(r"\.(png|jpg)$", r"_2x.\1", url))
            except Exception:
                data, dubbel = haal(url), False
            im = Image.open(io.BytesIO(data)); im.load()
            if not past(*im.size, dubbel):
                raise ValueError(f"vorm past niet {im.size}")
            return dict(nr=n, titel=_schoon(info["title"]), beeld=plat(im))
        except Exception as e:
            log.info("xkcd %s overgeslagen: %s", n, e)
            geheugen.setdefault("xkcd_nee", []).append(n)
    return None


def plat(im):
    im = im.convert("RGBA")
    wit = Image.new("RGBA", im.size, "white")
    return Image.alpha_composite(wit, im).convert("L")


# ---------- weer ----------
WEER = {"sunny": "zon", "clear-night": "helder", "partlycloudy": "half bewolkt", "cloudy": "bewolkt",
        "rainy": "regen", "pouring": "veel regen", "fog": "mist", "snowy": "sneeuw",
        "snowy-rainy": "natte sneeuw", "lightning": "onweer", "lightning-rainy": "onweer", "hail": "hagel",
        "windy": "wind", "windy-variant": "wind", "exceptional": "let op"}


def weer_uren(voorspelling, vandaag, tz, uren=(8, 10, 12, 14, 17, 20)):
    per = {}
    for v in voorspelling or []:
        d = datetime.fromisoformat(v["datetime"]).astimezone(tz)
        if d.date() == vandaag:
            per[d.hour] = v
    uit = []
    for u in uren:
        v = per.get(u)
        if not v:
            continue
        t = round(v["temperature"])
        w = WEER.get(v.get("condition"), v.get("condition") or "")
        if w == "regen" and (v.get("precipitation") or 0) < .5:
            w = "lichte regen"
        uit.append(dict(uur=f"{u} u", temp=t, tekst=w, vorst=v["temperature"] <= 0))
    return uit


def spreuk(vandaag, uren, geheugen, lijst=None):
    lijst = lijst or json.loads((Path(__file__).parent / "spreuken.json").read_text("utf-8"))
    teksten = " ".join(u["tekst"] for u in uren)
    temps = [u["temp"] for u in uren]
    nu = set()
    if "regen" in teksten: nu.add("regen")
    elif uren: nu.add("droog")
    if "zon" in teksten: nu.add("zon")
    if "bewolkt" in teksten or "mist" in teksten: nu.add("bewolkt")
    if temps:
        if min(temps) <= 1: nu.add("koud")
        if min(temps) >= 5: nu.add("zacht")
        if max(temps) >= 25: nu.add("warm")
    laatst = geheugen.setdefault("spreuken", {})
    best = None
    for s in lijst:
        if "m" in s and vandaag.month not in s["m"]: continue
        if "d" in s and not s["d"][0] <= vandaag.day <= s["d"][1]: continue
        if "s" in s and s["s"] not in nu: continue
        vorige = laatst.get(s["t"])
        dagen = (vandaag - datetime.fromisoformat(vorige).date()).days if vorige else 400
        if dagen == 0: dagen = 1000      # opnieuw gemaakt op dezelfde dag: zelfde spreuk houden
        score = dagen + (300 if "d" in s else 60 if "m" in s and "s" in s else 40 if "m" in s else 0)
        if best is None or score > best[0]:
            best = (score, s["t"])
    if not best:
        return "Na regen komt zonneschijn."
    laatst[best[1]] = vandaag.isoformat()
    return best[1]
