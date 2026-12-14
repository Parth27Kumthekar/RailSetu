#!/usr/bin/env python3
"""
RailSetu - Smart Tatkal Overload Protection (academic demo)

Run:    python3 server.py            (Python 3.8+, no packages needed)
Phones: open the "Phones" URL printed below (same Wi-Fi / hotspot)
Admin:  http://localhost:8000/admin  (only on this laptop)
"""
import json
import os
import random
import socket
import sys
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from booking import BizError, Store
from data import CLASS_INFO, QUOTAS, STATIONS, TIMETABLE_SOURCE, TRAINS, search_stations
from live import live
from engine import CFG, MAX_WORKERS, Engine, Job, lock

PORT = int(os.environ.get("PORT", "8000"))
ADMIN_OPEN = os.environ.get("ADMIN_OPEN") == "1"   # allow /admin from other devices
BASE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(BASE, "static")
CTYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
          ".js": "application/javascript; charset=utf-8", ".svg": "image/svg+xml",
          ".png": "image/png", ".mp3": "audio/mpeg", ".ico": "image/x-icon", ".json": "application/json"}

store = Store()
engine = Engine(store)


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))   # no packet is sent
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def run_interactive(job):
    """Submit a request from the booking website and wait for the result."""
    engine.submit(job)
    if job.outcome is None:
        job.event.wait(CFG["deadline_s"] + 3)
    o = job.outcome
    if o in ("ok", "cache"):
        res = dict(job.result or {"ok": True})
        for k in ("_nomoney", "_dup"):
            res.pop(k, None)
        res["served"] = "cache" if o == "cache" else "live"
        return 200, res
    if o == "shed":
        return 503, {"ok": False, "status": "busy", **(job.extra or {})}
    if o == "blocked":
        return 429, {"ok": False, "status": "blocked"}
    if o in ("down", "crash"):
        return 503, {"ok": False, "status": "down", "debited": job.debited}
    return 504, {"ok": False, "status": "timeout", "debited": job.debited}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "RailSetu/1.0"

    def log_message(self, *args):
        pass

    # ---------------- helpers ----------------
    def send(self, code, obj=None, body=None, ctype="application/json"):
        if body is None:
            body = json.dumps(obj, separators=(",", ":")).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return {}

    def is_local(self):
        return ADMIN_OPEN or self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

    def device(self):
        did = self.headers.get("X-Device-Id", "")
        return engine.get_device(did)

    def static(self, rel):
        path = os.path.normpath(os.path.join(STATIC, rel))
        if not path.startswith(STATIC) or not os.path.isfile(path):
            return self.send(404, body=b"Not found", ctype="text/plain")
        with open(path, "rb") as f:
            data = f.read()
        self.send(200, body=data, ctype=CTYPES.get(os.path.splitext(path)[1], "application/octet-stream"))

    # ---------------- GET ----------------
    def do_GET(self):
        try:
            u = urlparse(self.path)
            p, qs = u.path, parse_qs(u.query)
            if p in ("/", "/index.html"):
                return self.static("index.html")
            if p == "/admin":
                if not self.is_local():
                    return self.send(403, body=b"Admin dashboard is only available on the server laptop.",
                                     ctype="text/plain")
                return self.static("admin.html")
            if p.startswith("/static/"):
                return self.static(p[len("/static/"):])
            if p == "/api/meta":
                return self.send(200, {"quotas": QUOTAS, "classes": {k: v["name"] for k, v in CLASS_INFO.items()},
                                       "defaults": {"from": {"code": "NK", "name": STATIONS.get("NK", "NK")},
                                                    "to": {"code": "CSMT", "name": STATIONS.get("CSMT", "CSMT")}},
                                       "timetable": {"source": TIMETABLE_SOURCE, "trains": len(TRAINS),
                                                     "stations": len(STATIONS), "live": live.active()}})
            if p == "/api/stations":
                return self.send(200, {"stations": search_stations((qs.get("q") or [""])[0])})
            if p == "/api/status":
                with lock:
                    r = engine.rush
                    opens = max(0.0, r[0] - time.time()) if r else None
                return self.send(200, {"time": time.strftime("%d-%m-%Y %H:%M:%S"), "tatkal_opens_in": opens,
                                       "down": engine.crashed})
            if p == "/api/me":
                d = self.device()
                if not d:
                    return self.send(401, {"ok": False, "error": "join"})
                with lock:
                    return self.send(200, engine._dev_json(d, time.time()))
            if p == "/api/booking":
                d = self.device()
                bid = (qs.get("id") or [""])[0]
                with lock:
                    b = store.bookings.get(bid)
                    if not d or not b or b["device"] != d.id:
                        return self.send(404, {"ok": False, "error": "Booking not found."})
                    return self.send(200, {"ok": True, "booking": store.public(bid)})
            if p == "/api/pnr":
                pnr = (qs.get("pnr") or [""])[0].strip()
                with lock:
                    b = next((x for x in store.bookings.values() if x.get("pnr") == pnr), None)
                    if not b:
                        return self.send(404, {"ok": False, "error": "PNR not found. Please check the number."})
                    return self.send(200, {"ok": True, "booking": store.public(b["id"])})
            if p == "/api/admin/state":
                if not self.is_local():
                    return self.send(403, {"ok": False})
                snap = engine.snapshot()
                snap["timetable"] = dict(live.status(), source=TIMETABLE_SOURCE, trains=len(TRAINS), stations=len(STATIONS))
                return self.send(200, snap)
            return self.send(404, {"ok": False, "error": "not found"})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            try:
                self.send(500, {"ok": False, "error": str(e)})
            except Exception:
                pass

    # ---------------- POST ----------------
    def do_POST(self):
        try:
            p = urlparse(self.path).path
            b = self.body()
            if p == "/api/join":
                name = str(b.get("name", "")).strip()[:24]
                if not name:
                    return self.send(400, {"ok": False, "error": "Please enter your name."})
                did = str(b.get("device_id") or uuid.uuid4().hex)[:40]
                engine.join(did, name)
                return self.send(200, {"ok": True, "device_id": did, "name": name})

            if p.startswith("/api/admin/"):
                return self.admin(p[len("/api/admin/"):], b)

            d = self.device()
            if not d:
                return self.send(401, {"ok": False, "error": "join"})

            if p == "/api/search":
                args = (str(b.get("from") or "").upper(), str(b.get("to") or "").upper(), b.get("date", ""),
                        b.get("cls", "ALL"), b.get("quota", "GN"))
                # live schedule lookup happens here, outside the engine lock (cached, falls back to offline)
                trips, note = live.between(args[0], args[1], args[2]) if args[0] and args[1] and args[0] != args[1] else (None, None)
                src = note or "offline"
                job = Job("S", d, handler=lambda cached: store.search(*args, live_trips=trips, source=src), interactive=True)
                return self.send(*run_interactive(job))

            if p == "/api/book":
                def h(cached):
                    return store.book(d.id, d.name, b.get("train"), b.get("cls"), b.get("quota", "GN"),
                                      b.get("from"), b.get("to"), b.get("date", ""),
                                      b.get("passengers") or [], b.get("mobile", ""))
                return self.send(*run_interactive(Job("B", d, handler=h, interactive=True)))

            if p == "/api/pay":
                bid, idem = b.get("booking_id"), str(b.get("idem_key", ""))[:64]
                with lock:
                    bk = store.bookings.get(bid)
                    if not bk or bk["device"] != d.id:
                        return self.send(404, {"ok": False, "error": "Booking not found."})
                    amount = bk["fare"]["total"]
                    if not CFG["algorithm"] and bk["status"] == "HELD":
                        bk["status"] = "PAYMENT_PENDING"
                safe = CFG["algorithm"]
                job = Job("P", d, interactive=True, amount=amount, ref=bid,
                          handler=lambda cached: store.confirm_payment(bid, d.id, idem, safe))
                return self.send(*run_interactive(job))

            if p == "/api/load":
                return self.load(d, b)

            return self.send(404, {"ok": False, "error": "not found"})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            try:
                self.send(500, {"ok": False, "error": str(e)})
            except Exception:
                pass

    def load(self, d, b):
        """Test Mode: a phone sends a burst of requests. Each item is one independent request."""
        items = b.get("items") or []
        res = {"accepted": 0, "blocked": 0, "shed": 0, "down": 0}
        for it in items[:2000]:
            t = it.get("t")
            if t not in ("S", "B", "P"):
                continue
            amt = random.choice((455, 640, 815, 1185, 1490, 2210, 2785)) if t == "P" else 0
            job = engine.submit(Job(t, d, amount=amt), ts=it.get("ts"))
            o = job.outcome
            if o is None or o in ("ok", "cache"):
                res["accepted"] += 1
            elif o in res:
                res[o] += 1
            elif o == "crash":
                res["down"] += 1
        res["status"] = engine.status_of(d)
        return self.send(200, res)

    def admin(self, action, b):
        if not self.is_local():
            return self.send(403, {"ok": False})
        if action == "set":
            if "algorithm" in b:
                engine.set_algorithm(bool(b["algorithm"]))
            with lock:
                if "workers" in b:
                    CFG["workers"] = max(1, min(MAX_WORKERS, int(b["workers"])))
                if "bot_threshold" in b:
                    CFG["bot_threshold"] = max(5, int(b["bot_threshold"]))
                if "crash_queue" in b:
                    CFG["crash_queue"] = max(50, int(b["crash_queue"]))
            return self.send(200, {"ok": True})
        if action == "rush":
            engine.start_rush(max(0, min(5000, int(b.get("users", 300)))), float(b.get("delay", 5)))
            return self.send(200, {"ok": True})
        if action == "stop":
            engine.stop_crowd()
            return self.send(200, {"ok": True})
        if action == "timetable":
            live.configure(mode=b.get("mode"), key=b.get("key"))
            return self.send(200, {"ok": True, "status": live.status()})
        if action == "restart":
            engine.restart()
            return self.send(200, {"ok": True})
        if action == "unblock":
            engine.unblock(b.get("device_id", ""))
            return self.send(200, {"ok": True})
        if action == "reset":
            engine.reset_state()
            with lock:
                store.reset()
            return self.send(200, {"ok": True})
        return self.send(404, {"ok": False})


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 256
    allow_reuse_address = True


def main():
    ip = lan_ip()
    engine.url = "http://%s:%d" % (ip, PORT)
    try:
        httpd = Server(("0.0.0.0", PORT), Handler)
    except OSError as e:
        print("Could not start on port %d (%s). Try: PORT=8080 python3 server.py" % (PORT, e))
        sys.exit(1)
    line = "=" * 58
    print(line)
    print("  RailSetu - Smart Tatkal Overload Protection")
    print(line)
    print("  Phones (same Wi-Fi/hotspot):  %s" % engine.url)
    print("  Admin dashboard (this laptop): http://localhost:%d/admin" % PORT)
    print("  Timetable: %d real trains, %d stations (%s)" % (len(TRAINS), len(STATIONS), TIMETABLE_SOURCE))
    print("  Live schedules: %s" % ("ON (RailRadar)" if live.active() else "off (enable on the dashboard)"))
    print("  Algorithm starts OFF. Press Ctrl+C to stop.")
    print(line)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
