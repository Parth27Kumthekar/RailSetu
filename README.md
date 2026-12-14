# RailSetu: Smart Tatkal Overload Protection

A semester project that demonstrates how a railway booking server crashes under the 10:00 AM Tatkal rush, and how a smart admission-control algorithm keeps it alive, prioritises payments, blocks booking bots and makes sure no passenger loses money.

RailSetu is a fictional booking brand made for this demo. It is not affiliated with Indian Railways or IRCTC. Train schedules are **real** (see section 7); seat availability, fares and payments are simulated.

---

## 1. Run it (MacBook)

Needs only Python 3.8+ (already on macOS). No packages to install.

```bash
cd ~/Desktop/RailSetu
python3 server.py
```

You will see:

```
Phones (same Wi-Fi/hotspot):  http://192.168.x.x:8000
Admin dashboard (this laptop): http://localhost:8000/admin
```

* Open **http://localhost:8000/admin** on the laptop. The dashboard only opens on the laptop itself, so examiners' phones cannot flip the switch.
* Friends open the **Phones** URL in their phone browser. No app install is needed.
* If macOS asks *"Allow python3 to accept incoming connections?"*, click **Allow**.
* Port busy? Use `PORT=8080 python3 server.py`.

**Network:** put the laptop and all phones on the **same phone hotspot or Wi-Fi router**. College Wi-Fi usually blocks phone-to-laptop connections.

---

## 2. What is on each screen

### Phone (passenger website)
**Opening animation:** when the site opens (or is refreshed), steam billows across the screen with the RailSetu logo and the **train horn** (`static/train_horn.mp3`), then clears to reveal the site. The vintage steam train in the banner then rolls in once and stops, puffing steam. Phones block sound until the user taps, so on phones a **Tap to board** button appears and the horn plays on tap.

| Screen | What it does |
|---|---|
| Login | Enter your name. The name appears on the admin dashboard. |
| Book Ticket | From / To / date / class / quota (General, **Tatkal**, Ladies, Senior Citizen) |
| Train list | Trains, running days, timings, availability (`AVL 30` / `REGRET`), fare |
| Passenger details | Up to 4 passengers for Tatkal, mobile number |
| Payment | Seats held for 5 min, fare breakup, UPI / card / net banking (fake) |
| Ticket | Electronic Reservation Slip with PNR and coach/berth |
| Waiting room | Under heavy load: "Position in queue: 179, retrying in 3 s" |
| My Bookings | Status of each booking, including *payment pending* and *refunded* |
| **Test Mode** | Number of search / booking / payment requests, **send speed** (req/s), pattern **Natural** (human) or **Automated** (script), Send / Stop, live results and the device's status (NORMAL / SUSPICIOUS / BLOCKED) |

### Laptop (admin dashboard)
* **Smart Tatkal Protection ON / OFF** switch
* Server health: `NORMAL`, `DEGRADED`, `CRITICAL`, `CRASH RISK` or `SERVER CRASHED`
* **Crash warning:** when the queue is heading for the crash point, an amber banner shows *"SERVER ABOUT TO CRASH (~7 s)"* and the **alarm sound** (`static/amber_alert.mp3`) plays in a loop
* **Crash banner:** after a crash the server stops serving completely. A red banner shows what was lost, with a **Restart server** button. Phones show *"Service temporarily unavailable"*
* The alarm is always on. Browsers only allow sound after one click on the page, so click anywhere on the dashboard once before the demo. Any click works, for example pressing "Start 10:00 rush"
* Controls: allocated workers (the limited CPU), bot threshold, crash point, **Start 10:00 rush** (simulated crowd)
* Live KPIs: incoming / served / failed req/s, queue and 5-second prediction, p95 latency, payment success, crash count
* Charts: traffic vs capacity, queue vs crash point, response time (red bands = server down)
* **A. Request breakdown**: search / booking / payment, with served, cached, timed out, lost in crash, asked to wait and blocked counts
* **B. Connected devices**: each phone by name, request counts, req/s, bot score, status, Unblock button
* **C. Priority queue**: queue by type, priority formula, share of capacity given to each type
* **D. Money safety**: debited, confirmed, **stuck payments in rupees**, auto-refunded, double charges
* Event log

---

## 3. Demo script (about 5 minutes)

1. **Setup:** laptop runs the server, admin dashboard on the projector. Two friends log in on their phones: *Rahul* (normal user) and *Agent* (attacker).
2. **Algorithm OFF:**
   * Click **Start 10:00 rush** (300 users). Phones show the red *"Tatkal window opens in 00:05"* banner.
   * Agent: Test Mode, speed **300**, pattern **Automated**, Send.
   * Examiner tries to book a ticket on Rahul's phone.
   * About 7 s before the crash, the **amber warning banner and alarm** go off.
   * Result: queue crosses the crash line, **SERVER CRASHED**, the server stops serving everyone, the examiner's payment fails with *"amount may have been debited"*, and **stuck payments** climb into lakhs of rupees. Agent's row shows ATTACK, but nothing stops it.
3. Click **Restart server** on the red banner, then **flip the switch ON** (no reset). Alternative: flip it ON while the alarm is ringing and the crash never happens.
   * Stuck payments are **auto-refunded** within seconds.
   * Agent's phone turns **BLOCKED** and the log says *"blocked as agent attack: 310 req/s > threshold 100"*.
   * Health stays DEGRADED / CRITICAL but never DOWN. Searches come from cache, bookings get a waiting room with a queue position, payments go first.
   * The examiner books again and gets a **PNR**.
4. Optional: hand the attacker phone to an examiner and let them try to break it.

Use **Reset all** between rehearsals.

---

## 4. How the algorithm works

### Limited server (how a fast M4 Pro is made to overload)
The server has a fixed pool of **worker "cores"** (default 4). Each request holds a worker for a fixed service time (search 25 ms, booking 50 ms, payment 80 ms), so capacity is about **80 req/s** regardless of how fast the laptop is. That makes the overload reproducible. Change the workers on the dashboard to change capacity.

### Algorithm OFF: naive server
* One first-come-first-served queue with no limit
* Payment money is taken the moment the request arrives
* When the queue reaches half the crash point and is still growing, the dashboard raises a **crash warning** with an estimated time to crash
* When more than 900 requests pile up the server **crashes** and **stops serving** until an admin presses Restart: all pending requests are lost, and debited payments become **stuck**
* Retrying a payment charges again (no idempotency)

### Algorithm ON: Smart Tatkal Protection
1. **Dynamic priority score** (recalculated every time a worker picks the next request):
   ```
   priority = type weight      (payment 60, booking 35, search 10)
            + journey bonus    (+25 if this user already has a seat locked / was in the waiting room)
            + aging            (+8 for every second waited, so nothing starves)
            - suspicion        (-50 if the device's bot score >= 40)
   ```
2. **Overload prediction:** queue length is measured four times a second, its trend is extrapolated **5 seconds ahead**, and protection mode switches *before* the crash:
   `NORMAL` -> `DEGRADED` -> `CRITICAL` (steps down again after 3 s of calm).
3. **Load shedding with a waiting room:** if a booking/search would wait more than 2 s, the user gets *"position #N, retry in X s"* instead of a timeout. A **waiting-room token** lets them in first on retry.
4. **Search cache:** under load, availability is served from memory without using a worker.
5. **Bot / agent detection:** each device gets a **bot score (0-100)**:
   | Signal | Points |
   |---|---|
   | Requests/sec above threshold (default 100): agent attack | 85 |
   | Below threshold | up to 50, proportional |
   | Machine-regular timing (low variation between requests) | up to 25 |
   | Skipped steps (book without searching, pay without a locked seat) | up to 15 |

   Score >= 40: **suspicious**, low priority. Score >= 80: **blocked** (admin can unblock).
6. **Money safety:**
   * the seat is locked before payment
   * money is debited only when the payment is actually processed
   * **idempotency key**: retrying the same payment never charges twice
   * **auto-refund reconciler**: any stuck payment is reversed within about 4 s

---

## 5. Files

```
RailSetu/
  server.py        HTTP server and API routes (start here)
  engine.py        scheduler, priority algorithm, prediction, bot detection, money safety
  booking.py       trains search, seat lock, fares, PNR, idempotent payment
  data.py          loads the real timetable, station search, classes, quotas
  live.py          optional live schedules from the RailRadar API (cached, with offline fallback)
  data/timetable.json.gz   2,294 real reserved trains and 7,334 stations (datameet, CC0)
  static/          phone website (index.html, app.js, app.css) and dashboard (admin.*)
  tools/test_backend.py   automated OFF vs ON test from the command line
  tools/build_timetable.py   rebuilds data/timetable.json.gz from the datameet dataset
  tools/make_hero.py      regenerates the animated banner illustration inside index.html
```

Command-line test (with the server running in another terminal):
```bash
python3 tools/test_backend.py
```

Last measured result (300-user crowd + one bot phone at 300 req/s, 30 s):

| | Algorithm OFF | Algorithm ON |
|---|---|---|
| Server crashes | crashes and stays down | 0 |
| Payment success | ~22% | 100% |
| Stuck payments | ~534 (about Rs 7 lakh) | 0 |
| Bot phone | not stopped | blocked within ~1 s |

---

## 6. Honest notes for the report / viva
* Each technique (priority queues, load shedding, rate limiting, idempotency, waiting rooms) exists in industry. The contribution is **combining them into one design built for the Tatkal problem**, with a dynamic priority score, crash prediction and Tatkal-agent detection, and **measuring** the difference.
* The limited server is a capacity model (fixed workers and service times), not a real CPU limit. It makes results repeatable.
* In Test Mode, a phone sends requests in small batches every 100 ms. The server treats each request in a batch as independent and uses the request timestamps for detection.
* The "10:00 rush" crowd is simulated inside the server, and bot detection does not apply to it.

---

## 7. Real train schedules

### Offline real timetable (default)
* **2,294 reserved trains and 7,334 stations** of Indian Railways, from the open
  [datameet/railways](https://github.com/datameet/railways) dataset (CC0 licence, collected in 2016).
* Bundled in `data/timetable.json.gz`, so it works with **no internet**. That matters on a phone hotspot and under heavy load.
* Station codes renamed since 2016 are updated (e.g. Mumbai CST is now `CSMT`).
* **Station search** in the From / To boxes is forgiving. Tapping a box shows popular stations. Typing a city ("pune") lists the main station and the other stations within ~25 km (Shivajinagar, Khadki, ...). Old and new city names both work (Bengaluru/Bangalore, Prayagraj/Allahabad), and spelling mistakes ("pnue", "nashk") still find the station. Goods yards and cabins where no train stops are hidden.
* Limits: timings are as of 2016, so trains introduced later (e.g. Vande Bharat) are missing. Running days are not in the dataset.
* Distances are estimated from station coordinates. Bad coordinates are filtered out, and odd values are replaced by the route median.

To rebuild from the source:
```bash
git clone --depth 1 https://github.com/datameet/railways.git /tmp/dmr
python3 tools/build_timetable.py /tmp/dmr
```

### Live schedules (optional, RailRadar API)
1. Create a free account at https://railradar.in/signup?redirect=/developers (no card needed; the free plan gives **100 requests/month**).
2. On the admin dashboard, under **Train schedules**, choose **Live (RailRadar API)**, paste the key and press **Apply**.
3. Phone searches now return current trains, timings, running days and distances. The dashboard shows API calls used and any errors.

How it is kept safe for the demo:
* Only real passenger searches call the API. Load-test traffic never does.
* Each route and date is **cached for 6 hours**, so a whole demo uses only a handful of requests.
* The API is called **outside the server's processing lock**, so a slow API never freezes the server.
* If the API fails (no internet, wrong key, quota used up), search **falls back to the offline timetable** automatically, and the dashboard shows why.
* The key is saved in `data/live_config.json` on your laptop. Don't share that file.

Seat availability and fares remain simulated in both modes, because there is no public source for live seat counts.
