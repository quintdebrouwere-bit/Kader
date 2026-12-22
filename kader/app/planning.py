"""Wat toont het kader wanneer, en hoe lang mag het slapen."""
from datetime import datetime, time, timedelta

SPELING = timedelta(minutes=3)      # het kader mag een paar minuten te vroeg wakker worden


def klok(s):
    u, m = s.split(":"); return time(int(u), int(m))


def momenten(opties, dag, tz):
    r = [(datetime.combine(dag, klok(opties["krant_om"]), tz), "krant")]
    r += [(datetime.combine(dag, klok(t), tz), "collage") for t in opties["collage_om"]]
    return sorted(r)


def nu_te_tonen(opties, nu):
    reeks = momenten(opties, nu.date() - timedelta(days=1), nu.tzinfo) + momenten(opties, nu.date(), nu.tzinfo)
    return [w for t, w in reeks if t - SPELING <= nu][-1]


def slaap(opties, nu):
    reeks = momenten(opties, nu.date(), nu.tzinfo) + momenten(opties, nu.date() + timedelta(days=1), nu.tzinfo)
    volgende = next(t for t, _ in reeks if t > nu + SPELING)
    s = max(60, int(volgende.timestamp() - nu.timestamp()))
    # De klok van een slapende chip loopt een paar procent fout. Bij lang slapen meldt het kader zich
    # daarom iets eerder en slaapt het de korte rest opnieuw, zonder het scherm te verversen.
    return int(s * .94) if s > 7200 else s


def beurt(opties, nu):
    """Begin van het lopende tijdvak, als herkenningsteken."""
    reeks = momenten(opties, nu.date() - timedelta(days=1), nu.tzinfo) + momenten(opties, nu.date(), nu.tzinfo)
    return [t for t, _ in reeks if t - SPELING <= nu][-1].isoformat()


def volgende_krant(opties, nu):
    reeks = momenten(opties, nu.date(), nu.tzinfo) + momenten(opties, nu.date() + timedelta(days=1), nu.tzinfo)
    return next(t for t, w in reeks if w == "krant" and t > nu + SPELING)


def volgende_beurt(opties, nu):
    reeks = momenten(opties, nu.date(), nu.tzinfo) + momenten(opties, nu.date() + timedelta(days=1), nu.tzinfo)
    return next(t for t, _ in reeks if t > nu + SPELING)
