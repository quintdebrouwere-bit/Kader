"""Praat met Home Assistant via de Supervisor. Leest alleen; de enige actie is Gemini vragen om nummers."""
import os
import requests


class HA:
    def __init__(self, basis="http://supervisor/core/api", token=None):
        self.b, self.s = basis, requests.Session()
        self.s.headers["Authorization"] = f"Bearer {token or os.environ.get('SUPERVISOR_TOKEN', '')}"

    def get(self, pad, **p):
        r = self.s.get(f"{self.b}/{pad}", params=p, timeout=30); r.raise_for_status(); return r.json()

    def agenda(self, entiteit, start, einde):
        return self.get(f"calendars/{entiteit}", start=start.isoformat(), end=einde.isoformat())

    def dienst(self, domein, dienst, data):
        r = self.s.post(f"{self.b}/services/{domein}/{dienst}?return_response", json=data, timeout=120)
        r.raise_for_status()
        return r.json()["service_response"]
