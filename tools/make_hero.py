"""Builds the inline hero SVG (scenery + animated steam train) and injects it into static/index.html."""
import os, re

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "static")


def wheel(cx, cy, r, spokes=True, cls="wh"):
    s = '<g class="%s"><circle cx="%s" cy="%s" r="%s" fill="#15120e" stroke="#e8b13a" stroke-width="%s"/>' % (
        cls, cx, cy, r, 1.6 if r > 8 else 1)
    if spokes:
        for a in (0, 45, 90, 135):
            s += '<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="#e8b13a" stroke-width="%s" transform="rotate(%d %s %s)"/>' % (
                cx - r + 2, cy, cx + r - 2, cy, 1.4 if r > 8 else 0.9, a, cx, cy)
    s += '<circle cx="%s" cy="%s" r="%s" fill="#e8b13a"/></g>' % (cx, cy, max(1.5, r / 5))
    return s


def coach(x, y):
    w = 150
    s = '<g transform="translate(%d %d)">' % (x, y)
    s += '<path d="M2 8 Q75 -4 148 8 V12 H2Z" fill="#0a4f4a"/>'                 # curved roof
    s += '<rect x="0" y="10" width="%d" height="36" rx="3" fill="#13807a"/>' % w   # teal body (site colour)
    s += '<rect x="0" y="34" width="%d" height="3" fill="#f0c27a"/>' % w           # soft marigold line
    s += "".join('<rect x="%d" y="16" width="14" height="13" rx="2" fill="#fbe7bd" opacity=".95"/>' % (10 + 22 * k) for k in range(6))
    s += '<rect x="138" y="14" width="8" height="20" fill="#0d625d"/>'
    s += wheel(24, 50, 7) + wheel(44, 50, 7) + wheel(106, 50, 7) + wheel(126, 50, 7)
    s += "</g>"
    return s


def loco(x, y):
    s = '<g transform="translate(%d %d)">' % (x, y)
    # tender
    s += '<rect x="-68" y="26" width="62" height="34" rx="3" fill="#17503f"/><rect x="-68" y="22" width="62" height="6" fill="#151a17"/>'
    s += '<rect x="-68" y="44" width="62" height="3" fill="#e8b13a"/>'
    s += wheel(-52, 68, 9) + wheel(-22, 68, 9)
    # cab
    s += '<path d="M-6 2 H62 V9 H-6Z" fill="#151a17"/><path d="M0 8 H56 V60 H0Z" fill="#17503f"/>'
    s += '<rect x="12" y="16" width="30" height="20" rx="3" fill="#f3d48a" opacity=".9"/>'
    # boiler, bands, dome, chimney, smokebox
    s += '<rect x="56" y="24" width="116" height="34" rx="5" fill="#1d6a52"/>'
    s += "".join('<rect x="%d" y="24" width="3" height="34" fill="#e8b13a"/>' % bx for bx in (78, 106, 134))
    s += '<path d="M92 24 a13 12 0 0 1 26 0Z" fill="#e8b13a"/>'
    s += '<path d="M145 24 V6 H139 V0 H167 V6 H161 V24Z" fill="#151a17"/>'
    s += '<rect x="166" y="20" width="16" height="42" rx="4" fill="#151a17"/>'
    s += '<rect x="0" y="58" width="196" height="5" fill="#151a17"/>'
    # wheels, rod, cowcatcher, lamp
    s += wheel(74, 64, 14) + wheel(106, 64, 14) + wheel(138, 64, 14) + wheel(174, 70, 8)
    s += '<rect class="rod" x="72" y="66" width="68" height="3" rx="1.5" fill="#d9d2c0"/>'
    s += '<path d="M180 62 L202 78 H176Z" fill="#b5533a"/>'
    s += '<circle cx="190" cy="28" r="44" fill="url(#lamp)"/><circle cx="186" cy="28" r="4.5" fill="#fffbe8"/>'
    # steam puffs from the chimney
    s += '<g class="puffs">' + "".join(
        '<circle cx="153" cy="-2" r="10" style="animation-delay:%.2fs"/>' % (k * 0.22) for k in range(7)) + "</g>"
    s += "</g>"
    return s


# ---------------- Indian skyline (distant silhouettes) ----------------
SIL = "#d99c76"          # mid-layer monuments (saffron-orange)


def taj(x, y, k=1.0):
    g = '<g transform="translate(%d %d) scale(%s)">' % (x, y, k)
    g += '<rect x="-132" y="-12" width="264" height="12"/>'                                   # plinth
    for mx in (-118, 118, -96, 96):                                                           # minarets
        h = 118 if abs(mx) == 118 else 104
        g += '<path d="M%d 0 L%d %d L%d %d L%d 0Z"/>' % (mx - 5, mx - 3.5, -h, mx + 3.5, -h, mx + 5)
        for by in (-h * .35, -h * .7, -h):
            g += '<rect x="%d" y="%d" width="12" height="3"/>' % (mx - 6, by)
        g += '<path d="M%d %d q6 -12 12 0Z"/><rect x="%d" y="%d" width="1.5" height="6"/>' % (mx - 6, -h, mx - .75, -h - 18)
    g += '<path d="M-64 -12 V-66 L-56 -74 H56 L64 -66 V-12Z"/>'                                 # main hall
    g += '<path d="M-30 -74 H30 V-82 H-30Z"/>'                                                 # drum
    g += '<path d="M-34 -82 C-42 -108 -20 -126 0 -138 C20 -126 42 -108 34 -82Z"/>'             # onion dome
    g += '<rect x="-1" y="-156" width="2" height="20"/><circle cx="0" cy="-150" r="2.4"/>'
    for cx in (-46, 46):                                                                       # chhatris
        g += '<rect x="%d" y="-84" width="16" height="10"/><path d="M%d -84 C%d -96 %d -102 %d -104 C%d -102 %d -96 %d -84Z"/>' % (
            cx - 8, cx - 10, cx - 10, cx - 3, cx, cx + 3, cx + 10, cx + 10)
    g += '<path d="M-16 -12 V-46 Q0 -64 16 -46 V-12Z" fill="#f6e0c8" opacity=".55"/>'          # great arch
    return g + "</g>"


def gateway(x, y, k=1.0):
    g = '<g transform="translate(%d %d) scale(%s)">' % (x, y, k)
    g += '<path d="M-74 0 V-84 H74 V0Z"/><rect x="-80" y="-90" width="160" height="7"/>'
    for tx in (-74, -36, 28, 66):
        g += '<rect x="%d" y="-112" width="8" height="24"/><path d="M%d -112 q7 -14 14 0Z"/>' % (tx, tx - 3)
    g += '<rect x="-20" y="-104" width="40" height="16"/>'
    g += '<path d="M-24 0 V-52 A24 26 0 0 1 24 -52 V0Z" fill="#f6e0c8" opacity=".55"/>'
    for ax in (-56, 44):
        g += '<path d="M%d 0 V-26 A6 7 0 0 1 %d -26 V0Z" fill="#f6e0c8" opacity=".5"/>' % (ax, ax + 12)
    return g + "</g>"


def india_gate(x, y, k=1.0):
    g = '<g transform="translate(%d %d) scale(%s)">' % (x, y, k)
    g += '<path d="M-46 0 V-104 H46 V0Z"/><rect x="-50" y="-112" width="100" height="9"/>'
    g += '<rect x="-38" y="-122" width="76" height="11"/><rect x="-28" y="-130" width="56" height="9"/>'
    g += '<path d="M-20 -130 Q0 -142 20 -130Z"/>'
    g += '<path d="M-19 0 V-62 A19 20 0 0 1 19 -62 V0Z" fill="#f6e0c8" opacity=".55"/>'
    return g + "</g>"


def qutub(x, y, k=1.0):
    g = '<g transform="translate(%d %d) scale(%s)">' % (x, y, k)
    g += '<path d="M-14 0 L-6 -196 H6 L14 0Z"/>'
    for by, w in ((-58, 22), (-104, 18), (-142, 15), (-172, 12)):
        g += '<rect x="%d" y="%d" width="%d" height="4"/>' % (-w / 2 - 2, by, w + 4)
    g += '<path d="M-6 -196 Q0 -210 6 -196Z"/>'
    return g + "</g>"


def temple(x, y, k=1.0):
    g = '<g transform="translate(%d %d) scale(%s)">' % (x, y, k)
    g += '<path d="M-70 0 V-30 H40 V0Z"/>'                                                     # base
    g += '<path d="M-66 -30 L-40 -62 L-14 -30Z"/>'                                             # mandapa roof
    g += '<path d="M-6 -30 C-8 -80 -2 -120 18 -146 C38 -120 44 -80 42 -30Z"/>'                 # shikhara
    g += '<ellipse cx="18" cy="-148" rx="9" ry="4"/><path d="M15 -152 q3 -10 6 0Z"/>'
    g += '<rect x="17.3" y="-182" width="1.4" height="30"/>'
    g += '<path d="M18.7 -182 L38 -176 L18.7 -170Z" fill="#d9822b" opacity=".95"/>'          # temple flag
    return g + "</g>"


def charminar(x, y, k=1.0):
    g = '<g transform="translate(%d %d) scale(%s)">' % (x, y, k)
    g += '<path d="M-52 0 V-78 H52 V0Z"/><rect x="-56" y="-86" width="112" height="8"/>'
    for mx in (-48, 48):
        g += '<path d="M%d 0 V-150 H%d V0Z"/>' % (mx - 7, mx + 7)
        for by in (-90, -118, -142):
            g += '<rect x="%d" y="%d" width="20" height="4"/>' % (mx - 10, by)
        g += '<path d="M%d -150 C%d -160 %d -168 %d -172 C%d -168 %d -160 %d -150Z"/>' % (mx - 8, mx - 8, mx - 3, mx, mx + 3, mx + 8, mx + 8)
    g += '<rect x="-34" y="-96" width="68" height="10"/>'
    g += '<path d="M-26 0 V-44 Q0 -76 26 -44 V0Z" fill="#f6e0c8" opacity=".55"/>'
    return g + "</g>"


def palm(x, y, k=1.0, flip=False):
    sx = -k if flip else k
    g = '<g transform="translate(%d %d) scale(%s %s)" fill="none" stroke="#6f4230" stroke-linecap="round">' % (x, y, sx, k)
    g += '<path d="M0 0 C6 -60 18 -120 34 -170" stroke-width="9"/>'
    for d in ("M34 -170 C10 -180 -20 -170 -40 -140", "M34 -170 C20 -200 -6 -206 -26 -196",
              "M34 -170 C56 -196 86 -196 104 -176", "M34 -170 C64 -170 90 -150 100 -122",
              "M34 -170 C40 -204 60 -218 78 -220", "M34 -170 C14 -150 0 -120 -6 -96"):
        g += '<path d="%s" stroke-width="7"/>' % d
    g += '<circle cx="30" cy="-162" r="7" fill="#6f4230" stroke="none"/></g>'
    return g


def kite(x, y, col, tail, k=1.0, cls="k1"):
    g = '<g transform="translate(%d %d) scale(%s)"><g class="kite %s">' % (x, y, k, cls)
    g += '<path d="M0 -22 L16 0 L0 26 L-16 0Z" fill="%s"/>' % col
    g += '<path d="M0 -22 V26 M-16 0 H16" stroke="rgba(0,0,0,.25)" stroke-width="1.2"/>'
    g += '<path d="M0 26 q-6 10 0 18 q6 8 0 16" fill="none" stroke="%s" stroke-width="2"/>' % tail
    g += '<path d="M-5 32 l5 4 l5 -4Z" fill="%s"/>' % tail
    g += '<path d="M0 26 L-120 260" stroke="rgba(255,255,255,.18)" stroke-width="1"/></g></g>'
    return g


def birds(x, y, cls):
    g = '<g transform="translate(%d %d)"><g class="birds %s" fill="none" stroke="#8a5a44" stroke-width="2.2" stroke-linecap="round">' % (x, y, cls)
    for bx, by, s in ((0, 0, 1), (22, 8, .8), (40, -6, .9), (14, -16, .7)):
        g += '<path d="M%s %s q%s %s %s 0 q%s %s %s 0"/>' % (bx, by, 5 * s, -6 * s, 10 * s, 5 * s, -6 * s, 10 * s)
    return g + "</g></g>"


skyline = ('<g fill="#ecc8a8" opacity=".9">' + temple(300, 336, .7) + charminar(560, 330, .6) + qutub(980, 330, .75)
           + gateway(1300, 330, .65) + india_gate(1560, 332, .7) + "</g>"
           + '<g class="skyline" fill="%s">' % SIL + qutub(150, 352, 1.0) + gateway(420, 348, .95)
           + taj(760, 344, 1.0) + india_gate(1030, 346, .95) + charminar(1250, 350, .9) + temple(1480, 350, 1.0) + "</g>")
# kept below y~165 so they are not cropped on wide screens, and in the gaps between monuments
sky_life = (kite(575, 196, "#13807a", "#f0c27a", .9, "k1") + kite(1150, 172, "#c46a8a", "#f3d39a", .8, "k2")
            + kite(286, 200, "#e39a4f", "#13807a", .7, "k3") + birds(880, 205, "b1") + birds(240, 238, "b2"))
palms = palm(70, 640, 1.25) + palm(1540, 640, 1.2, flip=True)

coaches = "".join(coach(x, 342) for x in (60, 216, 372, 528, 684, 840))
train = '<g class="train" id="heroTrain">' + coaches + loco(1064, 320) + "</g>"

svg = '''<svg class="hero-svg" viewBox="0 0 1600 640" preserveAspectRatio="xMidYMax slice" aria-hidden="true">
  <defs>
    <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fbf3e8"/><stop offset=".45" stop-color="#f8e1c6"/><stop offset=".78" stop-color="#f1c9a3"/><stop offset="1" stop-color="#e8b48e"/></linearGradient>
    <radialGradient id="sun" cx=".475" cy=".33" r=".32"><stop offset="0" stop-color="#fffaf0" stop-opacity="1"/><stop offset=".3" stop-color="#fbe6c8" stop-opacity=".5"/><stop offset="1" stop-color="#f6d7b0" stop-opacity="0"/></radialGradient>
    <linearGradient id="mist" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f6dcc2" stop-opacity="0"/><stop offset="1" stop-color="#f3d6ba" stop-opacity=".55"/></linearGradient>
    <radialGradient id="lamp" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#fff8dc"/><stop offset=".3" stop-color="#ffe9a8" stop-opacity=".6"/><stop offset="1" stop-color="#ffe9a8" stop-opacity="0"/></radialGradient>
    <radialGradient id="steamg" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#ffffff" stop-opacity=".95"/><stop offset=".6" stop-color="#eef0ec" stop-opacity=".6"/><stop offset="1" stop-color="#e6e8e3" stop-opacity="0"/></radialGradient>
  </defs>
  <rect width="1600" height="640" fill="url(#sky)"/><rect width="1600" height="640" fill="url(#sun)"/>
  <circle cx="760" cy="215" r="78" fill="#fdf1dc"/>
  ''' + sky_life + skyline + '''
  <path d="M0 400 L90 360 L210 352 L260 330 L400 326 L470 350 L560 340 L640 300 L780 296 L840 330 L960 336 L1040 312 L1180 308 L1240 340 L1380 344 L1450 318 L1600 316 V640 H0Z" fill="#e9bf9c" opacity=".8"/>
  <path d="M0 440 L120 400 L240 396 L330 420 L450 380 L600 376 L690 410 L820 402 L900 372 L1060 368 L1140 400 L1290 392 L1380 372 L1600 380 V640 H0Z" fill="#ddab88" opacity=".9"/>
  <rect y="360" width="1600" height="140" fill="url(#mist)"/>
  <path d="M0 500 Q300 450 600 490 T1200 480 T1600 470 V640 H0Z" fill="#cf9a78"/>
  <path d="M0 414 H1600 V640 H0Z M40 640 V520 A70 70 0 0 1 180 520 V640Z M240 640 V520 A70 70 0 0 1 380 520 V640Z M440 640 V520 A70 70 0 0 1 580 520 V640Z M640 640 V520 A70 70 0 0 1 780 520 V640Z M840 640 V520 A70 70 0 0 1 980 520 V640Z M1040 640 V520 A70 70 0 0 1 1180 520 V640Z M1240 640 V520 A70 70 0 0 1 1380 520 V640Z M1440 640 V520 A70 70 0 0 1 1580 520 V640Z" fill="#a8644c" fill-rule="evenodd"/>
  <rect x="0" y="398" width="1600" height="6" fill="#6e3a2a"/>
  <path d="''' + " ".join("M%d 398 v16" % x for x in range(10, 1600, 60)) + '''" stroke="#6e3a2a" stroke-width="2"/>
  ''' + train + '''
  <g fill="#7d4a36">
    <path d="M0 640 V470 q30 -60 60 -10 q20 -50 60 0 q30 -40 50 20 q30 -20 40 40 V640Z"/>
    <path d="M1600 640 V450 q-40 -70 -80 -10 q-30 -40 -60 10 q-40 -30 -50 40 q-30 10 -30 60 V640Z"/>
  </g>
  ''' + palms + '''
</svg>'''

idx = os.path.join(BASE, "index.html")
html = open(idx).read()
html = re.sub(r'<div class="hero">\s*(<svg class="hero-svg".*?</svg>\s*)?', '<div class="hero">\n    ' + svg.replace("\\", "\\\\") + "\n    ", html, count=1, flags=re.S)
open(idx, "w").write(html)
open(os.path.join(BASE, "hero.svg"), "w").write(svg.replace('class="hero-svg" ', 'xmlns="http://www.w3.org/2000/svg" '))
print("hero injected, svg chars:", len(svg))
