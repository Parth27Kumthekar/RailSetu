"""
RailSetu Engine - the heart of the project.

  * A deliberately LIMITED server: a small pool of worker "cores", each request
    occupies one worker for a fixed service time. Capacity is therefore fixed
    (about 90 requests/sec by default) no matter how fast the laptop is.

  * Algorithm OFF (naive server):
      - first-come-first-served queue with no limit
      - payment is debited as soon as the request arrives (like a naive gateway)
      - when the backlog gets too large the server CRASHES: everything pending is
        lost, payments already debited become "stuck"

  * Algorithm ON (Smart Tatkal Protection):
      1. Dynamic priority score per request
            score = type weight + journey-stage bonus + waiting-time bonus - suspicion penalty
      2. Overload prediction: queue trend is extrapolated 5 s ahead; protection
         modes (NORMAL / DEGRADED / CRITICAL) switch on BEFORE the crash
      3. Load shedding with queue position instead of silent failure
      4. Searches served from a short-lived availability cache under load
      5. Bot / agent detection: multi-signal bot score per device; crossing the
         req/s threshold = attack -> device blocklisted
      6. Money safety: seat locked before payment, debit only when the payment is
         actually processed, idempotent retries, automatic refund of stuck payments
"""
import random
import statistics
import threading
import time
from collections import deque

TYPES = ("S", "B", "P")
TYPE_NAME = {"S": "search", "B": "booking", "P": "payment"}

CFG = {
    "algorithm": False,      # the ON/OFF switch
    "workers": 4,            # allocated "cores" (the limited processing power)
    "service_ms": {"S": 25, "B": 50, "P": 80},   # work per request type
    "deadline_s": 10.0,      # a request not served in 10 s has timed out
    "crash_queue": 900,      # naive server crashes when this many requests pile up
    "bot_threshold": 100,    # req/s from one device above which = agent attack
    "queue_cap": 250,        # hard queue limit when the algorithm is ON
    "max_wait_s": 2.0,       # ON: bookings/searches expected to wait longer go to the waiting room
    "crowd_rate": 0.5,       # req/s sent by each simulated crowd user
}
MAX_WORKERS = 32

# ---- priority score parameters ----
W_TYPE = {"P": 60, "B": 35, "S": 10}
STAGE_BONUS = 25        # payment for a seat that is already locked
AGE_PER_S = 8           # +8 points for every second a request has waited
SUSPECT_PENALTY = 50    # suspicious devices are pushed down
SUSPECT_AT = 40         # bot score >= 40 -> suspicious
BLOCK_AT = 80           # bot score >= 80 -> attack -> blocked

CROWD_MIX = (("S", 0.5), ("B", 0.3), ("P", 0.2))
MODES = ("NORMAL", "DEGRADED", "CRITICAL")

lock = threading.RLock()
cv = threading.Condition(lock)


def hms(t):
    return time.strftime("%H:%M:%S", time.localtime(t))


def rupees(x):
    """Indian digit grouping: 452000 -> 4,52,000"""
    s = str(int(round(x)))
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts) + "," + tail


class Job:
    __slots__ = ("type", "dev", "t0", "deadline", "stage", "tier", "handler", "result",
                 "outcome", "event", "debited", "amount", "ref", "extra")

    def __init__(self, typ, dev, handler=None, interactive=False, amount=0.0, ref=None):
        self.type = typ
        self.dev = dev
        self.t0 = time.time()
        self.deadline = self.t0 + CFG["deadline_s"]
        self.stage = False
        self.tier = 0
        self.handler = handler
        self.result = None
        self.outcome = None
        self.event = threading.Event() if interactive else None
        self.debited = False
        self.amount = amount
        self.ref = ref
        self.extra = None


class Device:
    def __init__(self, did, name, kind="phone"):
        self.id = did
        self.name = name
        self.kind = kind
        self.sent = dict(S=0, B=0, P=0)
        self.ok = dict(S=0, B=0, P=0)
        self.failed = 0
        self.shed = 0
        self.blocked_n = 0
        self.times = deque()                # server arrival times (last 2 s)
        self.gaps = deque(maxlen=60)        # client-side gaps between requests (ms)
        self.last_ts = None
        self.recent_skip = deque(maxlen=50)  # 1 = booking/payment that skipped a step
        self.locked = 0                     # seats locked and not yet paid
        self.score = 0.0
        self.score_t = time.time()
        self.parts = (0, 0, 0)
        self.blocked = False
        self.last_seen = time.time()
        self.peak_rate = 0.0
        self.ticket = 0.0                   # waiting-room token: time from which a retry is admitted first

    def rate(self, now):
        while self.times and self.times[0] < now - 2.0:
            self.times.popleft()
        return len(self.times) / 2.0


class Scheduler:
    """FIFO when the algorithm is OFF, priority buckets when ON."""

    def __init__(self):
        self.fifo = deque()
        self.buckets = {}
        self.count = dict(S=0, B=0, P=0)

    @property
    def n(self):
        return self.count["S"] + self.count["B"] + self.count["P"]

    def push(self, job):
        if CFG["algorithm"]:
            self.buckets.setdefault((job.type, job.stage, job.tier), deque()).append(job)
        else:
            self.fifo.append(job)
        self.count[job.type] += 1

    @staticmethod
    def score(key, job, now):
        typ, stage, tier = key
        return (W_TYPE[typ] + (STAGE_BONUS if stage else 0) + AGE_PER_S * (now - job.t0)
                - (SUSPECT_PENALTY if tier else 0))

    def pop(self, now):
        if self.fifo:
            j = self.fifo.popleft()
            self.count[j.type] -= 1
            return j
        best, bk = None, None
        for k, dq in self.buckets.items():
            if dq:
                s = self.score(k, dq[0], now)   # head = oldest = highest score in bucket
                if best is None or s > best:
                    best, bk = s, k
        if bk is None:
            return None
        j = self.buckets[bk].popleft()
        self.count[j.type] -= 1
        return j

    def lowest(self, now):
        worst, wk = None, None
        for k, dq in self.buckets.items():
            if dq:
                s = self.score(k, dq[-1], now)  # tail = newest = lowest score in bucket
                if worst is None or s < worst:
                    worst, wk = s, k
        return worst, wk

    def pop_tail(self, k):
        j = self.buckets[k].pop()
        self.count[j.type] -= 1
        return j

    def drain(self):
        jobs = list(self.fifo)
        self.fifo.clear()
        for dq in self.buckets.values():
            jobs.extend(dq)
            dq.clear()
        self.count = dict(S=0, B=0, P=0)
        return jobs

    def rebuild(self):
        jobs = self.drain()
        jobs.sort(key=lambda j: j.t0)
        for j in jobs:
            self.push(j)


def _zero():
    return {t: dict(recv=0, ok=0, cache=0, timeout=0, crash=0, down=0, shed=0, blocked=0)
            for t in TYPES}


class Engine:
    def __init__(self, store):
        self.store = store
        self.sched = Scheduler()
        self.devices = {}
        self.crowd = Device("crowd", "Simulated crowd", kind="crowd")
        self.started = time.time()
        self.url = ""
        self.reset_state()
        self.threads = []
        for i in range(MAX_WORKERS):
            self._spawn(self._worker, i)
        self._spawn(self._monitor)
        self._spawn(self._metrics)
        self._spawn(self._reconciler)
        self._spawn(self._crowd_gen)

    def _spawn(self, fn, *args):
        t = threading.Thread(target=fn, args=args, daemon=True)
        t.start()
        self.threads.append(t)

    def reset_state(self):
        with lock:
            for j in self.sched.drain():
                j.outcome = "crash"
                if j.event:
                    j.event.set()
            self.tot = _zero()
            self.sec = _zero()
            self.sec_lat = []
            self.series = deque(maxlen=180)
            self.events = deque(maxlen=120)
            self.money = dict(debited_n=0, debited_amt=0.0, confirmed_n=0, confirmed_amt=0.0,
                              stuck_n=0, stuck_amt=0.0, refunded_n=0, refunded_amt=0.0,
                              double_n=0)
            self.stuck = deque()
            self.mode = "NORMAL"
            self.lower_since = None
            self.qhist = deque()
            self.pred_q = 0
            self.down_until = 0.0
            self.crashed = False
            self.crash_info = None
            self.risk = False
            self.risk_eta = None
            self.epoch = 0
            self.crashes = 0
            self.rush = None           # (start_time, users, ramp_seconds)
            self.crowd_carry = 0.0
            self.last_util = 0.0
            for d in list(self.devices.values()) + [self.crowd]:
                d.sent = dict(S=0, B=0, P=0)
                d.ok = dict(S=0, B=0, P=0)
                d.failed = d.shed = d.blocked_n = 0
                d.times.clear()
                d.gaps.clear()
                d.recent_skip.clear()
                d.last_ts = None
                d.locked = 0
                d.score = 0.0
                d.parts = (0, 0, 0)
                d.blocked = False
                d.peak_rate = 0.0
            self.log("INFO", "System reset. Algorithm is %s." % ("ON" if CFG["algorithm"] else "OFF"))

    # ------------------------------------------------------------------ util
    def log(self, level, msg):
        self.events.appendleft({"t": hms(time.time()), "level": level, "msg": msg})

    def capacity(self):
        """Requests per second the limited server can process."""
        mix = {t: self.tot[t]["recv"] + 1 for t in TYPES}
        tot = sum(mix.values())
        avg_ms = sum(CFG["service_ms"][t] * mix[t] / tot for t in TYPES)
        return max(1.0, CFG["workers"] * 1000.0 / avg_ms)

    def est_wait(self, typ):
        c = self.sched.count
        ahead = {"P": c["P"], "B": c["P"] + c["B"], "S": self.sched.n}[typ]
        return ahead / self.capacity(), ahead

    def is_down(self, now=None):
        return self.crashed

    def get_device(self, did):
        return self.devices.get(did)

    def join(self, did, name):
        with lock:
            d = self.devices.get(did)
            if d:
                d.name = name
            else:
                d = Device(did, name)
                self.devices[did] = d
                self.log("INFO", "Device '%s' connected." % name)
            return d

    # -------------------------------------------------------- bot detection
    def _observe(self, d, typ, ts, now):
        d.times.append(now)
        d.sent[typ] += 1
        d.last_seen = now
        if ts is not None:
            if d.last_ts is not None:
                g = ts - d.last_ts
                if 0 <= g < 5000:
                    d.gaps.append(g)
            d.last_ts = ts
        if typ == "B":
            d.recent_skip.append(1 if d.sent["S"] == 0 else 0)      # booked without searching
        elif typ == "P":
            d.recent_skip.append(1 if d.locked == 0 else 0)         # paid without a locked seat

    def _score(self, d, now):
        if d.kind == "crowd":
            return 0.0
        r = d.rate(now)
        d.peak_rate = max(d.peak_rate, r)
        th = max(1, CFG["bot_threshold"])
        # Signal 1: request rate. Crossing the threshold alone = attack.
        rate_part = 85.0 if r > th else 50.0 * r / th
        # Signal 2: machine-like regular timing (low coefficient of variation)
        reg = 0.0
        if len(d.gaps) >= 20:
            m = statistics.fmean(d.gaps)
            if m > 0:
                cv_ = statistics.pstdev(d.gaps) / m
                reg = 25.0 * max(0.0, (0.35 - cv_) / 0.35)
        # Signal 3: skipping the normal search -> book -> pay journey
        skip = 0.0
        if len(d.recent_skip) >= 10:
            skip = 15.0 * sum(d.recent_skip) / len(d.recent_skip)
        raw = min(100.0, rate_part + reg + skip)
        decayed = d.score * (0.85 ** max(0.0, now - d.score_t))
        d.score = max(raw, decayed)
        d.score_t = now
        d.parts = (round(rate_part), round(reg), round(skip))
        return d.score

    def status_of(self, d):
        if d.kind == "crowd":
            return "SIMULATED"
        if d.blocked:
            return "BLOCKED"
        if d.score >= BLOCK_AT:
            return "ATTACK"
        if d.score >= SUSPECT_AT:
            return "SUSPICIOUS"
        return "NORMAL"

    # ------------------------------------------------------------ admission
    def submit(self, job, ts=None):
        """Admit a request. Returns the job (job.outcome is set if it finished at once)."""
        now = time.time()
        with lock:
            d, t = job.dev, job.type
            self._observe(d, t, ts, now)
            self._score(d, now)
            self.tot[t]["recv"] += 1
            self.sec[t]["recv"] += 1

            if self.is_down(now):
                self._finish(job, "down")
                return job

            if not CFG["algorithm"]:
                # ---------------- naive server ----------------
                job.stage = t == "P" and d.locked > 0
                if t == "P":
                    self._debit(job)          # naive: money taken before processing
                self.sched.push(job)
                cv.notify()
                if self.sched.n > CFG["crash_queue"]:
                    self._crash(now)
                return job

            # ---------------- Smart Tatkal Protection ----------------
            if d.blocked:
                self._finish(job, "blocked")
                return job
            if d.kind != "crowd" and d.score >= BLOCK_AT:
                d.blocked = True
                self.log("BLOCK", "Device '%s' blocked as agent attack: %.0f req/s (threshold %d), bot score %d."
                         % (d.name, d.rate(now), CFG["bot_threshold"], d.score))
                self._finish(job, "blocked")
                return job
            job.tier = 1 if d.score >= SUSPECT_AT else 0
            job.stage = t == "P" and d.locked > 0

            # Waiting-room token: a real user who was asked to wait is admitted first on retry
            if job.event is not None and t in ("S", "B") and d.ticket and now >= d.ticket:
                d.ticket = 0.0
                job.stage = True
                if self.sched.n < CFG["queue_cap"]:
                    self.sched.buckets.setdefault((t, True, job.tier), deque()).append(job)
                    self.sched.count[t] += 1
                    cv.notify()
                    return job

            if t == "S" and self.mode != "NORMAL":
                res = None
                if job.handler:
                    res = self._run_handler(job, cached=True)
                self._finish(job, "cache", res)
                return job

            wait, ahead = self.est_wait(t)
            if t != "P" and wait > CFG["max_wait_s"]:
                return self._shed(job, ahead, wait)
            if t == "B" and job.tier == 1 and self.mode == "CRITICAL":
                return self._shed(job, ahead, wait)

            if self.sched.n >= CFG["queue_cap"]:
                worst, wk = self.sched.lowest(now)
                mine = Scheduler.score((t, job.stage, job.tier), job, now)
                if wk is not None and worst < mine:
                    victim = self.sched.pop_tail(wk)
                    self._shed(victim, self.sched.n, wait)
                else:
                    return self._shed(job, ahead, wait)
            self.sched.push(job)
            cv.notify()
            return job

    def _shed(self, job, ahead, wait):
        job.extra = {"position": int(ahead) + 1, "retry_after": int(min(30, max(3, wait + 1)))}
        if job.event is not None and job.dev.kind == "phone":
            job.dev.ticket = time.time() + job.extra["retry_after"] - 0.5
        self._finish(job, "shed")
        return job

    def _debit(self, job):
        if not job.debited:
            job.debited = True
            self.money["debited_n"] += 1
            self.money["debited_amt"] += job.amount

    def _crash(self, now):
        """Queue overflow: the server stops serving completely until an admin restarts it."""
        self.crashed = True
        self.pred_q = 0
        self.risk = False
        self.risk_eta = None
        self.epoch += 1
        self.crashes += 1
        jobs = self.sched.drain()
        lost_pay = sum(1 for j in jobs if j.type == "P")
        for j in jobs:
            self._finish(j, "crash")
        self.crash_info = {"t": hms(now), "dropped": len(jobs), "lost_pay": lost_pay,
                           "queue": CFG["crash_queue"]}
        self.log("CRIT", "SERVER CRASHED: queue overflow (%d pending requests dropped, %d payments lost in-flight). "
                 "Server has stopped serving. Manual restart required." % (len(jobs), lost_pay))
        cv.notify_all()

    def restart(self):
        with lock:
            if not self.crashed:
                return
            self.crashed = False
            self.crash_info = None
            self.mode = "NORMAL"
            self.lower_since = None
            self.qhist.clear()
            self.pred_q = 0
            self.last_util = 0.0
            self.risk = False
            self.risk_eta = None
            self.log("INFO", "Server restarted by admin. Accepting requests again.")
            cv.notify_all()

    # --------------------------------------------------------------- finish
    def _run_handler(self, job, cached=False):
        from booking import BizError
        try:
            return job.handler(cached)
        except BizError as e:
            return {"ok": False, "error": str(e)}
        except Exception as e:  # never let one bad request kill a worker
            return {"ok": False, "error": "Internal error: %s" % e}

    def _finish(self, job, outcome, result=None):
        now = time.time()
        t, d = job.type, job.dev
        self.tot[t][outcome] += 1
        self.sec[t][outcome] += 1
        if outcome in ("ok", "cache"):
            d.ok[t] += 1
            if len(self.sec_lat) < 5000:
                self.sec_lat.append((now - job.t0) * 1000)
            good = not (result and result.get("ok") is False)
            if t == "B" and good:
                d.locked = min(d.locked + 1, 100000)
            if t == "P":
                if result and result.get("_nomoney"):
                    pass                                   # idempotent retry: no new charge
                elif result and result.get("_dup"):
                    self.money["double_n"] += 1            # naive double charge
                    self._stuck(job, now)
                elif good:
                    if d.locked > 0:
                        d.locked -= 1
                    self._debit(job)
                    self.money["confirmed_n"] += 1
                    self.money["confirmed_amt"] += job.amount
                elif job.debited:
                    self._stuck(job, now)
        else:
            if outcome in ("timeout", "crash", "down"):
                d.failed += 1
            elif outcome == "shed":
                d.shed += 1
            elif outcome == "blocked":
                d.blocked_n += 1
            if t == "P" and job.debited:
                self._stuck(job, now)                      # money taken, no ticket
        job.outcome = outcome
        job.result = result
        if job.event:
            job.event.set()

    def _stuck(self, job, now):
        self.money["stuck_n"] += 1
        self.money["stuck_amt"] += job.amount
        self.stuck.append((now, job.amount, job.ref))

    # -------------------------------------------------------------- workers
    def _worker(self, idx):
        while True:
            with cv:
                job = None
                while job is None:
                    now = time.time()
                    if idx < CFG["workers"] and not self.is_down(now):
                        job = self.sched.pop(now)
                        if job is not None and now > job.deadline:
                            self._finish(job, "timeout")
                            job = None
                            continue
                    if job is None:
                        cv.wait(0.2)
                epoch = self.epoch
            time.sleep(CFG["service_ms"][job.type] / 1000.0 * random.uniform(0.8, 1.2))
            with lock:
                if self.epoch != epoch:
                    self._finish(job, "crash")
                    continue
                res = self._run_handler(job) if job.handler else None
                self._finish(job, "ok", res)

    # ------------------------------------------------- overload prediction
    def _monitor(self):
        while True:
            time.sleep(0.25)
            now = time.time()
            with lock:
                if self.crashed:
                    continue          # a crashed server does nothing until restarted
                q = self.sched.n
                cap = self.capacity()
                self.qhist.append((now, q))
                while self.qhist and self.qhist[0][0] < now - 2.0:
                    self.qhist.popleft()
                t0, q0 = self.qhist[0]
                slope = (q - q0) / (now - t0) if now - t0 > 0.5 else 0.0
                self.pred_q = max(0, int(q + slope * 5))
                # ---- crash risk: can the queue actually reach the crash point? ----
                cq = CFG["crash_queue"]
                possible = (not CFG["algorithm"]) or CFG["queue_cap"] >= cq
                risky = possible and (q >= 0.5 * cq or (self.pred_q >= cq and q >= 0.25 * cq))
                self.risk_eta = round((cq - q) / slope, 1) if risky and slope > 0 else None
                if risky and not self.risk:
                    self.log("ALERT", "CRASH WARNING: queue %d of %d and growing%s. Server is about to crash."
                             % (q, cq, (" ~%+d/s, crash expected in about %.0f s" % (slope, self.risk_eta)) if self.risk_eta else ""))
                elif self.risk and not risky:
                    self.log("INFO", "Crash risk cleared. Queue %d of %d." % (q, cq))
                self.risk = risky
                wait_now, wait_pred = q / cap, self.pred_q / cap
                level = max(wait_now, wait_pred)
                util = self.last_util
                if level < 0.5 and util < 0.85:
                    target = "NORMAL"
                elif level < 2.5 and util < 1.4:
                    target = "DEGRADED"
                else:
                    target = "CRITICAL"
                cur, tgt = MODES.index(self.mode), MODES.index(target)
                tag = "" if CFG["algorithm"] else " (algorithm OFF: no action taken)"
                if tgt > cur:
                    if wait_now < 0.5 and wait_pred >= 0.5:
                        self.log("WARN", "Early warning: queue predicted to reach %d in 5 s (now %d). Switching to %s%s."
                                 % (self.pred_q, q, target, tag))
                    else:
                        self.log("WARN", "Overload: queue %d (wait %.1f s), demand %.0f%% of capacity. Switching to %s%s."
                                 % (q, wait_now, util * 100, target, tag))
                    self.mode = target
                    self.lower_since = None
                elif tgt < cur:
                    if self.lower_since is None:
                        self.lower_since = now
                    elif now - self.lower_since >= 3.0:
                        self.mode = MODES[cur - 1]
                        self.lower_since = now
                        self.log("INFO", "Load easing. Mode now %s." % self.mode)
                else:
                    self.lower_since = None

    def health(self):
        if self.crashed:
            return "CRASHED"
        if self.risk:
            return "CRASH RISK"
        return self.mode

    # -------------------------------------------------------------- metrics
    def _metrics(self):
        while True:
            time.sleep(1.0)
            now = time.time()
            with lock:
                sec, lat = self.sec, sorted(self.sec_lat)
                self.sec, self.sec_lat = _zero(), []
                recv = {t: sec[t]["recv"] for t in TYPES}
                served = {t: sec[t]["ok"] + sec[t]["cache"] for t in TYPES}
                failed = sum(sec[t]["timeout"] + sec[t]["crash"] + sec[t]["down"] for t in TYPES)
                blocked = sum(sec[t]["blocked"] for t in TYPES)
                down = sum(sec[t]["down"] for t in TYPES)
                self.last_util = 0.0 if self.crashed else (sum(recv.values()) - blocked - down) / self.capacity()
                self.series.append({
                    "t": hms(now), "recv": recv, "served": served, "failed": failed,
                    "shed": sum(sec[t]["shed"] for t in TYPES), "blocked": blocked,
                    "cache": sum(sec[t]["cache"] for t in TYPES),
                    "p50": round(lat[len(lat) // 2]) if lat else 0,
                    "p95": round(lat[int(len(lat) * 0.95)]) if lat else 0,
                    "q": self.sched.n, "pred": self.pred_q, "health": self.health(),
                    "cap": round(self.capacity()),
                    "pay_ok": sec["P"]["ok"],
                    "pay_fail": sec["P"]["timeout"] + sec["P"]["crash"] + sec["P"]["down"],
                })

    # ----------------------------------------------------- refund reconciler
    def _reconciler(self):
        while True:
            time.sleep(1.0)
            now = time.time()
            with lock:
                if not CFG["algorithm"] or not self.stuck:
                    continue
                n, amt = 0, 0.0
                while self.stuck and self.stuck[0][0] < now - 4.0 and n < 400:
                    _, a, ref = self.stuck.popleft()
                    n += 1
                    amt += a
                    b = self.store.bookings.get(ref) if ref else None
                    if b:
                        b["refunds"] += 1
                        if b["status"] == "PAYMENT_PENDING":
                            b["status"] = "REFUNDED"
                            self.store.inv[(b["train"], b["cls"], b["quota"])] += len(b["passengers"])
                if n:
                    m = self.money
                    m["stuck_n"] -= n
                    m["stuck_amt"] -= amt
                    m["refunded_n"] += n
                    m["refunded_amt"] += amt
                    self.log("MONEY", "Auto-refund: %d stuck payments reversed (Rs %s)." % (n, rupees(amt)))

    # ---------------------------------------------------- simulated crowd
    def start_rush(self, users, delay=5.0, ramp=4.0):
        with lock:
            self.rush = (time.time() + delay, int(users), ramp)
            self.log("INFO", "Tatkal rush scheduled: %d simulated users arrive in %ds." % (users, delay))

    def stop_crowd(self):
        with lock:
            self.rush = None
            self.log("INFO", "Simulated crowd stopped.")

    def crowd_users(self, now=None):
        if not self.rush:
            return 0
        now = now or time.time()
        start, users, ramp = self.rush
        if now < start:
            return 0
        return int(min(users, users * (now - start) / ramp))

    def _crowd_gen(self):
        while True:
            time.sleep(0.1)
            users = self.crowd_users()
            if users <= 0:
                continue
            lam = users * CFG["crowd_rate"] * 0.1 + self.crowd_carry
            n = int(lam)
            self.crowd_carry = lam - n
            for _ in range(n):
                r, acc, typ = random.random(), 0.0, "S"
                for t, p in CROWD_MIX:
                    acc += p
                    if r <= acc:
                        typ = t
                        break
                amt = random.choice((455, 640, 815, 1185, 1490, 2210, 2785)) if typ == "P" else 0
                self.submit(Job(typ, self.crowd, amount=amt))

    # ------------------------------------------------------------ snapshot
    def snapshot(self):
        now = time.time()
        with lock:
            devs = []
            for d in sorted(self.devices.values(), key=lambda x: -x.last_seen):
                if now - d.last_seen > 600:
                    continue
                devs.append(self._dev_json(d, now))
            m = dict(self.money)
            pay_total = m["confirmed_n"] + m["stuck_n"] + m["refunded_n"]
            rush = None
            if self.rush:
                rush = {"starts_in": max(0, round(self.rush[0] - now, 1)), "users": self.rush[1],
                        "active": self.crowd_users(now)}
            return {
                "now": hms(now), "uptime": int(now - self.started), "url": self.url,
                "cfg": {"algorithm": CFG["algorithm"], "workers": CFG["workers"],
                        "bot_threshold": CFG["bot_threshold"], "crash_queue": CFG["crash_queue"],
                        "queue_cap": CFG["queue_cap"], "deadline_s": CFG["deadline_s"],
                        "service_ms": CFG["service_ms"]},
                "health": self.health(), "mode": self.mode,
                "crashed": self.crashed, "crash_info": self.crash_info,
                "risk": self.risk, "risk_eta": self.risk_eta,
                "queue": self.sched.n, "queue_by": dict(self.sched.count), "pred": self.pred_q,
                "capacity": round(self.capacity()), "crashes": self.crashes,
                "totals": self.tot, "money": m,
                "pay_success": round(100.0 * m["confirmed_n"] / pay_total, 1) if pay_total else None,
                "devices": devs, "crowd": self._dev_json(self.crowd, now), "rush": rush,
                "series": list(self.series)[-120:], "events": list(self.events)[:60],
            }

    def _dev_json(self, d, now):
        return {"id": d.id, "name": d.name, "kind": d.kind, "sent": d.sent, "ok": d.ok,
                "failed": d.failed, "shed": d.shed, "blocked_n": d.blocked_n,
                "rate": round(d.rate(now), 1), "peak": round(d.peak_rate, 1),
                "score": round(d.score), "parts": d.parts, "status": self.status_of(d),
                "locked": d.locked, "seen": round(now - d.last_seen)}

    # ------------------------------------------------------------- control
    def set_algorithm(self, on):
        with lock:
            if CFG["algorithm"] == on:
                return
            CFG["algorithm"] = on
            self.sched.rebuild()
            if on:
                self.log("ALGO", "Smart Tatkal Protection switched ON.")
            else:
                for d in self.devices.values():
                    d.blocked = False
                self.log("ALGO", "Algorithm switched OFF. Server is now plain first-come-first-served.")
            cv.notify_all()

    def unblock(self, did):
        with lock:
            d = self.devices.get(did)
            if d:
                d.blocked = False
                d.score = 0.0
                d.times.clear()
                d.gaps.clear()
                d.recent_skip.clear()
                self.log("INFO", "Device '%s' removed from blocklist by admin." % d.name)
