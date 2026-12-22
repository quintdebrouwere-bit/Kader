import hmac, html, json, logging, secrets, threading, time
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
import planning
from ha import HA
from maken import Maker
from zelf import MAX_UPLOAD, Fout, Zelf

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("kader")
SCHIK = Path(__file__).parent / "schik.html"
INGRESS = {"172.30.32.2", "127.0.0.1"}


def sleutel(opties, data):
    if opties.get("sleutel"): return opties["sleutel"]
    p = Path(data) / "sleutel"
    if not p.exists(): p.write_text(secrets.token_urlsafe(18)); p.chmod(0o600)
    return p.read_text().strip()


class Werk:
    """Een taak tegelijk; de planner en de knoppen gebruiken dezelfde rij."""
    def __init__(self, m): self.m, self.slot, self.bezig = m, threading.Lock(), None; m.zelf = Zelf(m)

    def doe(self, wat, *wie):
        with self.slot:
            self.bezig = wat
            try: getattr(self.m, wat)(*wie)
            except Exception: log.exception("%s maken mislukt", wat)
            finally: self.bezig = None

    def start(self, wat, *wie):
        if self.bezig: return False
        threading.Thread(target=self.doe, args=(wat, *wie), daemon=True).start(); return True


def planner(w):
    m, gedaan = w.m, set()
    for wat in ("krant", "collage"):
        if not (m.data / f"{wat}.png").exists(): w.doe(wat)
    begin = m.nu()
    while True:
        nu = m.nu()
        for t, wat in planning.momenten(m.o, nu.date(), nu.tzinfo):
            klaar = t - timedelta(minutes=25 if wat == "krant" else 15)      # ruim op tijd, ook als Gemini hapert
            if klaar <= nu < t + timedelta(hours=1) and klaar > begin and (t, wat) not in gedaan:
                gedaan.add((t, wat)); w.doe(wat)
        time.sleep(20)


def te_tonen(m):
    """Naam van het bestand dat nu op het kader hoort."""
    if m.zelf.actief(): return "eigen"
    nu = m.nu(); wat = planning.nu_te_tonen(m.o, nu)
    if m.g.get("handmatig") == planning.beurt(m.o, nu): wat = "collage"       # iemand drukte op de knop
    # een krant van gisteren is erger dan een collage
    if wat == "krant" and (m.g.get("krant") or "")[:10] != nu.date().isoformat() and (m.data / "collage.png").exists(): wat = "collage"
    if not (m.data / f"{wat}.png").exists(): wat = "krant" if wat == "collage" else "collage"
    return wat


def stand(m, w, vraag):
    """Antwoord aan het kader: <herkenningsteken> <seconden slapen>. Nul seconden = wakker blijven voor onderhoud."""
    try:
        volt = float(vraag.get("v", ["0"])[0])
        if 2.5 < volt < 5:
            m.g["volt"] = round(volt, 2); m.g["gezien"] = m.nu().isoformat(); m.onthoud()
            m.meld_batterij(volt)
    except ValueError: pass
    # een zelfgemaakte collage die nog niet op het scherm stond gaat voor; daarna geeft de knop een nieuwe gewone
    if vraag.get("knop") == ["1"] and not (m.zelf.actief() and not m.zelf.gezien()):
        m.zelf.stop(); w.doe("collage"); m.g["handmatig"] = planning.beurt(m.o, m.nu()); m.onthoud()
    wat = te_tonen(m); p = m.data / f"{wat}.png"
    teken = f"{wat}-{int(p.stat().st_mtime)}" if p.exists() else "niets"
    slaap = planning.slaap(m.o, m.nu())
    if m.g.get("op_kader") != teken: m.g["op_kader"] = teken; m.onthoud()
    if m.g.pop("wakker", None): m.onthoud(); slaap = 0
    return f"{teken} {slaap}"


def server(w, key, poort, ingress):
    m = w.m

    class V(BaseHTTPRequestHandler):
        def log_message(self, *a): pass      # adres bevat de sleutel: nooit loggen
        def json(self, d, code=200): self.stuur(code, "application/json", json.dumps(d))
        def stuur(self, code, soort, body, bewaar="no-store"):
            b = body if isinstance(body, bytes) else body.encode()
            self.send_response(code); self.send_header("Content-Type", soort); self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", bewaar); self.send_header("X-Content-Type-Options", "nosniff"); self.end_headers()
            if self.command != "HEAD": self.wfile.write(b)

        def bestand(self, naam):
            p = m.data / naam
            self.stuur(200, "image/png", p.read_bytes()) if p.is_file() else self.stuur(404, "text/plain", "nog niet klaar")

        def do_GET(self):
            pad = urlparse(self.path).path
            if ingress:
                if self.client_address[0] not in INGRESS: return self.stuur(403, "text/plain", "nee")
                deel = pad.strip("/").split("/")
                try:
                    if pad == "/": return self.stuur(200, "text/html; charset=utf-8", SCHIK.read_bytes())
                    if pad == "/fotos.json": return self.json(m.zelf.lijst())
                    if len(deel) == 2 and deel[0] in ("klein", "groot"): return self.stuur(200, "image/jpeg", m.zelf.verkleind(deel[1], deel[0]), "private, max-age=86400")
                except Fout as e: return self.stuur(404, "text/plain; charset=utf-8", str(e))
                except Exception: log.exception("pagina"); return self.stuur(500, "text/plain", "mislukt")
                if pad.strip("/") in ("krant.png", "collage.png", "eigen.png"): return self.bestand(pad.strip("/").replace(".png", "_voorbeeld.png"))
                if pad == "/beheer": return self.stuur(200, "text/html; charset=utf-8", pagina(m, w, key))
                return self.stuur(404, "text/plain", "niet gevonden")
            deel = pad.strip("/").split("/")
            if len(deel) != 2 or not hmac.compare_digest(deel[0].encode(), key.encode()): return self.stuur(404, "text/plain", "niet gevonden")
            if deel[1] == "stand": return self.stuur(200, "text/plain", stand(m, w, parse_qs(urlparse(self.path).query)))
            if deel[1] == "kader.png": return self.bestand(te_tonen(m) + ".png")
            self.stuur(404, "text/plain", "niet gevonden")
        do_HEAD = do_GET

        def do_POST(self):
            if not ingress or self.client_address[0] not in INGRESS: return self.stuur(403, "text/plain", "nee")
            pad = urlparse(self.path).path
            if pad in ("/upload", "/voorstel", "/eigen", "/stop", "/verwijder"): return self.zelf(pad)
            wat = parse_qs(urlparse(self.path).query).get("wat", [""])[0]
            if wat == "wakker": m.g["wakker"] = True; m.onthoud()
            elif wat in ("krant", "collage", "kleurproef"): w.start(wat)
            elif wat in ("kleur1", "kleur2", "kleur3", "kleur4"): w.start("kies_kleur", int(wat[-1]))
            else: return self.stuur(400, "text/plain", "onbekend")
            self.send_response(303); self.send_header("Location", "./beheer"); self.send_header("Content-Length", "0"); self.end_headers()

        def zelf(self, pad):
            try:
                n = int(self.headers.get("Content-Length") or -1)
                if not 0 <= n <= (MAX_UPLOAD if pad == "/upload" else 20_000):
                    self.close_connection = True; raise Fout("Die foto is te groot.")
                ruw = self.rfile.read(n)
                if pad == "/upload": return self.json(dict(id=m.zelf.bewaar(ruw)))
                if pad == "/stop": m.zelf.stop(); return self.json({})
                d = json.loads(ruw)
                if not isinstance(d, dict): raise Fout("Ongeldige vraag.")
                if pad == "/verwijder": m.zelf.verwijder(d.get("ids")); return self.json(m.zelf.lijst())
                if pad == "/voorstel": return self.json(m.zelf.voorstel(d.get("ids")))
                with w.slot: m.zelf.zet(d)
                self.json(m.zelf.lijst())
            except (Fout, json.JSONDecodeError, UnicodeDecodeError) as e: self.json(dict(fout=str(e) if isinstance(e, Fout) else "Ongeldige vraag."), 400)
            except Exception: log.exception("eigen collage"); self.json(dict(fout="Er ging iets mis. Probeer het nog eens."), 500)

    ThreadingHTTPServer(("0.0.0.0", poort), V).serve_forever()


def pagina(m, w, key):
    v = int(time.time())
    def deel(wat, titel):
        t = (m.g.get(wat) or "")[:16].replace("T", " om ")
        beeld = f"<img src='{wat}.png?{v}' alt='{titel}'>" if (m.data / f"{wat}_voorbeeld.png").exists() else "<p>Nog niet gemaakt.</p>"
        return f"<section><h2>{titel}</h2><p>{t or '&nbsp;'}</p>{beeld}<form method=post action='maak?wat={wat}'><button>Maak opnieuw</button></form></section>"
    from collage import MODEL
    stand = [f"{len(m.fotos())} foto's in het album", "gezichtsherkenning " + ("actief" if MODEL.exists() else "niet beschikbaar"),
             f"nu aan de beurt: {te_tonen(m)}"]
    if m.g.get("volt"): stand.append(f"batterij {m.batterij(m.g['volt'])}%, kader laatst gezien {m.g['gezien'][:16].replace('T', ' om ')}")
    if m.g.get("wakker"): stand.append("het kader blijft bij de volgende controle een half uur wakker")
    stand += m.meldingen
    from collage import KLEUREN
    kleur = "".join(f"<form method=post action='maak?wat=kleur{n}' style='display:inline-block;margin-right:8px'><button{' style=background:#24594e' if n == m.g.get('kleur', 2) else ''}>{n} {k[0]}</button></form>" for n, k in KLEUREN.items())
    ververs = "<meta http-equiv=refresh content=5>" if w.bezig else ""
    return f"""<!doctype html><html lang=nl><meta charset=utf-8><meta name=viewport content='width=device-width'>{ververs}<title>Kader</title>
<style>body{{font:16px/1.5 system-ui;margin:0;padding:16px;background:#f3f1ec;color:#222}}main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:24px;max-width:1100px;margin:auto}}img{{width:100%;border:10px solid #fff;box-shadow:0 2px 14px #0003;box-sizing:border-box}}h2{{margin:0}}p{{margin:4px 0 10px}}button{{font:inherit;padding:10px 18px;margin-top:12px;border:0;border-radius:8px;background:#222;color:#fff}}code{{word-break:break-all}}footer{{max-width:1100px;margin:24px auto}}</style>
<p style='max-width:1100px;margin:0 auto 16px'><a href='./'>Terug naar zelf een collage maken</a></p><main>{deel('krant','Krant')}{deel('collage','Collage')}</main>
<footer><p>{f'Even bezig…' if w.bezig else html.escape(' · '.join(stand))}</p><h2>Kleuren van de foto's</h2><p>De kleurproef toont vier versies van dezelfde foto op het kader. Druk daarna op een knop van het kader en kies hier het mooiste nummer.</p><form method=post action='maak?wat=kleurproef'><button>Maak een kleurproef</button></form>{kleur}<h2 style='margin-top:24px'>Onderhoud</h2><form method=post action='maak?wat=wakker'><button>Kader wakker houden voor onderhoud</button></form><details><summary>Adres voor het kader</summary><p>Hou dit geheim: wie het kent en op jullie wifi zit, ziet de foto's.</p><code>http://[adres van de Pi]:8321/{html.escape(key)}/kader.png</code></details></footer></html>"""


if __name__ == "__main__":
    opties = json.loads(Path("/data/options.json").read_text("utf-8"))
    m = Maker(opties, HA()); w = Werk(m); key = sleutel(opties, m.data)
    threading.Thread(target=planner, args=(w,), daemon=True).start()
    threading.Thread(target=server, args=(w, key, 8099, True), daemon=True).start()
    server(w, key, 8321, False)
