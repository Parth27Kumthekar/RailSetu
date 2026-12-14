"""
Builds data/timetable.json.gz from the datameet Indian Railways dataset (CC0, collected 2016).

  git clone --depth 1 https://github.com/datameet/railways.git /tmp/dmr
  python3 tools/build_timetable.py /tmp/dmr

Keeps only trains that have reservable classes (what a booking site sells), orders each
train's stops by running day and time, and estimates the distance of every stop from the
station coordinates, scaled so the last stop matches the train's published distance.
"""
import gzip, json, math, os, sys
from collections import defaultdict

src = sys.argv[1] if len(sys.argv) > 1 else "/tmp/dmr"
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "timetable.json.gz")

stations_raw = json.load(open(os.path.join(src, "stations.json")))["features"]
trains_raw = json.load(open(os.path.join(src, "trains.json")))["features"]
sched_raw = json.load(open(os.path.join(src, "schedules.json")))

def title(s):
    small = {"JN": "Jn", "JN.": "Jn", "RD": "Road", "CANTT": "Cantt", "TERM": "Terminus", "T": "T"}
    words = []
    for w in str(s or "").replace("  ", " ").split(" "):
        if not w:
            continue
        words.append(small.get(w.upper(), w if (len(w) <= 3 and w.isupper() and w not in ("NEW", "OLD", "BAD")) else w.capitalize()))
    return " ".join(words)

# station codes / names that changed after 2016
RENAME = {"CSTM": "CSMT"}
NAME_FIX = {"CSMT": "Mumbai CSMT", "NK": "Nashik Road", "DR": "Dadar", "MMR": "Manmad Jn", "PUNE": "Pune Jn"}

coords, st_info = {}, {}
for f in stations_raw:
    p = f["properties"]
    code = RENAME.get(p.get("code"), p.get("code"))
    if not code:
        continue
    st_info[code] = {"n": title(p.get("name")), "s": p.get("state") or ""}
    g = f.get("geometry")
    if g and g.get("coordinates"):
        coords[code] = g["coordinates"]

def hav(a, b):
    lon1, lat1, lon2, lat2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))

KEEP_CAPS = {"SF", "AC", "LTT", "CSMT", "EXP", "DEMU", "MEMU", "DMU", "MAIL", "II", "III"}
def tidy_train(name):
    out = []
    for w in (name or "").split(" "):
        core = w.strip("()-,")
        if core == "CST":
            w = w.replace("CST", "CSMT")
        elif core.isupper() and len(core) > 3 and core not in KEEP_CAPS:
            w = w.replace(core, core.capitalize())
        elif core == "EXP":
            w = w.replace("EXP", "Exp")
        out.append(w)
    return " ".join(out).replace("MumbaiCST", "Mumbai CSMT")

def mins(t):
    if not t or t == "None":
        return None
    h, m = t.split(":")[:2]
    return int(h) * 60 + int(m)

by_train = defaultdict(list)
for r in sched_raw:
    by_train[r["train_number"]].append(r)

trains = []
used = set()
for f in trains_raw:
    p = f["properties"]
    cls = []
    if p.get("first_ac"): cls.append("1A")
    if p.get("second_ac"): cls.append("2A")
    if p.get("third_ac"): cls.append("3A")
    if p.get("sleeper"): cls.append("SL")
    if p.get("chair_car"):
        cls.append("CC")
        if not p.get("sleeper"):
            cls.append("2S")            # day trains with chair car also carry second sitting
    if not cls:
        continue                       # unreserved local / passenger services
    rows = by_train.get(p["number"])
    if not rows or len(rows) < 2:
        continue

    def key(r):
        t = mins(r["departure"]) if mins(r["departure"]) is not None else mins(r["arrival"])
        return (int(r.get("day") or 1), t if t is not None else 0)
    rows.sort(key=key)

    stops, seen = [], set()
    for r in rows:
        c = RENAME.get(r["station_code"], r["station_code"])
        if not c or c in seen:
            continue
        seen.add(c)
        arr, dep = mins(r["arrival"]), mins(r["departure"])
        stops.append([c, None if arr is None else "%02d:%02d" % divmod(arr, 60),
                      None if dep is None else "%02d:%02d" % divmod(dep, 60), int(r.get("day") or 1)])
        if c not in st_info:
            st_info[c] = {"n": title(r.get("station_name")), "s": ""}
    if len(stops) < 2:
        continue
    stops[0][1] = None
    stops[-1][2] = None

    # distance of each stop: straight-line legs between stops whose coordinates are known,
    # stops without coordinates interpolated by position, then scaled to the published total
    # absolute minutes at each stop (for a plausibility check of the coordinates)
    tabs, lastt = [], None
    for st in stops:
        tm = st[2] or st[1]
        lastt = (st[3] - 1) * 1440 + mins(tm) if tm else lastt
        tabs.append(lastt)
    # drop stations whose coordinates would need > 130 km/h straight-line travel (bad geodata)
    known = []
    for i, st in enumerate(stops):
        if st[0] not in coords:
            continue
        if known:
            j = known[-1]
            dt = (tabs[i] - tabs[j]) if tabs[i] is not None and tabs[j] is not None else None
            dist = hav(coords[stops[j][0]], coords[st[0]])
            if dt is not None and dist > 15 and dist / max(dt, 1) > 130 / 60.0:
                continue
        known.append(i)
    cum = [None] * len(stops)
    if len(known) >= 2:
        cum[known[0]] = 0.0
        for a_, b_ in zip(known, known[1:]):
            cum[b_] = cum[a_] + hav(coords[stops[a_][0]], coords[stops[b_][0]])
        for i in range(len(stops)):
            if cum[i] is None:
                prev = max([k for k in known if k < i], default=None)
                nxt = min([k for k in known if k > i], default=None)
                if prev is None:
                    cum[i] = 0.0
                elif nxt is None:
                    cum[i] = cum[prev]
                else:
                    cum[i] = cum[prev] + (cum[nxt] - cum[prev]) * (i - prev) / (nxt - prev)
        d = cum[-1] - cum[0]
        base = cum[0]
        cum = [c - base for c in cum]
    else:
        d = 0.0
    total = p.get("distance") or 0
    if d <= 0:                                   # no coordinates at all: spread evenly
        n = len(stops) - 1
        cum, d = [i * (total or 100) / n for i in range(len(stops))], (total or 100)
    scale = (total / d) if total else 1.25
    for i, s_ in enumerate(stops):
        s_.append(int(round(cum[i] * scale)))

    trains.append({"no": p["number"], "name": tidy_train(p.get("name") or p["number"]), "type": p.get("type") or "",
                   "classes": cls, "stops": stops})
    used.update(s[0] for s in stops)

for c, n in NAME_FIX.items():
    if c in st_info:
        st_info[c]["n"] = n
stations = {c: st_info[c] for c in used if c in st_info}
for c, v in stations.items():
    if c in coords:
        v["x"], v["y"] = round(coords[c][0], 4), round(coords[c][1], 4)   # lon, lat (for "stations near" search)
os.makedirs(os.path.dirname(out), exist_ok=True)
with gzip.open(out, "wt", encoding="utf-8") as fh:
    json.dump({"source": "datameet/railways (CC0), collected 2016", "stations": stations, "trains": trains},
              fh, separators=(",", ":"))
print("trains:", len(trains), "stations:", len(stations), "file:", os.path.getsize(out) // 1024, "KB")
