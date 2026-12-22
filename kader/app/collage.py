"""Kiest foto's, zoekt gezichten en maakt een collage waarop niemand wordt afgesneden."""
from __future__ import annotations
import itertools, json, logging, random
import numpy as np
from datetime import datetime
from pathlib import Path
from PIL import Image, ImageDraw, ImageOps
from tekenen import B, H, INKT, font

log = logging.getLogger("kader")
R = 20                                     # rand en tussenruimte
MODEL = Path(__file__).parent / "model" / "yunet.onnx"


def _kolommen(*kol):
    """Elke kolom is een lijst verhoudingen; geeft vakken (x, y, b, h)."""
    n = len(kol); b = (B - R * (n + 1)) // n; vak = []
    for i, k in enumerate(kol):
        vrij = H - R * (len(k) + 1); y = R
        for j, deel in enumerate(k):
            h = H - R - y if j == len(k) - 1 else round(vrij * deel / sum(k))
            vak.append((R + i * (b + R), y, b, h)); y += h + R
    return vak


def _rijen(*rij):
    vak = []; vrij = H - R * (len(rij) + 1); som = sum(h for h, _ in rij); y = R
    for j, (h, delen) in enumerate(rij):
        hh = H - R - y if j == len(rij) - 1 else round(vrij * h / som)
        vb = B - R * (len(delen) + 1); x = R
        for i, d in enumerate(delen):
            b = B - R - x if i == len(delen) - 1 else round(vb * d / sum(delen))
            vak.append((x, y, b, hh)); x += b + R
        y += hh + R
    return vak


INDELING = {
    1: [_kolommen([1])],
    2: [_kolommen([1, 1]), _kolommen([1], [1])],
    3: [_rijen((5, [1]), (4, [1, 1])), _rijen((4, [1, 1]), (5, [1])), _kolommen([1, 1, 1])],
    4: [_kolommen([87, 68], [68, 87]), _kolommen([68, 87], [87, 68]), _kolommen([1, 1], [1, 1]),
        _rijen((5, [1]), (4, [1, 1]), (5, [1])), _rijen((4, [1, 1]), (3, [1]), (3, [1]))],
    5: [_kolommen([1, 1], [1, 1, 1]), _kolommen([1, 1, 1], [1, 1]), _rijen((3, [1, 1]), (3, [1]), (3, [1, 1]))],
    6: [_kolommen([1, 1, 1], [1, 1, 1]), _kolommen([5, 4, 4], [4, 4, 5])],
}


def open_foto(pad):
    im = Image.open(pad)
    im.draft("RGB", (2400, 2400))
    return ImageOps.exif_transpose(im).convert("RGB")


def gezichten(im):
    """Lijst (x, y, b, h) tussen 0 en 1. Alles gebeurt op de Pi zelf."""
    if not MODEL.exists():
        return None
    import cv2, numpy as np
    k = im.copy(); k.thumbnail((960, 960))
    a = np.asarray(k)[:, :, ::-1].copy()
    det = cv2.FaceDetectorYN.create(str(MODEL), "", (k.width, k.height), .7, .3, 200)
    _, f = det.detect(a)
    if f is None: return []
    return [(float(x) / k.width, float(y) / k.height, float(b) / k.width, float(h) / k.height)
            for x, y, b, h in f[:, :4] if h / k.height > .025]


def uitsnede(bw, bh, vw, vh, gez):
    """Beste uitsnede (l, t, r, b) in pixels en de kost ervan (lager is beter)."""
    v = vw / vh
    if bw / bh > v: ch, cw = bh, bh * v
    else: cw, ch = bw, bw / v
    kost = 1 - (cw * ch) / (bw * bh)
    if gez:
        # ruimte rond elk gezicht: haar boven, kin onder
        gx = [((x - .25 * b) * bw, (y - .45 * h) * bh, (x + 1.25 * b) * bw, (y + 1.3 * h) * bh) for x, y, b, h in gez]
        l, t, r, o = (min(g[0] for g in gx), min(g[1] for g in gx), max(g[2] for g in gx), max(g[3] for g in gx))
        l, t, r, o = max(0, l), max(0, t), min(bw, r), min(bh, o)
        mx, my = (l + r) / 2, (t + o) / 2 + .10 * ch      # gezichten iets boven het midden
    else:
        l = t = r = o = None
        mx, my = bw / 2, bh * (.5 if gez == [] else .46)
    x = min(max(mx - cw / 2, 0), bw - cw); y = min(max(my - ch / 2, 0), bh - ch)
    if gez:
        if o - t <= ch: y = min(max(y, o - ch), t)
        if r - l <= cw: x = min(max(x, r - cw), l)
        for a, b_, c, d in gx:
            a, b_, c, d = max(0, a), max(0, b_), min(bw, c), min(bh, d)
            zicht = max(0, min(c, x + cw) - max(a, x)) * max(0, min(d, y + ch) - max(b_, y))
            kost += 4 * (1 - zicht / max(1, (c - a) * (d - b_)))
    return (x, y, x + cw, y + ch), kost


def binnen(im, d): return max(0, d[0]), max(0, d[1]), min(im.width, d[2]), min(im.height, d[3])


def beste_indeling(fotos):
    """fotos: lijst (b, h, gezichten). Probeert alle indelingen en volgordes."""
    best = None
    for vak in INDELING[len(fotos)]:
        tabel = [[uitsnede(b, h, v[2], v[3], g) for v in vak] for b, h, g in fotos]
        for p in itertools.permutations(range(len(vak))):
            k = sum(tabel[i][j][1] for i, j in enumerate(p)) + .15 * max(tabel[i][j][1] for i, j in enumerate(p))
            if best is None or k < best[0]:
                best = (k, [(vak[j], tabel[i][j][0]) for i, j in enumerate(p)])
    return best[1]


def voorstel(fotos):
    """Alle indelingen, beste eerst, met per foto en vak het middelpunt van de mooiste uitsnede."""
    uit = []
    for vak in INDELING[len(fotos)]:
        tabel = [[uitsnede(b, h, v[2], v[3], g) for v in vak] for b, h, g in fotos]
        k, orde = min((sum(tabel[f][j][1] for j, f in enumerate(p)), p) for p in itertools.permutations(range(len(vak))))
        uit.append((k, dict(vakken=vak, orde=list(orde), midden=[[((d[0] + d[2]) / 2 / b, (d[1] + d[3]) / 2 / h) for d, _ in rij]
                                                                for rij, (b, h, _) in zip(tabel, fotos)])))
    return [u for _, u in sorted(uit, key=lambda x: x[0])]


def schik(delen):
    """Zelf geschikte collage. delen: lijst (foto, vak, cx, cy, zoom); zoom 0 toont de hele foto."""
    vel = Image.new("RGB", (B, H), "white")
    for im, (x, y, b, h), cx, cy, zoom in delen:
        if zoom == 0:
            d = ImageOps.contain(im, (b, h), Image.LANCZOS); x += (b - d.width) // 2; y += (h - d.height) // 2
        else:
            f = min(im.width / b, im.height / h) / zoom; cw, ch = b * f, h * f
            # afronding mag de uitsnede nooit net buiten de foto duwen
            l = max(0, min(cx * im.width - cw / 2, im.width - cw)); t = max(0, min(cy * im.height - ch / 2, im.height - ch))
            d = im.resize((b, h), Image.LANCZOS, box=(l, t, min(im.width, l + cw), min(im.height, t + ch)))
        vel.paste(d, (x, y))
    return vel


def album(map_):
    """Foto's die nu in het album staan, uit index.json van de albumintegratie."""
    map_ = Path(map_)
    try:
        items = json.loads((map_ / "index.json").read_text("utf-8"))["items"]
    except Exception as e:
        log.warning("index.json niet leesbaar: %s", e); return []
    uit = []
    for i in items:
        n = i.get("filename") or ""
        if i.get("media_type") != "image" or "/" in n or n.startswith(".") or not n.lower().endswith((".jpg", ".jpeg", ".png")):
            continue
        if (map_ / n).is_file():
            uit.append(dict(id=i.get("sha256") or n, pad=map_ / n, wanneer=i.get("captured_at") or ""))
    return uit


def kies(fotos, aantal, getoond, nu, rng=random):
    """Lang niet getoonde foto's eerst, recente wat vaker, geen bijna-dubbels (zelfde minuut)."""
    def tijd(s):
        try: return datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError: return None
    gewogen = []
    for f in fotos:
        t = tijd(f["wanneer"]); g = 1.0
        if t is not None and t.tzinfo is not None:
            oud = max(0, (nu - t).days); g = 4.0 if oud <= 14 else 2.0 if oud <= 60 else 1.0
        gewogen.append((getoond.get(f["id"], 0), -(rng.random() ** (1 / g)), f, t))
    gewogen.sort(key=lambda x: (x[0], x[1]))
    uit, tijden = [], []
    for ronde in (0, 1):
        for _, _, f, t in gewogen:
            if len(uit) == aantal: break
            if f in uit: continue
            if ronde == 0 and t and any(x and abs((t - x).total_seconds()) < 60 for x in tijden if (x is None) == (t is None) and x.tzinfo == t.tzinfo): continue
            uit.append(f); tijden.append(t)
    return uit


def maak(fotos, zoek=gezichten):
    open_ = []
    for f in fotos:
        try:
            im = open_foto(f["pad"]); open_.append((im, zoek(im)))
        except Exception as e:
            log.warning("foto overgeslagen (%s): %s", Path(f["pad"]).name, e)
    if not open_: return None
    vel = Image.new("RGB", (B, H), "white")
    for (im, _), ((x, y, b, h), doos) in zip(open_, beste_indeling([(i.width, i.height, g) for i, g in open_])):
        d = im.resize((b, h), Image.LANCZOS, box=binnen(im, doos))
        vel.paste(d, (x, y))
    return vel


# naam: (macht waarin gerasterd wordt, verzadiging, contrast, donkerder)
KLEUREN = {1: ("natuurlijk", 2.2, 1.3, .3, 0), 2: ("levendig", 2.2, 1.6, .6, .1),
           3: ("krachtig", 2.2, 1.8, .8, .2), 4: ("diep", 2.2, 1.7, .6, .45)}


def collage_inkt(vel, kleur=2):
    """Foto's naar de zes inkten. Het oog mengt licht, geen sRGB-getallen; daarom gebeurt het rasteren in
    (bijna) lineair licht. Anders worden middentonen op papier veel te bleek."""
    _, macht, verz, contrast, donker = KLEUREN.get(kleur, KLEUREN[2])
    inkt = np.array(INKT, np.float32) / 255
    zw, wi = float(inkt[0].mean()), float(inkt[1].mean())
    a = np.asarray(vel.convert("RGB"), np.float32) / 255
    e = np.empty(a.shape, np.uint8)
    for y in range(0, a.shape[0], 200):                       # in stroken: spaart geheugen op de Pi
        s = a[y:y + 200]; l = (s @ np.array([.2126, .7152, .0722], np.float32))[..., None]
        d = ((1 - contrast) * l + contrast * l * l * (3 - 2 * l)).clip(0, 1) ** (1 + donker)
        s = (d + (s - l) * verz).clip(0, 1)
        e[y:y + 200] = (zw + s * (wi - zw)) ** macht * 255 + .5
    p = Image.new("P", (1, 1)); k = (inkt ** macht * 255 + .5).astype(int).tolist()
    p.putpalette([v for c in k for v in c] + k[0] * 250)
    q = Image.fromarray(e).quantize(palette=p, dither=Image.Dither.FLOYDSTEINBERG)
    return q.point([i if i < 6 else 0 for i in range(256)])


def kleurproef(im, gez):
    """Vier keer dezelfde foto, elk met een ander kleurrecept en een nummer."""
    vel = Image.new("P", (B, H), 1)
    for nr, (x, y, b, h) in zip((1, 3, 2, 4), INDELING[4][2]):
        doos, _ = uitsnede(im.width, im.height, b, h, gez)
        vel.paste(collage_inkt(im.resize((b, h), Image.LANCZOS, box=binnen(im, doos)), nr), (x, y))
        d = ImageDraw.Draw(vel); d.rectangle((x, y, x + 90, y + 100), fill=1)
        d.fontmode = "1"; d.text((x + 42, y + 48), str(nr), font=font("vet", 84), fill=0, anchor="mm")
    return vel
