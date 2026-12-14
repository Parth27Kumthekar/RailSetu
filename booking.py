"""
Booking business logic: train search, seat inventory, seat locking (holds),
fares and payment confirmation with idempotency.

Schedules are REAL (bundled datameet timetable, or live RailRadar data when enabled).
Seat counts and fares are simulated.

All functions here are called while the engine lock is held, so they do not
lock anything themselves and never touch the network.
"""
import datetime
import random
import time
import uuid
import zlib

from data import CLASS_INFO, CLASS_ORDER, QUOTAS, QUOTA_POOL, STATION_INDEX, STATIONS, TRAINS

HOLD_SECONDS = 300  # a locked seat is held for 5 minutes while the user pays


class BizError(Exception):
    """A normal business failure (no seats, bad input). The server still served it."""


def _mins(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def offline_between(frm, to):
    """All trains from the bundled timetable that stop at frm and later at to."""
    at_to = {ti: si for ti, si in STATION_INDEX.get(to, [])}
    trips = []
    for ti, si in STATION_INDEX.get(frm, []):
        sj = at_to.get(ti)
        if sj is None or sj <= si:
            continue
        t = TRAINS[ti]
        a, b = t["stops"][si], t["stops"][sj]
        dep, arr = a[2], b[1]
        if not dep or not arr:
            continue
        dur = (b[3] * 1440 + _mins(arr)) - (a[3] * 1440 + _mins(dep))
        if dur <= 0:
            dur += 1440
        trips.append({"no": t["no"], "name": t["name"], "classes": t["classes"], "from": frm, "to": to,
                      "dep": dep, "arr": arr, "dur_min": dur, "distance": max(1, b[4] - a[4]),
                      "runs": None})
    # 2016 geodata has a few bad points: if one train's distance disagrees with the others on
    # the same route, use the route median instead (fares are simulated from distance)
    if len(trips) >= 3:
        ds = sorted(t["distance"] for t in trips)
        med = ds[len(ds) // 2]
        for t in trips:
            if t["distance"] < 0.8 * med or t["distance"] > 1.25 * med:
                t["distance"] = med
    return trips


class Store:
    def __init__(self):
        self.reset()

    def reset(self):
        self.inv = {}
        self.trips = {}       # (train, from, to) -> trip, remembered from searches for booking
        self.bookings = {}
        self.idem = {}        # idempotency key -> payment result
        self.pnrs = set()

    def _avail(self, train_no, cls, quota):
        k = (train_no, cls, quota)
        if k not in self.inv:   # simulated inventory, created the first time a train/class is seen
            total = QUOTA_POOL[quota].get(cls, 0)
            if quota == "GN":
                rnd = random.Random(zlib.crc32(("%s%s" % (train_no, cls)).encode()))
                total = int(total * rnd.uniform(0.15, 0.6))
            self.inv[k] = total
        return self.inv[k]

    # ---------- search ----------
    def search(self, frm, to, date, cls, quota, live_trips=None, source="offline"):
        if frm not in STATIONS and live_trips is None:
            raise BizError("Please choose a valid From station.")
        if to not in STATIONS and live_trips is None:
            raise BizError("Please choose a valid To station.")
        if frm == to:
            raise BizError("From and To stations cannot be the same.")
        try:
            day = datetime.date.fromisoformat(date).weekday()
        except Exception:
            raise BizError("Invalid journey date.")
        self._expire_holds()
        trips = live_trips if live_trips is not None else offline_between(frm, to)
        out = []
        for t in trips:
            self.trips[(t["no"], frm, to)] = t
            classes = []
            for c in sorted(t["classes"], key=lambda x: CLASS_ORDER.index(x) if x in CLASS_ORDER else 9):
                if c not in CLASS_INFO or (cls and cls != "ALL" and c != cls):
                    continue
                avail = self._avail(t["no"], c, quota)
                if quota == "TQ" and CLASS_INFO[c]["tq"] is None:
                    status = "NOT AVAILABLE"
                elif avail > 0:
                    status = "AVL %d" % avail
                else:
                    status = "REGRET"
                classes.append({"cls": c, "name": CLASS_INFO[c]["name"], "status": status, "avail": avail,
                                "fare": self.fare(c, quota, t["distance"], 1)["per_pax"]})
            if not classes:
                continue
            out.append({
                "no": t["no"], "name": t["name"], "from": frm, "to": to,
                "from_name": STATIONS.get(frm, frm), "to_name": STATIONS.get(to, to),
                "dep": t["dep"], "arr": t["arr"], "duration": "%02d:%02d" % divmod(t["dur_min"], 60),
                "distance": t["distance"], "runs": t.get("runs"),
                "runs_today": (t["runs"][day] if t.get("runs") else None), "classes": classes,
            })
        out.sort(key=lambda x: _mins(x["dep"]) if ":" in x["dep"] else 0)
        return {"ok": True, "trains": out, "date": date, "quota": quota, "quota_name": QUOTAS.get(quota, quota),
                "from_name": STATIONS.get(frm, frm), "to_name": STATIONS.get(to, to), "timetable": source}

    # ---------- fares (simulated) ----------
    def fare(self, cls, quota, dist, pax):
        ci = CLASS_INFO[cls]
        base = round(max(dist, 50) * ci["per_km"])
        tatkal = 0
        if quota == "TQ" and ci["tq"]:
            pct, lo, hi = ci["tq"]
            tatkal = int(min(hi, max(lo, base * pct)))
        per_pax = base + ci["res"] + ci["sf"] + tatkal
        subtotal = per_pax * pax
        gst = round(subtotal * 0.05, 2) if ci["ac"] else 0.0
        conv = 40.0 if ci["ac"] else 20.0
        return {"base": base, "reservation": ci["res"], "superfast": ci["sf"], "tatkal": tatkal,
                "per_pax": per_pax, "pax": pax, "subtotal": subtotal, "gst": gst,
                "convenience": conv, "total": round(subtotal + gst + conv, 2)}

    # ---------- booking (seat lock) ----------
    def book(self, dev_id, dev_name, train_no, cls, quota, frm, to, date, passengers, mobile):
        self._expire_holds()
        t = self.trips.get((train_no, frm, to))
        if t is None:
            t = next((x for x in offline_between(frm, to) if x["no"] == train_no), None)
        if not t or cls not in t["classes"] or cls not in CLASS_INFO:
            raise BizError("Invalid train or class. Please search again.")
        if not passengers or len(passengers) > (4 if quota == "TQ" else 6):
            raise BizError("Tatkal allows maximum 4 passengers per ticket." if quota == "TQ"
                           else "Maximum 6 passengers per ticket.")
        for p in passengers:
            if not str(p.get("name", "")).strip() or not str(p.get("age", "")).isdigit():
                raise BizError("Please enter name and age for every passenger.")
        if quota == "TQ" and CLASS_INFO[cls]["tq"] is None:
            raise BizError("Tatkal quota is not available in this class.")
        key = (train_no, cls, quota)
        if self._avail(train_no, cls, quota) < len(passengers):
            raise BizError("Seats not available. Current status: REGRET.")
        self.inv[key] -= len(passengers)
        fare = self.fare(cls, quota, t["distance"], len(passengers))
        bid = "B" + uuid.uuid4().hex[:10].upper()
        self.bookings[bid] = {
            "id": bid, "device": dev_id, "user": dev_name, "train": train_no, "train_name": t["name"],
            "cls": cls, "quota": quota, "from": frm, "to": to, "date": date,
            "dep": t["dep"], "arr": t["arr"],
            "passengers": [{"name": str(p["name"]).strip()[:30], "age": int(p["age"]),
                            "gender": p.get("gender", "M"), "pref": p.get("pref", "")}
                           for p in passengers],
            "mobile": str(mobile)[:10], "fare": fare, "status": "HELD",
            "held_until": time.time() + HOLD_SECONDS, "pnr": None, "refunds": 0,
            "charges": 0, "created": time.time(),
        }
        return {"ok": True, "booking": self.public(bid)}

    def _expire_holds(self):
        now = time.time()
        for b in self.bookings.values():
            if b["status"] == "HELD" and now > b["held_until"]:
                b["status"] = "EXPIRED"
                self.inv[(b["train"], b["cls"], b["quota"])] += len(b["passengers"])

    # ---------- payment ----------
    def confirm_payment(self, bid, dev_id, idem_key, safe_mode):
        """Called by a worker. safe_mode = algorithm ON (idempotent payments)."""
        b = self.bookings.get(bid)
        if not b or b["device"] != dev_id:
            raise BizError("Booking not found.")
        if safe_mode and idem_key in self.idem:
            res = dict(self.idem[idem_key])
            res["_nomoney"] = True
            res["duplicate"] = True
            return res
        if b["status"] == "CONFIRMED":
            if safe_mode:
                return {"ok": True, "booking": self.public(bid), "_nomoney": True, "duplicate": True}
            b["charges"] += 1
            return {"ok": True, "booking": self.public(bid), "_dup": True}
        if b["status"] == "REFUNDED":
            raise BizError("This booking failed earlier and its amount was refunded. Please book again.")
        if b["status"] == "EXPIRED":
            raise BizError("Your session has expired. Seats were released. Please book again.")
        b["status"] = "CONFIRMED"
        b["charges"] += 1
        b["pnr"] = self._new_pnr()
        self._assign_seats(b)
        res = {"ok": True, "booking": self.public(bid)}
        if idem_key:
            self.idem[idem_key] = res
        return res

    def _new_pnr(self):
        while True:
            p = str(random.randint(4, 8)) + "".join(str(random.randint(0, 9)) for _ in range(9))
            if p not in self.pnrs:
                self.pnrs.add(p)
                return p

    def _assign_seats(self, b):
        ci = CLASS_INFO[b["cls"]]
        coach = "%s%d" % (ci["coach"], random.randint(1, ci["coaches"]))
        start = random.randint(1, ci["seats"] - len(b["passengers"]))
        for k, p in enumerate(b["passengers"]):
            no = start + k
            p["seat"] = "CNF/%s/%d/%s" % (coach, no, ci["berths"][(no - 1) % len(ci["berths"])])

    def public(self, bid):
        b = self.bookings[bid]
        out = {k: v for k, v in b.items() if k not in ("device",)}
        out["from_name"] = STATIONS.get(b["from"], b["from"])
        out["to_name"] = STATIONS.get(b["to"], b["to"])
        out["cls_name"] = CLASS_INFO[b["cls"]]["name"]
        out["quota_name"] = QUOTAS[b["quota"]]
        out["hold_left"] = max(0, int(b["held_until"] - time.time()))
        return out
