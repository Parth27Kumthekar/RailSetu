"""
Reference data for RailSetu.

Timetable: REAL Indian Railways trains and stations from the datameet dataset
(CC0, collected 2016), bundled in data/timetable.json.gz so the demo works offline.
Rebuild it with tools/build_timetable.py. Optionally, live schedules can be fetched
from the RailRadar API (see live.py).

Seat availability and fares are simulated: there is no public source for them.
"""
import gzip
import json
import os

_BASE = os.path.dirname(os.path.abspath(__file__))
_TT = json.load(gzip.open(os.path.join(_BASE, "data", "timetable.json.gz"), "rt", encoding="utf-8"))

TIMETABLE_SOURCE = _TT["source"]

# code -> {"n": name, "s": state}
STATION_INFO = _TT["stations"]
STATIONS = {c: v["n"] for c, v in STATION_INFO.items()}

# each train: {"no", "name", "type", "classes", "stops": [[code, arr, dep, day, km], ...]}
TRAINS = _TT["trains"]
TRAIN_BY_NO = {t["no"]: t for t in TRAINS}

# station code -> list of (train index, stop index)
STATION_INDEX = {}
for ti, t in enumerate(TRAINS):
    for si, s in enumerate(t["stops"]):
        STATION_INDEX.setdefault(s[0], []).append((ti, si))

# popularity = number of trains that actually STOP at the station (not just pass through);
# used to rank search suggestions and to hide goods yards / cabins
POPULARITY = {}
for _t in TRAINS:
    for _i, _s in enumerate(_t["stops"]):
        if _i == 0 or _i == len(_t["stops"]) - 1 or (_s[1] and _s[2] and _s[1] != _s[2]):
            POPULARITY[_s[0]] = POPULARITY.get(_s[0], 0) + 1

CLASS_INFO = {
    "SL": dict(name="Sleeper (SL)", per_km=0.55, res=20, sf=0, ac=False,
               tq=(0.10, 100, 200), coach="S", coaches=8, seats=72,
               berths=["LB", "MB", "UB", "LB", "MB", "UB", "SL", "SU"]),
    "3A": dict(name="AC 3 Tier (3A)", per_km=1.45, res=40, sf=45, ac=True,
               tq=(0.30, 300, 400), coach="B", coaches=4, seats=64,
               berths=["LB", "MB", "UB", "LB", "MB", "UB", "SL", "SU"]),
    "2A": dict(name="AC 2 Tier (2A)", per_km=2.10, res=50, sf=45, ac=True,
               tq=(0.30, 400, 500), coach="A", coaches=2, seats=46,
               berths=["LB", "UB", "LB", "UB", "SL", "SU"]),
    "1A": dict(name="AC First Class (1A)", per_km=3.50, res=60, sf=45, ac=True,
               tq=None, coach="H", coaches=1, seats=24, berths=["LB", "UB"]),
    "2S": dict(name="Second Sitting (2S)", per_km=0.32, res=15, sf=0, ac=False,
               tq=(0.10, 10, 15), coach="D", coaches=6, seats=108, berths=["WS", "MS", "AS"]),
    "CC": dict(name="AC Chair Car (CC)", per_km=1.15, res=40, sf=45, ac=True,
               tq=(0.30, 100, 150), coach="C", coaches=4, seats=78, berths=["WS", "MS", "AS"]),
}
CLASS_ORDER = ["1A", "2A", "3A", "SL", "CC", "2S"]

QUOTAS = {"GN": "General", "TQ": "Tatkal", "LD": "Ladies", "SS": "Senior Citizen"}

# Simulated seats per (class, quota) on each train
QUOTA_POOL = {
    "GN": {"SL": 300, "3A": 150, "2A": 60, "1A": 18, "2S": 400, "CC": 220},
    "TQ": {"SL": 90, "3A": 40, "2A": 14, "1A": 0, "2S": 70, "CC": 30},
    "LD": {"SL": 6, "3A": 4, "2A": 2, "1A": 0, "2S": 10, "CC": 6},
    "SS": {"SL": 8, "3A": 6, "2A": 3, "1A": 2, "2S": 10, "CC": 6},
}


import difflib
import math
import re

# Former / alternative city names -> name used in the timetable
ALIASES = {
    "bengaluru": "bangalore", "bombay": "mumbai", "prayagraj": "allahabad", "gurugram": "gurgaon",
    "baroda": "vadodara", "mysuru": "mysore", "belagavi": "belgaum", "thiruvananthapuram": "trivandrum",
    "madras": "chennai", "poona": "pune", "nasik": "nashik", "kochi": "ernakulam", "cochin": "ernakulam",
    "kalaburagi": "gulbarga", "hubballi": "hubli", "mangaluru": "mangalore", "puducherry": "pondicherry",
    "vizag": "visakhapatnam", "banaras": "varanasi", "kashi": "varanasi", "calcutta": "howrah",
    "kolkata": "howrah", "aurangabad": "sambhajinagar", "cst": "csmt", "vt": "csmt", "shimla": "simla",
}
_REV = {}
for _k, _v in ALIASES.items():
    _REV.setdefault(_v, []).append(_k)


def _norm(s):
    return re.sub(r"[^a-z0-9 ]+", " ", (s or "").lower()).strip()


_NAMES = {c: _norm(n) for c, n in STATIONS.items()}
_WORDS = sorted({w for n in _NAMES.values() for w in n.split() if len(w) > 2})


def _km(a, b):
    lon1, lat1, lon2, lat2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def _xy(c):
    v = STATION_INFO.get(c) or {}
    return (v["x"], v["y"]) if "x" in v else None


# well-served stations shown when the box is empty
POPULAR = [c for c in ("CSMT", "NDLS", "PUNE", "NK", "HWH", "MAS", "SBC", "SC", "ADI", "BCT", "LTT", "JP", "LKO", "BSB")
           if c in STATIONS]


def _entry(c, near=None):
    return {"code": c, "name": STATIONS[c], "state": STATION_INFO[c].get("s", ""), "trains": POPULARITY.get(c, 0),
            "near": near}


def search_stations(q, limit=8):
    """
    Forgiving station search for the From / To boxes:
      1. code or name match (prefix first, busiest station first)
      2. old / new city names (Bengaluru -> Bangalore, Prayagraj -> Allahabad, ...)
      3. other stations in the same city (within ~25 km of the best match)
      4. spelling mistakes ("pnue", "nashk") via close-match search
    """
    q = _norm(q)
    if not q:
        return [_entry(c) for c in POPULAR[:limit]]
    terms = {q}
    for k, v in ALIASES.items():
        if q == k or q.startswith(k + " ") or (len(q) >= 4 and k.startswith(q)):
            terms.add(v + q[len(k):] if q.startswith(k) else v)
    for v, ks in _REV.items():
        if q == v:
            terms.update(ks)

    def rank_of(c, n, t):
        if c.lower() == t:
            return 0
        if n.startswith(t) or any(w.startswith(t) for w in n.split()):
            return 1
        if c.lower().startswith(t):
            return 3
        if len(t) >= 3 and t in n:
            return 4
        return None

    best = {}
    for c, n in _NAMES.items():
        if not POPULARITY.get(c) and c.lower() != q:
            continue                               # no train stops here (goods yard, cabin, ...)
        for t in terms:
            r = rank_of(c, n, t)
            if r is not None and r < best.get(c, 9):
                best[c] = r
    if not best:                                   # 4. spelling mistakes
        for w in difflib.get_close_matches(q.split()[0], _WORDS, n=4, cutoff=0.72):
            for c, n in _NAMES.items():
                if w in n.split() and POPULARITY.get(c):
                    best[c] = min(best.get(c, 9), 5)
        if not best:
            for c in difflib.get_close_matches(q.upper(), [c for c in STATIONS if POPULARITY.get(c)], n=3, cutoff=0.75):
                best[c] = 6
    order = sorted(best, key=lambda c: (best[c], -POPULARITY.get(c, 0)))
    out = [_entry(c) for c in order[:limit]]
    # 3. same-city stations around the best match (Pune -> Shivajinagar, Khadki, Hadapsar ...)
    if out and len(out) < limit:
        top = out[0]["code"]
        p0 = _xy(top)
        if p0:
            have = {e["code"] for e in out}
            near = []
            for c in STATIONS:
                if c in have:
                    continue
                p = _xy(c)
                if p and abs(p[0] - p0[0]) < 0.3 and abs(p[1] - p0[1]) < 0.3:
                    d = _km(p0, p)
                    if d <= 25 and POPULARITY.get(c, 0) >= 3:
                        near.append((-POPULARITY.get(c, 0), d, c))
            for _, d, c in sorted(near)[:limit - len(out)]:
                out.append(_entry(c, near="%d km from %s" % (max(1, round(d)), STATIONS[top])))
    return out
