"""Backend smoke test: OFF vs ON with crowd + one human phone + one bot phone."""
import json, sys, threading, time, urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"


def call(path, body=None, dev=None):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **({"X-Device-Id": dev} if dev else {})})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def phone(dev, rate, secs, regular, stop):
    import random
    t_end = time.time() + secs
    while time.time() < t_end and not stop.is_set():
        n = max(1, int(rate / 10))
        now = time.time() * 1000
        items = []
        for k in range(n):
            gap = 1000 / rate
            ts = now + k * gap * (1 if regular else random.uniform(0.3, 1.7))
            items.append({"t": random.choice("SSBBP"), "ts": ts})
        call("/api/load", {"items": items}, dev)
        time.sleep(0.1)


def scenario(alg):
    call("/api/admin/reset", {})
    call("/api/admin/set", {"algorithm": alg})
    _, a = call("/api/join", {"name": "Rahul"})
    _, b = call("/api/join", {"name": "AgentBot"})
    call("/api/admin/rush", {"users": 300, "delay": 0})
    stop = threading.Event()
    ths = [threading.Thread(target=phone, args=(a["device_id"], 15, 30, False, stop)),
           threading.Thread(target=phone, args=(b["device_id"], 300, 30, True, stop))]
    [t.start() for t in ths]
    # interactive booking mid-rush
    time.sleep(12)
    dev = a["device_id"]
    t0 = time.time()
    s, r = call("/api/search", {"from": "NK", "to": "CSMT", "date": "2026-12-08", "cls": "ALL", "quota": "TQ"}, dev)
    print("  search", s, r.get("served"), r.get("status"), "%.1fs" % (time.time() - t0))
    t0 = time.time()
    s, r = call("/api/book", {"train": "12110", "cls": "CC", "quota": "TQ", "from": "NK", "to": "CSMT",
                              "date": "2026-12-08", "passengers": [{"name": "Parth", "age": "20"}]}, dev)
    print("  book", s, r.get("status"), r.get("error"), "%.1fs" % (time.time() - t0))
    if r.get("booking"):
        t0 = time.time()
        s2, r2 = call("/api/pay", {"booking_id": r["booking"]["id"], "idem_key": "k1"}, dev)
        print("  pay", s2, r2.get("status"), (r2.get("booking") or {}).get("pnr"), "%.1fs" % (time.time() - t0))
    [t.join() for t in ths]
    call("/api/admin/stop", {})
    time.sleep(6)
    _, st = call("/api/admin/state")
    m = st["money"]
    print("  health", st["health"], "crashes", st["crashes"], "pay success", st["pay_success"])
    print("  money", {k: round(v) for k, v in m.items()})
    for d in st["devices"]:
        print("  dev", d["name"], d["status"], "score", d["score"], "peak", d["peak"], "ok", d["ok"], "failed", d["failed"], "blocked", d["blocked_n"])
    print("  totals", {t: v for t, v in st["totals"].items()})
    print("  last events:", [e["msg"] for e in st["events"][:6]])


for alg in (False, True):
    print("=== ALGORITHM", "ON" if alg else "OFF")
    scenario(alg)
