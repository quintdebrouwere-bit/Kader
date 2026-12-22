"""Van agenda naar krantenkop. Geen netwerk, dus volledig te testen."""
from __future__ import annotations
import re
from datetime import date, datetime, time, timedelta

DAGEN = ["maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag", "zondag"]
MAANDEN = ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus",
           "september", "oktober", "november", "december"]
PLAATSEN = ("Rumbeke", "Menen", "Torhout")


def uur(d: datetime) -> str:
    return f"{d.hour}" if d.minute == 0 else f"{d.hour}.{d.minute:02d}"


class Item:
    def __init__(self, ruw: dict, tz, werkagenda: bool, verberg=()):
        s, e = ruw["start"], ruw["end"]
        self.heledag = "date" in s and "dateTime" not in s
        if self.heledag:
            a, b = date.fromisoformat(s["date"]), date.fromisoformat(e["date"])
            self.start = datetime.combine(a, time(), tz)
            self.einde = datetime.combine(b, time(), tz)
        else:
            self.start = datetime.fromisoformat(s["dateTime"]).astimezone(tz)
            self.einde = datetime.fromisoformat(e["dateTime"]).astimezone(tz)
        self.titel = (ruw.get("summary") or "Afspraak").strip()
        self.plaats = (ruw.get("location") or "").strip()
        m = re.match(r"TDB\s*[–—-]\s*(.+)", self.titel)
        self.werk = bool(werkagenda and m)
        self.soort, self.kop, self.detail, self.werkplaats = "afspraak", self.titel, "", None
        if self.werk:
            self._werk(m.group(1))
        else:
            laag = self.titel.lower()
            if any(w and w in laag for w in verberg):
                self.kop = "Afspraak"

    def _werk(self, t: str):
        l = t.lower()
        self.werkplaats = next((p for p in PLAATSEN if p.lower() in (t + " " + self.plaats).lower()), None)
        if "recup" in l:
            self.soort, self.kop = "recup", "Recup"
        elif "verlof" in l or "vrije dag" in l or "vakantie" in l:
            self.soort, self.kop = "vrij", "Verlof" if "verlof" in l else "Vrije dag"
        elif "achterwacht" in l:
            self.soort, self.kop = "achterwacht", "Achterwacht"
        elif re.match(r"wacht\s*1", l):
            self.soort, self.kop = "wacht", "Wacht"
        else:
            self.soort = "post"
            thuis = "thuis" in l or self.plaats.lower() == "thuis"
            self.thuis = thuis
            naam = re.sub(r"\s*\(.*?\)", "", t).strip()
            self.kop = "Thuiswerk" if thuis else (self.werkplaats or naam)
            self.detail = ("vroege post" if "v-post" in l else "late post" if "l-post" in l
                           else "weekend" if "weekend" in l else naam if naam != self.kop else "")

    @property
    def duur(self):
        return self.einde - self.start

    def op(self, d: date) -> bool:
        return self.start.date() <= d and self.einde > datetime.combine(d, time(), self.start.tzinfo)

    def begint(self, d: date) -> bool:
        return self.start.date() == d

    def uren(self) -> str:
        return f"{uur(self.start)} tot {uur(self.einde)} uur"


def datum(d: date) -> str:
    return f"{d.day} {MAANDEN[d.month-1]}"


def lees(werk, gedeeld, tz, verberg=()):
    items = [Item(r, tz, True, verberg) for r in werk]
    gedeeld = [Item(r, tz, False, verberg) for r in gedeeld]
    # "Verlof" in de gedeelde agenda herhaalt enkel de werkagenda
    items += [i for i in gedeeld if i.titel.lower() != "verlof"]
    return sorted(items, key=lambda i: i.start)


def kop(items, vandaag: date, feestdag=None, rijtijd=None, naam="Thomas"):
    """(grote kop, regel eronder). rijtijd: {plaats: minuten}."""
    werk = [i for i in items if i.werk and i.begint(vandaag)]
    lopend = [i for i in items if i.werk and i.op(vandaag)]
    post = next((i for i in werk if i.soort == "post"), None)
    lange_wacht = next((i for i in werk if i.soort == "wacht" and i.duur > timedelta(hours=16)), None)

    def rit(p):
        m = (rijtijd or {}).get(p)
        return f", {round(m)} min rijden" if m else ""

    if post:
        if post.thuis:
            return f"{naam} werkt thuis", ", ".join(x for x in (post.detail, f"van {post.uren()}") if x)
        k = f"{naam} werkt in {post.werkplaats}" if post.werkplaats else f"{naam}: {post.kop}"
        det = post.detail.replace(f" {post.werkplaats}", "") if post.werkplaats else post.detail
        return k, ", ".join(x for x in (det, post.uren()) if x) + rit(post.werkplaats)
    if lange_wacht:
        p = lange_wacht.werkplaats
        return f"{naam} heeft wacht", (f"{p}, " if p else "") + "tot morgen " + uur(lange_wacht.einde) + " uur" + rit(p)
    if feestdag:
        volgend = _volgend(items, vandaag)
        return feestdag, volgend
    if any(i.soort == "recup" for i in lopend if i.start.date() == vandaag or i.heledag):
        return f"{naam} recupereert", "na de wacht"
    vrij = next((i for i in lopend if i.soort == "vrij"), None)
    if vrij:
        laatste = (vrij.einde - timedelta(seconds=1)).date()
        k = f"{naam} heeft verlof" if vrij.kop == "Verlof" else f"{naam} is vrij"
        return k, f"nog tot en met {DAGEN[laatste.weekday()]} {datum(laatste)}" if laatste > vandaag else _volgend(items, vandaag)
    avond = next((i for i in werk if i.soort in ("wacht", "achterwacht")), None)
    if avond:
        return f"{naam} heeft wacht", ", ".join(x for x in (avond.werkplaats, f"vanaf {uur(avond.start)} uur") if x)
    if vandaag.weekday() >= 5:
        return f"Het is {DAGEN[vandaag.weekday()]}", _volgend(items, vandaag)
    # niets gevonden op een weekdag: wellicht is het rooster nog niet ingevuld
    return "Goedemorgen", "er staat geen werkpost in de agenda"


def _volgend(items, vandaag):
    n = next((i for i in items if i.werk and i.soort in ("post", "wacht") and i.start.date() > vandaag), None)
    if not n or (n.start.date() - vandaag).days > 6:
        return "geniet ervan"
    d = n.start.date()
    wanneer = "morgen" if (d - vandaag).days == 1 else DAGEN[d.weekday()]
    wat = "thuiswerk" if n.kop == "Thuiswerk" else n.kop.lower() if n.soort == "wacht" else f"werken in {n.kop}"
    return f"{wanneer} {wat}, vanaf {uur(n.start)} uur"


def vakjes(items, vandaag: date, aantal=3):
    """Hoogstens drie vakjes: wat vandaag en de komende dagen telt."""
    kand = []
    for v in range(0, 7):
        d = vandaag + timedelta(days=v)
        lab = "Vandaag" if v == 0 else "Morgen" if v == 1 else DAGEN[d.weekday()].capitalize()
        for i in items:
            if i.heledag and v > 0 and not i.begint(d):
                continue
            if not (i.op(d) if i.heledag else i.begint(d)):
                continue
            c = dict(label=lab, kop=i.kop, detail="", rood=False, start=i.start, v=v, heledag=i.heledag)
            if i.werk:
                if i.soort == "wacht" or i.soort == "achterwacht":
                    if v == 0 and i.duur > timedelta(hours=16) and i.soort == "wacht":
                        continue            # staat al in de grote kop
                    c.update(rood=v <= 1, detail=f"vanaf {uur(i.start)} uur")
                    prio = (v if v <= 1 else v + 2) - .5
                elif v == 0:
                    continue                # staat al in de grote kop
                elif i.soort == "post":
                    c["detail"] = ", ".join(x for x in (i.detail, i.uren()) if x)
                    prio = v + .5
                else:
                    c["detail"] = "" if i.heledag else i.uren()
                    prio = v + 1.5
            else:
                laatste = (i.einde - timedelta(seconds=1)).date()
                if i.heledag:
                    c["detail"] = f"nog tot {datum(laatste)}" if laatste > d else "de hele dag"
                    prio = v + (.6 if laatste > d else .2)
                else:
                    c["detail"] = f"om {uur(i.start)} uur"
                    prio = v
            c["prio"] = prio
            kand.append(c)
    kand.sort(key=lambda c: (c["prio"], c["start"]))
    gekozen, rest = kand[:aantal], kand[aantal:]
    meer = sum(1 for c in rest if c["v"] == 0)
    gekozen.sort(key=lambda c: (c["v"], not c["heledag"], c["start"]))
    if meer:
        laatst = [c for c in gekozen if c["v"] == 0]
        if laatst:
            laatst[-1]["detail"] += f", + {meer} meer"
    return gekozen
