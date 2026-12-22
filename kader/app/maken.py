"""Verzamelt alles en bewaart de afbeeldingen."""
from __future__ import annotations
import json, logging, os, random
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import agenda, bronnen, collage, planning
from tekenen import INKT, PUUR, krant_inkt, krantenfoto, met_palet

log = logging.getLogger("kader")


class Maker:
    def __init__(self, opties, ha, data="/data", media="/media"):
        self.o, self.ha, self.data, self.media = opties, ha, Path(data), Path(media)
        self.tz = ZoneInfo(opties.get("tijdzone", "Europe/Brussels"))
        self.pad = self.data / "geheugen.json"
        try: self.g = json.loads(self.pad.read_text("utf-8"))
        except Exception: self.g = {}
        self.meldingen = []

    @staticmethod
    def batterij(volt):
        """Ruwe schatting voor een lithiumcel in rust."""
        punten = [(3.3, 0), (3.6, 10), (3.7, 25), (3.8, 50), (3.95, 75), (4.15, 100)]
        if volt <= 3.3: return 0
        for (a, pa), (b, pb) in zip(punten, punten[1:]):
            if volt <= b: return round(pa + (pb - pa) * (volt - a) / (b - a))
        return 100

    def meld_batterij(self, volt):
        try: self.ha.zet_sensor("sensor.kader_batterij", self.batterij(volt), dict(friendly_name="Kader batterij", device_class="battery",
                                unit_of_measurement="%", spanning=round(volt, 2)))
        except Exception as e: log.warning("batterijstand niet gemeld: %s", e)

    def nu(self): return datetime.now(self.tz)

    def onthoud(self):
        self.g["titels"] = self.g.get("titels", [])[-90:]
        t = self.pad.with_suffix(".tmp"); t.write_text(json.dumps(self.g, ensure_ascii=False), "utf-8"); os.replace(t, self.pad)

    def bewaar(self, naam, q):
        for achter, kl in (("", PUUR), ("_voorbeeld", INKT)):
            t = self.data / f"{naam}{achter}.tmp"
            met_palet(q, kl).save(t, "PNG"); os.replace(t, self.data / f"{naam}{achter}.png")

    def probeer(self, wat, f, anders):
        try: return f()
        except Exception as e:
            log.warning("%s mislukt: %s", wat, e); self.meldingen.append(f"{wat} niet gelukt"); return anders

    def krant(self):
        self.meldingen = []; nu = self.nu(); d = nu.date(); o = self.o
        van = datetime.combine(d, time(), self.tz); tot = van + timedelta(days=8)
        werk = self.probeer("Werkagenda", lambda: self.ha.agenda(o["werkagenda"], van, tot), None)
        deel = self.probeer("Gedeelde agenda", lambda: self.ha.agenda(o["gedeelde_agenda"], van, tot), [])
        feest = self.probeer("Feestdagen", lambda: self.ha.agenda(o["feestdagen"], van, van + timedelta(days=1)), []) if o.get("feestdagen") else []
        verberg = [w.strip().lower() for w in o.get("verberg_woorden", []) if w.strip()]
        items = self.probeer("Agenda lezen", lambda: agenda.lees(werk or [], deel, self.tz, verberg), [])
        rit = {}
        for p in agenda.PLAATSEN:
            try: rit[p] = float(self.ha.get(f"states/{o['rijtijd_prefix']}{p.lower()}")["state"])
            except Exception: pass
        fd = next((f["summary"] for f in feest if "date" in f["start"] and f["start"]["date"] == d.isoformat()), None)
        if werk is None:
            kop, onder = f"Goedemorgen, {agenda.DAGEN[d.weekday()]}", "de werkagenda was niet bereikbaar"
        else:
            kop, onder = agenda.kop(items, d, fd, rit, o.get("naam", "Thomas"))
        uren = self.probeer("Weer", lambda: bronnen.weer_uren(self.ha.dienst("weather", "get_forecasts", {
            "entity_id": o["weer"], "type": "hourly"})[o["weer"]]["forecast"], d, self.tz), [])
        zon = self.probeer("Zon", lambda: self.zon(d), None)
        nieuws = self.probeer("Nieuws", lambda: bronnen.kies_nieuws(self.ha, self.g, nu, o), [])
        s = self.probeer("xkcd", lambda: bronnen.strip_ophalen(self.g), None) if o.get("xkcd", True) else None
        strip = dict(titel=s["titel"], beeld=s["beeld"], onder="xkcd.com, Randall Munroe") if s else None
        foto = None if strip else self.probeer("Foto van de dag", self.foto, None)
        q = krant_inkt(dict(
            titel=o.get("krantentitel", "Mijn krant"), datum=f"{agenda.DAGEN[d.weekday()].capitalize()} {agenda.datum(d)} {d.year}",
            nr=d.timetuple().tm_yday, weekdag=agenda.DAGEN[d.weekday()], dag=d.day, maand=agenda.MAANDEN[d.month - 1],
            kop=kop, onder=onder, weer=uren, spreuk=bronnen.spreuk(d, uren, self.g), zon=zon, strip=strip, foto=foto,
            vakjes=agenda.vakjes(items, d), nieuws=nieuws,
            leeg=bool(self.g.get("volt")) and self.batterij(self.g["volt"]) <= 15))
        self.bewaar("krant", q)
        self.g.setdefault("titels", []).extend(t for _, _, t in nieuws)
        if s: self.g.setdefault("xkcd", []).append(s["nr"])
        self.g["krant"] = nu.isoformat(); self.onthoud()
        log.info("krant klaar%s", f" ({', '.join(self.meldingen)})" if self.meldingen else "")

    def zon(self, d):
        from astral import LocationInfo
        from astral.sun import sun
        c = self.ha.get("config"); l = LocationInfo("", "", str(self.tz), c["latitude"], c["longitude"])
        s = sun(l.observer, date=d, tzinfo=self.tz)
        return tuple(f"{x.hour}.{x.minute:02d}" for x in (s["sunrise"], s["sunset"]))

    def fotos(self): return collage.album(self.media / self.o["fotomap"])

    def foto(self):
        f = collage.kies(self.fotos(), 1, self.g.get("getoond", {}), self.nu())
        if not f: return None
        im = collage.open_foto(f[0]["pad"]); doos, _ = collage.uitsnede(im.width, im.height, 640, 450, collage.gezichten(im))
        return krantenfoto(im.crop([round(v) for v in doos]), (640, 450))

    def kleurproef(self):
        beste = None
        for f in sorted(self.fotos(), key=lambda f: f["wanneer"], reverse=True)[:12]:
            try: im = collage.open_foto(f["pad"]); gez = collage.gezichten(im)
            except Exception as e: log.warning("foto overgeslagen: %s", e); continue
            groot = max((h for *_, h in gez or []), default=0); punt = groot if groot < .45 else .1
            if beste is None or punt > beste[0]: beste = (punt, f, gez)
        if beste is None: return False
        self.bewaar("eigen", collage.kleurproef(collage.open_foto(beste[1]["pad"]), beste[2]))
        self.g["eigen"] = dict(tot=planning.volgende_krant(self.o, self.nu()).isoformat(), ontwerp=None, proef=True); self.onthoud()
        log.info("kleurproef klaar"); return True

    def kies_kleur(self, nr):
        self.g["kleur"] = nr; e = self.g.get("eigen") or {}
        if e.get("proef"): self.g.pop("eigen")
        elif self.zelf.actief(): self.zelf.zet(e["ontwerp"])
        self.onthoud(); self.collage()

    def collage(self):
        alle = self.fotos(); n = max(1, min(6, int(self.o.get("fotos_per_collage", 4))))
        if not alle:
            log.warning("geen foto's gevonden in %s", self.media / self.o["fotomap"]); return False
        teller = self.g.setdefault("getoond", {})
        ids = {f["id"] for f in alle}
        for k in [k for k in teller if k not in ids]: del teller[k]
        # nieuwe foto's beginnen op het laagste getal, zodat ze niet dagenlang alles verdringen
        laag = min(teller.values(), default=0)
        for i in ids: teller.setdefault(i, laag)
        gekozen = collage.kies(alle, min(n, len(alle)), teller, self.nu())
        vel = collage.maak(gekozen)
        if vel is None: return False
        self.bewaar("collage", collage.collage_inkt(vel, self.g.get("kleur", 2)))
        for f in gekozen: teller[f["id"]] += 1
        self.g["collage"] = self.nu().isoformat(); self.onthoud()
        log.info("collage klaar met %d foto's", len(gekozen)); return True
