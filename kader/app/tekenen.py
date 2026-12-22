"""Tekent de krant met Pillow: geen browser nodig op de Pi."""
from __future__ import annotations
from functools import lru_cache
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps, ImageFilter

B, H = 1200, 1600
MAP = Path(__file__).parent / "fonts"
ROOD = (178, 19, 24)
ZW = (0, 0, 0)
# Hoe de zes inkten er in het echt uitzien (voor omzetten en voorbeeld) en wat het scherm verwacht.
INKT = [(25, 30, 33), (232, 232, 232), (178, 19, 24), (18, 95, 34), (33, 87, 186), (239, 222, 68)]
PUUR = [(0, 0, 0), (255, 255, 255), (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]


def _palet(kl):
    p = Image.new("P", (1, 1))
    p.putpalette([v for c in kl for v in c] + list(kl[0]) * (256 - len(kl)))
    return p


def naar_inkt(im, rasteren):
    q = im.convert("RGB").quantize(palette=_palet(INKT), dither=Image.Dither.FLOYDSTEINBERG if rasteren else Image.Dither.NONE)
    # vulkleuren 6..255 zijn zwart; breng alles terug tot 0..5
    return q.point([i if i < 6 else 0 for i in range(256)])


def met_palet(q, kl):
    u = Image.frombytes("P", q.size, q.tobytes())
    u.putpalette([v for c in kl for v in c])
    return u


@lru_cache(256)
def font(naam, maat):
    return ImageFont.truetype(str(MAP / f"{naam}.woff"), maat)


def breedte(t, f):
    return f.getlength(t)


def breek(t, f, maxb):
    regels, nu = [], ""
    for w in t.split():
        proef = f"{nu} {w}".strip()
        if nu and breedte(proef, f) > maxb:
            regels.append(nu); nu = w
        else:
            nu = proef
    return regels + [nu] if nu else regels


def evenwicht(t, f, maxb):
    """Zelfde aantal regels, maar zo gelijk mogelijk van lengte."""
    n = len(breek(t, f, maxb))
    lo, hi = maxb * .4, maxb
    while hi - lo > 4:
        m = (lo + hi) / 2
        r = breek(t, f, m)
        if len(r) <= n and all(breedte(x, f) <= maxb for x in r): hi = m
        else: lo = m
    return breek(t, f, hi)


def kort(t, f, maxb):
    if breedte(t, f) <= maxb: return t
    while t and breedte(t.rstrip(" ,.") + "…", f) > maxb: t = t[:-1]
    return t.rstrip(" ,.") + "…"


class Vel:
    def __init__(self):
        self.im = Image.new("RGB", (B, H), "white"); self.d = ImageDraw.Draw(self.im)

    def lijn(self, y, dik=3, x0=44, x1=1156, k=ZW):
        self.d.rectangle([x0, y, x1 - 1, y + dik - 1], fill=k)

    def staand(self, x, y0, y1, dik=2):
        self.d.rectangle([x, y0, x + dik - 1, y1], fill=ZW)

    def regel(self, x, y, t, naam, maat, maxb=None, anker="ms", k=ZW, min_maat=None):
        """y is de basislijn. Verkleint de letter tot het past, kort daarna pas in."""
        f = font(naam, maat)
        if maxb:
            while breedte(t, f) > maxb and maat > (min_maat or maat * .6):
                maat -= 1; f = font(naam, maat)
            t = kort(t, f, maxb)
        self.d.text((x, y), t, font=f, fill=k, anchor=anker)
        return maat

    def blok(self, x, y0, y1, t, naam, maat, maxb, min_maat, inter=1.12, k=ZW, midden=True):
        """Gecentreerde tekst in een vak; verkleint tot alles past."""
        while True:
            f = font(naam, maat); r = evenwicht(t, f, maxb); h = maat * inter
            if (len(r) * h <= y1 - y0 and all(breedte(x_, f) <= maxb for x_ in r)) or maat <= min_maat: break
            maat -= 1
        n = max(1, int((y1 - y0) // h))
        if len(r) > n: r = r[:n - 1] + [kort(" ".join(r[n - 1:]), f, maxb)]
        y = y0 + ((y1 - y0 - len(r) * h) / 2 if midden else 0) + maat * .92
        for t_ in r:
            self.d.text((x, y), kort(t_, f, maxb), font=f, fill=k, anchor="ms"); y += h


def krant(g) -> Image.Image:
    """g: gegevens (zie maken.py). Geeft een RGB-beeld van 1200 x 1600."""
    v = Vel(); m = B // 2
    v.regel(m, 143, g["titel"], "titel", 128, 1112)
    v.lijn(174, 8)
    v.d.text((49, 217), "Batterij laden" if g.get("leeg") else "Ochtendeditie", font=font("vet", 30), fill=ROOD if g.get("leeg") else ZW, anchor="ls")
    v.regel(m, 217, g["datum"], "vet", 30, 560)
    v.d.text((1151, 217), f"Nr. {g['nr']}", font=font("vet", 30), fill=ZW, anchor="rs")
    v.lijn(236)
    v.regel(m, 345, g["kop"], "kop", 106, 1100)
    v.regel(m, 395, g["onder"], "cursief", 42, 1100)
    v.lijn(423)
    # weer
    n = len(g["weer"])
    for i, w in enumerate(g["weer"]):
        b = 1112 / n; x = 44 + b * (i + .5); k = ROOD if w["vorst"] else ZW
        v.regel(x, 458, w["uur"], "tekst", 30)
        v.regel(x, 500, f"{w['temp']}°", "vet", 42, k=k)
        v.regel(x, 537, w["tekst"], "tekst", 30, b - 16, min_maat=22)
        if i: v.staand(round(44 + b * i), 434, 545)
    if not n:
        v.regel(m, 502, "Het weer kon vanochtend niet worden opgehaald", "cursief", 34, 1080)
    v.lijn(555)
    # kalenderblad
    kx = 187; b0, b1 = 44, 330
    v.regel(kx, 604, g["weekdag"], "vet", 36)
    v.regel(kx, 748, str(g["dag"]), "titel", 158)
    v.regel(kx, 797, g["maand"], "vet", 36)
    v.lijn(822, 2, b0, b1)
    v.regel(kx, 862, "Weerspreuk", "kop", 34)
    v.blok(kx, 874, 992, g["spreuk"], "cursief", 37, 284, 23)
    v.lijn(1002, 2, b0, b1)
    if g.get("zon"):
        v.regel(kx, 1036, f"Zon op {g['zon'][0]} u", "tekst", 30, 284)
        v.regel(kx, 1071, f"Zon onder {g['zon'][1]} u", "tekst", 30, 284)
    v.staand(348, 576, 1078)
    # strip of foto
    x0, x1, mx = 370, 1156, 763
    s = g.get("strip")
    if s:
        v.regel(mx, 610, s["titel"], "kop", 38, 780); v.lijn(626, 2, x0, x1)
        im = s["beeld"]; f = min(784 / im.width, 398 / im.height)
        im = im.resize((round(im.width * f), round(im.height * f)), Image.LANCZOS)
        y = 640 + (400 - im.height) // 2
        # scherpe zwarte lijnen, grijze vlakken als puntjes
        v.im.paste(ImageOps.autocontrast(im, cutoff=0), (mx - im.width // 2, y))
        v.regel(mx, 1070, s["onder"], "cursief", 28, 780)
    elif g.get("foto") is not None:
        v.im.paste(g["foto"].convert("RGB"), (mx - g["foto"].width // 2, 582))
        v.regel(mx, 1072, "Foto van de dag", "cursief", 30)
    else:
        v.blok(mx, 600, 1060, "Vandaag geen strip", "cursief", 40, 600, 30)
    v.lijn(1088)
    # agenda
    vak = g["vakjes"]
    for i, c in enumerate(vak):
        b = 1112 / len(vak); x = 44 + b * (i + .5); k = ROOD if c["rood"] else ZW
        v.regel(x, 1146, c["label"], "kop", 32, k=k)
        if c["detail"]:
            v.blok(x, 1156, 1218, c["kop"], "vet", 43, b - 24, 26, 1.0, k=k)
            v.regel(x, 1250, c["detail"], "tekst", 33, b - 24, k=k, min_maat=24)
        else:
            v.blok(x, 1158, 1250, c["kop"], "vet", 43, b - 24, 28, 1.0, k=k)
        if i: v.staand(round(44 + b * i), 1100, 1272)
    if not vak:
        v.regel(m, 1196, "Geen afspraken in de komende dagen", "cursief", 40, 1080)
    v.lijn(1284, 8)
    # nieuws
    N = g["nieuws"]
    for i, (rub, bron, titel) in enumerate(N):
        b = 1112 / len(N); x = 44 + b * (i + .5)
        v.regel(x, 1332, rub, "kop", 34); v.lijn(1344, 2, round(x - b / 2 + (20 if i else 0)), round(x + b / 2 - (20 if i < len(N) - 1 else 0)))
        v.blok(x, 1352, 1530, titel, "vet", 34, b - 40, 25, 1.08, midden=False)
        v.regel(x, 1560, bron, "cursief", 28)
        if i: v.staand(round(44 + b * i), 1302, 1566)
    if not N:
        v.regel(m, 1440, "Vanochtend geen nieuws", "cursief", 40, 1080)
    return v.im


def krant_inkt(g):
    beeld = krant(g)
    # de krant kent enkel zwart, wit en rood: zo krijgen letters geen gekleurde randjes
    r, gr, _ = beeld.split()
    zwart = gr.point([0 if i < 140 else 1 for i in range(256)])
    rood = ImageChops.subtract(r, gr).point([255 if i > 70 else 0 for i in range(256)])
    q = zwart.copy(); q.paste(2, (0, 0, B, H), rood)
    s = g.get("strip")
    if s is not None:      # grijstinten in de strip als puntjes, zuiver zwart-wit
        vak = (366, 636, 1160, 1044)
        z = beeld.crop(vak).convert("L").point([0 if i < 70 else 255 if i > 185 else i for i in range(256)]).convert("1")
        q.paste(z.convert("L").point([0 if i < 128 else 1 for i in range(256)]), vak[:2])
    return q


def krantenfoto(im, maat=(700, 450)):
    im = ImageOps.autocontrast(im.convert("L").resize(maat, Image.LANCZOS), cutoff=1).point([round(255 * (i / 255) ** .8) for i in range(256)])
    im = im.filter(ImageFilter.UnsharpMask(30, 50, 0)).filter(ImageFilter.UnsharpMask(2, 110, 2))
    return im.convert("1").convert("L")
