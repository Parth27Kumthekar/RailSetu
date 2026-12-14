"""
Optional LIVE train schedules from the RailRadar API (https://railradar.in/docs).

* Off by default. Switch it on from the admin dashboard and paste your API key
  (free plan: 100 requests/month, no card needed: https://railradar.in/signup?redirect=/developers).
* Only real passenger searches from the booking website use it. Load-test traffic never
  calls the API, and each route + date is cached for 6 hours, so a demo uses only a few requests.
* If the API is unreachable, slow or out of quota, the search silently falls back to the
  bundled offline timetable and the response says so.
* Called OUTSIDE the engine lock, so a slow API can never freeze the server.
"""
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from data import TRAIN_BY_NO

BASE_URL = os.environ.get("RAILRADAR_URL", "https://api.railradar.in/v1")   # override only for testing
CACHE_TTL = 6 * 3600
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
_CONF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "live_config.json")


def guess_classes(name, typ):
    s = (name + " " + typ).lower()
    if "vande" in s or "tejas" in s or ("shatabdi" in s and "jan" not in s):
        return ["CC"]
    if "jan shatabdi" in s or "intercity" in s or "inter city" in s:
        return ["CC", "2S"]
    if "rajdhani" in s:
        return ["1A", "2A", "3A"]
    if "garib" in s:
        return ["3A"]
    if "duronto" in s:
        return ["1A", "2A", "3A", "SL"]
    return ["2A", "3A", "SL"]


class LiveSchedules:
    def __init__(self):
        self.lock = threading.Lock()
        self.mode = "offline"
        self.key = os.environ.get("RAILRADAR_KEY", "")
        self.cache = {}
        self.calls = 0
        self.last_ok = None
        self.last_error = None
        try:
            with open(_CONF) as f:
                c = json.load(f)
            self.mode = c.get("mode", "offline")
            self.key = self.key or c.get("key", "")
        except Exception:
            pass

    def configure(self, mode=None, key=None):
        with self.lock:
            if mode in ("offline", "live"):
                self.mode = mode
            if key is not None:
                self.key = key.strip()
            self.last_error = None
            try:
                with open(_CONF, "w") as f:
                    json.dump({"mode": self.mode, "key": self.key}, f)
            except Exception:
                pass

    def status(self):
        with self.lock:
            return {"mode": self.mode, "has_key": bool(self.key), "calls": self.calls,
                    "cached_routes": len(self.cache), "last_ok": self.last_ok, "last_error": self.last_error}

    def active(self):
        return self.mode == "live" and bool(self.key)

    def between(self, frm, to, date):
        """Returns (trips, note). trips is None when the offline timetable should be used."""
        if not self.active():
            return None, None
        k = (frm, to, date)
        with self.lock:
            hit = self.cache.get(k)
            if hit and time.time() - hit[0] < CACHE_TTL:
                return hit[1], "live (cached)"
        url = "%s/trains/between/%s/%s?%s" % (BASE_URL, urllib.parse.quote(frm), urllib.parse.quote(to),
                                               urllib.parse.urlencode({"date": date}))
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + self.key,
                                                   "Accept": "application/json", "User-Agent": "RailSetu-demo/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=6) as r:
                body = json.loads(r.read().decode("utf-8"))
            if not body.get("success"):
                raise ValueError((body.get("error") or {}).get("message") or "API returned an error")
            trips = [self._trip(it) for it in (body.get("data") or {}).get("trains") or []]
            trips = [t for t in trips if t]
            with self.lock:
                self.calls += 1
                self.cache[k] = (time.time(), trips)
                self.last_ok = time.strftime("%H:%M:%S")
            return trips, "live"
        except urllib.error.HTTPError as e:
            msg = "HTTP %d%s" % (e.code, " (check API key)" if e.code in (401, 403) else " (quota used up)" if e.code == 429 else "")
        except Exception as e:
            msg = str(e)[:120] or e.__class__.__name__
        with self.lock:
            self.calls += 1
            self.last_error = "%s at %s" % (msg, time.strftime("%H:%M:%S"))
        return None, "offline (live unavailable)"

    @staticmethod
    def _trip(it):
        try:
            tr, f, t = it["train"], it["from"], it["to"]
            no = str(tr["number"])
            known = TRAIN_BY_NO.get(no)
            name = tr.get("name") or (known or {}).get("name") or no
            classes = known["classes"] if known else guess_classes(name, tr.get("type") or "")
            days = [str(d).lower()[:3] for d in (tr.get("runDays") or [])]
            dur = int(it.get("duration") or 0)
            return {"no": no, "name": name, "classes": classes, "from": f["code"], "to": t["code"],
                    "dep": f.get("departure") or "--:--", "arr": t.get("arrival") or "--:--",
                    "dur_min": dur, "distance": int(round(float(it.get("distance") or 0))),
                    "runs": [d in days for d in DAYS] if days else None}
        except Exception:
            return None


live = LiveSchedules()
