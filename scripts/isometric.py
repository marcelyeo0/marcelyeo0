#!/usr/bin/env python3
"""Génère une carte SVG isométrique des contributions GitHub (style "Isometric Contributions").

Usage :
    GH_TOKEN=xxx python scripts/isometric.py USERNAME --out dist/
    python scripts/isometric.py --demo --out dist/     # données fictives, pour tester

Produit iso-light.svg, iso-dark.svg et iso-purple.svg (--lang en|fr). Aucune dépendance externe.
"""
import argparse
import json
import math
import os
import random
import urllib.request
from datetime import date, timedelta
from pathlib import Path

MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin",
        "juil.", "août", "sept.", "oct.", "nov.", "déc."]

THEMES = {
    "purple": {
        "bg": "#0f0c29", "border": "#302b63", "header": "#1a1640",
        "text": "#ffffff", "muted": "#a7a3c9", "accent": "#2cb67d",
        "empty": "#25214f",
        "levels": ["#25214f", "#1d4d3f", "#1f7a55", "#2cb67d", "#5ef0a8"],
    },
    "light": {
        "bg": "#ffffff", "border": "#d0d7de", "header": "#f6f8fa",
        "text": "#1f2328", "muted": "#656d76", "accent": "#1a7f37",
        "empty": "#ebedf0",
        "levels": ["#ebedf0", "#d6e685", "#8cc665", "#44a340", "#1e6823"],
    },
    "dark": {
        "bg": "#0d1117", "border": "#30363d", "header": "#161b22",
        "text": "#e6edf3", "muted": "#8b949e", "accent": "#3fb950",
        "empty": "#21262d",
        "levels": ["#21262d", "#0e4429", "#006d32", "#26a641", "#39d353"],
    },
}

LABELS = {
    "en": {"title": "{n} contributions in the last year", "total": "1 year total",
           "busiest": "Busiest day", "longest": "Longest streak", "current": "Current streak",
           "contrib": "contributions", "days": "days",
           "months": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]},
    "fr": {"title": "{n} contributions sur la dernière année", "total": "Total sur 1 an",
           "busiest": "Jour le plus actif", "longest": "Plus longue série", "current": "Série en cours",
           "contrib": "contributions", "days": "jours", "months": MOIS},
}
L = LABELS["fr"]

QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}"""


# ---------------------------------------------------------------- données
def fetch(login: str, token: str):
    body = json.dumps({"query": QUERY, "variables": {"login": login}}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql", data=body,
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "isometric-card"})
    with urllib.request.urlopen(req, timeout=30) as r:
        payload = json.load(r)
    if "errors" in payload:
        raise SystemExit(f"Erreur GraphQL : {payload['errors']}")
    cal = payload["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    weeks = [[(date.fromisoformat(d["date"]), d["contributionCount"])
              for d in w["contributionDays"]] for w in cal["weeks"]]
    return weeks


def demo_data():
    random.seed(7)
    end = date.today()
    start = end - timedelta(days=364)
    start -= timedelta(days=(start.weekday() + 1) % 7)  # semaine commence le dimanche
    weeks, cur, week = [], start, []
    while cur <= end:
        busy = 0.55 + 0.4 * math.sin(cur.toordinal() / 40)
        n = 0 if random.random() > busy else int(random.expovariate(1 / 6)) + 1
        week.append((cur, n))
        if len(week) == 7:
            weeks.append(week)
            week = []
        cur += timedelta(days=1)
    if week:
        weeks.append(week)
    return weeks


# ---------------------------------------------------------------- stats
def stats(weeks):
    days = [d for w in weeks for d in w]
    total = sum(n for _, n in days)
    busiest = max(days, key=lambda x: x[1])

    best, best_rng, run, run_start = 0, None, 0, None
    for dt, n in days:
        if n > 0:
            run_start = dt if run == 0 else run_start
            run += 1
            if run > best:
                best, best_rng = run, (run_start, dt)
        else:
            run = 0

    # série en cours : aujourd'hui vide n'interrompt pas la série (comme GitHub)
    cur, cur_rng = 0, None
    seq = list(reversed(days))
    if seq and seq[0][1] == 0:
        seq = seq[1:]
    for dt, n in seq:
        if n == 0:
            break
        cur += 1
        cur_rng = (dt, cur_rng[1] if cur_rng else dt)
    return {
        "total": total, "first": days[0][0], "last": days[-1][0],
        "busiest": busiest, "best": best, "best_rng": best_rng,
        "cur": cur, "cur_rng": cur_rng,
    }


def fmt(n):
    return f"{n:,}".replace(",", "\u202f" if L is LABELS["fr"] else ",")


def fdate(d, year=False):
    if L is LABELS["en"]:
        s = f"{L['months'][d.month - 1]} {d.day}"
        return f"{s}, {d.year}" if year else s
    s = f"{d.day} {MOIS[d.month - 1]}"
    return f"{s} {d.year}" if year else s


def frange(rng):
    return f"{fdate(rng[0])} — {fdate(rng[1])}" if rng else "—"


# ---------------------------------------------------------------- rendu
def shade(hex_color, f):
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(c * f))) for c in (r, g, b))


def level(n, mx):
    if n == 0:
        return 0
    q = min(n / mx, 1)
    return 1 if q <= .25 else 2 if q <= .5 else 3 if q <= .75 else 4


def render(weeks, st, theme, login):
    t = THEMES[theme]
    s = 14                                   # taille d'une case
    a, b = s * math.cos(math.pi / 6), s * math.sin(math.pi / 6)
    H = 90                                   # hauteur max d'une barre
    W, header = 860, 46
    ox = 30 + 7 * a
    oy = header + 30 + H
    nweeks = len(weeks)
    height = int(oy + (nweeks + 7) * b + 40)
    # échelle robuste : un jour exceptionnel ne doit pas écraser tout le reste
    nz = sorted(n for w in weeks for _, n in w if n)
    p90 = nz[int(.9 * (len(nz) - 1))] if nz else 1
    mx = max(1, min(st["busiest"][1], p90 * 2))

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{height}" '
           f'viewBox="0 0 {W} {height}" font-family="-apple-system,BlinkMacSystemFont,'
           f'Segoe UI,Helvetica,Arial,sans-serif">',
           "<style>",
           ".c{animation:up .7s cubic-bezier(.2,.8,.2,1) both}",
           "@keyframes up{from{opacity:0;transform:translateY(-18px)}to{opacity:1;transform:none}}",
           ".f{animation:fade .8s ease-out both}",
           "@keyframes fade{from{opacity:0}to{opacity:1}}",
           "</style>",
           f'<rect x=".5" y=".5" width="{W - 1}" height="{height - 1}" rx="6" '
           f'fill="{t["bg"]}" stroke="{t["border"]}"/>',
           f'<path d="M.5 {header}V6.5a6 6 0 0 1 6-6h{W - 13}a6 6 0 0 1 6 6V{header}Z" '
           f'fill="{t["header"]}" stroke="{t["border"]}"/>',
           f'<text x="20" y="29" font-size="17" font-weight="600" fill="{t["text"]}">'
           + L["title"].format(n=fmt(st["total"])) + "</text>",
           f'<text x="{W - 20}" y="29" font-size="13" text-anchor="end" '
           f'fill="{t["muted"]}">@{login}</text>']

    # cases, de l'arrière vers l'avant
    cells = [(wi, di, n) for wi, w in enumerate(weeks) for di, (_, n) in enumerate(w)]
    cells.sort(key=lambda c: (c[0] + c[1], c[0]))
    for wi, di, n in cells:
        x = ox + (wi - di) * a
        y = oy + (wi + di) * b
        lv = level(n, mx)
        top = t["levels"][lv] if n else t["empty"]
        h = (6 + (H - 6) * min(n / mx, 1) ** 0.6 + (8 if n > mx else 0)) if n else 2
        pts = lambda P: " ".join(f"{px:.1f},{py:.1f}" for px, py in P)
        topf = [(x, y - h), (x + a, y + b - h), (x, y + 2 * b - h), (x - a, y + b - h)]
        left = [(x - a, y + b - h), (x, y + 2 * b - h), (x, y + 2 * b), (x - a, y + b)]
        right = [(x, y + 2 * b - h), (x + a, y + b - h), (x + a, y + b), (x, y + 2 * b)]
        delay = wi * 0.025
        out.append(f'<g class="c" style="animation-delay:{delay:.2f}s">'
                   f'<polygon points="{pts(left)}" fill="{shade(top, .82)}"/>'
                   f'<polygon points="{pts(right)}" fill="{shade(top, .68)}"/>'
                   f'<polygon points="{pts(topf)}" fill="{top}"/></g>')

    def stat(x, y, anchor, label, big, unit, sub):
        big = str(big)
        ax = "end" if anchor == "r" else "start"
        out.append(f'<g class="f" style="animation-delay:1.2s">'
                   f'<text x="{x}" y="{y}" font-size="15" fill="{t["muted"]}" '
                   f'text-anchor="{ax}">{label}</text>')
        if anchor == "r":
            out.append(f'<text x="{x - 8}" y="{y + 46}" font-size="48" font-weight="700" '
                       f'fill="{t["accent"]}" text-anchor="end">{big}</text>'
                       f'<text x="{x}" y="{y + 26}" font-size="16" fill="{t["text"]}">{unit}</text>'
                       f'<text x="{x}" y="{y + 46}" font-size="13" fill="{t["muted"]}">{sub}</text>')
        else:
            bw = 29 * len(big)
            out.append(f'<text x="{x}" y="{y + 46}" font-size="48" font-weight="700" '
                       f'fill="{t["accent"]}">{big}</text>'
                       f'<text x="{x + bw + 8}" y="{y + 26}" font-size="16" fill="{t["text"]}">{unit}</text>'
                       f'<text x="{x + bw + 8}" y="{y + 46}" font-size="13" fill="{t["muted"]}">{sub}</text>')
        out.append("</g>")

    total = fmt(st["total"])
    stat(W - 250, header + 40, "r", L["total"], total, L["contrib"],
         f'{fdate(st["first"], True)} — {fdate(st["last"], True)}')
    bd, bn = st["busiest"]
    stat(W - 250, header + 140, "r", L["busiest"], bn, L["contrib"], fdate(bd, True))
    y0 = height - 190
    stat(30, y0, "l", L["longest"], st["best"], L["days"], frange(st["best_rng"]))
    stat(30, y0 + 95, "l", L["current"], st["cur"], L["days"], frange(st["cur_rng"]))

    out.append("</svg>")
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("login", nargs="?", default="demo")
    p.add_argument("--out", default="dist")
    p.add_argument("--demo", action="store_true")
    p.add_argument("--lang", choices=LABELS, default="fr")
    args = p.parse_args()
    global L
    L = LABELS[args.lang]

    if args.demo:
        weeks = demo_data()
    else:
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if not token:
            raise SystemExit("Définis GH_TOKEN (token GitHub avec read:user).")
        weeks = fetch(args.login, token)

    st = stats(weeks)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for theme in THEMES:
        (out / f"iso-{theme}.svg").write_text(render(weeks, st, theme, args.login), encoding="utf-8")
    print(f"OK — {st['total']} contributions, série max {st['best']} j, en cours {st['cur']} j")


if __name__ == "__main__":
    main()
