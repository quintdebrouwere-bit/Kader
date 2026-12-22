"""Zelf een collage schikken: foto's kiezen, verschuiven en op het kader zetten."""
from __future__ import annotations
import io, logging, math, os, secrets, threading
from datetime import datetime
from pathlib import Path
from PIL import Image, ImageOps
import collage, planning

log = logging.getLogger("kader")
MAX_UPLOAD, BEWAAR = 15_000_000, 60
MATEN = {"klein": 360, "groot": 1300}


class Fout(ValueError): pass


class Zelf:
    def __init__(self, m):
        self.m, self.poort, self.gez = m, threading.Semaphore(2), {}
        self.up, self.cache = m.data / "eigen_fotos", m.data / "verkleind"
        self.up.mkdir(exist_ok=True); self.cache.mkdir(exist_ok=True)

    def uploads(self):
        return [dict(id=p.stem, pad=p, wanneer="") for p in sorted(self.up.glob("u*.jpg"), key=lambda p: -p.stat().st_mtime)]

    def fotos(self):
        return self.uploads() + sorted(self.m.fotos(), key=lambda f: f["wanneer"], reverse=True)

    def zoek(self, i):
        f = next((f for f in self.fotos() if f["id"] == i), None) if isinstance(i, str) else None
        if f is None: raise Fout("Die foto is er niet meer. Kies ze opnieuw.")
        return f

    def verkleind(self, i, maat):
        f = self.zoek(i); p = self.cache / f"{maat}-{''.join(c for c in i if c.isalnum())[:64]}.jpg"
        if not p.exists():
            with self.poort:
                im = collage.open_foto(f["pad"]); im.thumbnail((MATEN[maat],) * 2, Image.LANCZOS)
                t = p.with_suffix(f".{secrets.token_hex(3)}.tmp"); im.save(t, "JPEG", quality=84); os.replace(t, p)
        return p.read_bytes()

    def bewaar(self, ruw):
        try:
            im = Image.open(io.BytesIO(ruw))
            if im.width * im.height > 60_000_000: raise Fout("Die foto is te groot.")
            im = ImageOps.exif_transpose(im).convert("RGB")
        except Fout: raise
        except Exception: raise Fout("Dit bestand is geen foto die ik kan lezen.")
        im.thumbnail((2400, 2400), Image.LANCZOS); i = "u" + secrets.token_hex(8)
        t = self.up / f"{i}.tmp"; im.save(t, "JPEG", quality=92); os.replace(t, self.up / f"{i}.jpg")
        for oud in self.uploads()[BEWAAR:]: oud["pad"].unlink(missing_ok=True)
        return i

    def verwijder(self, ids):
        """Enkel foto's die van een gsm toegevoegd zijn; het gedeelde album blijft onaangeroerd."""
        eigen = {f["id"]: f["pad"] for f in self.uploads()}
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids): raise Fout("Kies eerst een foto.")
        if not all(i in eigen or i.startswith("u") for i in ids): raise Fout("Foto's uit het album haal je weg op je iPhone.")
        for i in ids:
            if i in eigen: eigen[i].unlink(missing_ok=True); self.gez.pop(i, None)
        self.ruim_op()

    def ruim_op(self):
        leven = {"".join(c for c in f["id"] if c.isalnum())[:64] for f in self.fotos()}
        for p in self.cache.iterdir():
            if p.stem.split("-")[-1] not in leven: p.unlink(missing_ok=True)

    def lijst(self):
        m = self.m; e = self.actief()
        return dict(fotos=[f["id"] for f in self.fotos()], eigen=[f["id"] for f in self.uploads()], actief=bool(e), gezien=bool(e) and self.gezien(),
                    ontwerp=e["ontwerp"] if e else None, volgende=planning.volgende_beurt(m.o, m.nu()).strftime("%H.%M"))

    def voorstel(self, ids):
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids) or not 1 <= len(ids) <= 6 or len(set(ids)) != len(ids): raise Fout("Kies 1 tot 6 foto's.")
        maten = []
        for i in ids:
            if i not in self.gez:
                f = self.zoek(i)
                with self.poort:
                    im = collage.open_foto(f["pad"]); self.gez[i] = (im.width, im.height, collage.gezichten(im))
            maten.append(self.gez[i])
        return dict(maten=[x[:2] for x in maten], indelingen=collage.voorstel(maten))

    def zet(self, d):
        """d: {vakken: [[x, y, b, h]], delen: [{id, cx, cy, zoom}]} in de volgorde van de vakken."""
        try:
            delen = d["delen"]; vakken = [tuple(int(v) for v in vak) for vak in d["vakken"]]
            if vakken not in collage.INDELING.get(len(delen), []): raise Fout("Onbekende indeling.")
            uit = []
            for x in delen:
                cx, cy, z = (float(x[k]) for k in ("cx", "cy", "zoom"))
                if not all(map(math.isfinite, (cx, cy, z))) or not (z == 0 or 1 <= z <= 6): raise Fout("Ongeldige uitsnede.")
                uit.append(dict(id=str(x["id"]), cx=cx, cy=cy, zoom=z))
        except Fout: raise
        except (KeyError, TypeError, ValueError, OverflowError): raise Fout("Er ging iets mis met de indeling.")
        m = self.m
        vel = collage.schik([(collage.open_foto(self.zoek(x["id"])["pad"]), v, x["cx"], x["cy"], x["zoom"]) for x, v in zip(uit, vakken)])
        m.bewaar("eigen", collage.collage_inkt(vel, m.g.get("kleur", 2)))
        m.g["eigen"] = dict(tot=planning.volgende_krant(m.o, m.nu()).isoformat(), ontwerp=dict(vakken=vakken, delen=uit)); m.onthoud()
        self.ruim_op(); log.info("eigen collage klaar met %d foto's", len(uit))

    def actief(self):
        e = self.m.g.get("eigen")
        if not e or not (self.m.data / "eigen.png").exists(): return None
        return e if self.m.nu() < datetime.fromisoformat(e["tot"]) - planning.SPELING else None

    def teken(self): return f"eigen-{int((self.m.data / 'eigen.png').stat().st_mtime)}"
    def gezien(self): return self.m.g.get("op_kader") == self.teken()
    def stop(self): self.m.g.pop("eigen", None); self.m.onthoud()
