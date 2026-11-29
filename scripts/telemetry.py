#!/usr/bin/env python3
"""Renders the Telemetry plate (assets style) from the GitHub GraphQL API.

Usage:  GH_TOKEN=... python3 scripts/telemetry.py <login> <out.svg>
        python3 scripts/telemetry.py <login> <out.svg> --mock   (local preview)

With a personal token (secret GH_STATS_TOKEN) private-repo work is counted.
With the default Actions token only public activity is visible.
"""
import base64, datetime as dt, json, os, random, sys, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
SERIF = base64.b64encode((HERE / "fonts/serif.woff2").read_bytes()).decode()
MONO = base64.b64encode((HERE / "fonts/mono.woff2").read_bytes()).decode()


# ───────────────────────── data ─────────────────────────
def gql(query, token, variables=None):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables or {}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json", "User-Agent": "telemetry-plate"})
    with urllib.request.urlopen(req, timeout=60) as r:
        out = json.load(r)
    if out.get("errors"):
        raise SystemExit(f"GraphQL error: {out['errors']}")
    return out["data"]


def fetch(login, token):
    base = gql("""query($l:String!){user(login:$l){createdAt
      pullRequests{totalCount}
      repositories(ownerAffiliations:OWNER,isFork:false,first:100){nodes{
        stargazerCount isPrivate
        languages(first:10,orderBy:{field:SIZE,direction:DESC}){edges{size node{name}}}}}}}""",
               token, {"l": login})["user"]
    created = dt.datetime.fromisoformat(base["createdAt"].replace("Z", "+00:00"))
    now = dt.datetime.now(dt.timezone.utc)

    # contributionsCollection spans at most one year, so ask for each year in one query
    parts, y = [], created.year
    while y <= now.year:
        frm = max(created, dt.datetime(y, 1, 1, tzinfo=dt.timezone.utc))
        to = min(now, dt.datetime(y, 12, 31, 23, 59, 59, tzinfo=dt.timezone.utc))
        parts.append(f'''y{y}:contributionsCollection(from:"{frm.isoformat()}",to:"{to.isoformat()}"){{
          totalCommitContributions totalPullRequestContributions totalIssueContributions
          totalPullRequestReviewContributions restrictedContributionsCount
          contributionCalendar{{totalContributions weeks{{contributionDays{{date contributionCount}}}}}}}}''')
        y += 1
    years = gql(f'query($l:String!){{user(login:$l){{{" ".join(parts)}}}}}', token, {"l": login})["user"]

    days = {}
    commits = contribs = 0
    for c in years.values():
        commits += c["totalCommitContributions"]
        contribs += c["contributionCalendar"]["totalContributions"]
        for w in c["contributionCalendar"]["weeks"]:
            for d in w["contributionDays"]:
                days[d["date"]] = d["contributionCount"]

    langs = {}
    for r in base["repositories"]["nodes"]:
        for e in r["languages"]["edges"]:
            langs[e["node"]["name"]] = langs.get(e["node"]["name"], 0) + e["size"]

    return dict(commits=commits, contributions=contribs, prs=base["pullRequests"]["totalCount"],
                stars=sum(r["stargazerCount"] for r in base["repositories"]["nodes"]),
                repos=len(base["repositories"]["nodes"]), days=days, langs=langs,
                since=created.date())


def mock():
    rnd = random.Random(4)
    today = dt.date.today()
    days = {}
    for k in range(400):
        d = today - dt.timedelta(days=k)
        days[d.isoformat()] = 0 if rnd.random() < .55 else rnd.choice([1, 1, 2, 3, 4, 6, 9, 14])
    return dict(commits=383, contributions=sum(days.values()), prs=15, stars=10, repos=18, days=days,
                langs={"TypeScript": 900000, "Swift": 420000, "Python": 260000, "JavaScript": 180000,
                       "CSS": 120000, "Metal": 60000, "HTML": 30000}, since=dt.date(2025, 5, 3))


# ───────────────────────── maths ─────────────────────────
def streaks(days):
    today = dt.datetime.now(dt.timezone.utc).date()
    get = lambda d: days.get(d.isoformat(), 0)
    # current: a day with nothing *today* doesn't break it yet
    cur, d = 0, today if get(today) else today - dt.timedelta(days=1)
    while get(d) > 0:
        cur, d = cur + 1, d - dt.timedelta(days=1)
    best = run = 0
    best_end = start = None
    for ds in sorted(days):
        if days[ds] > 0:
            run += 1
            if run == 1:
                start = ds
            if run > best:
                best, best_end, best_start = run, ds, start
        else:
            run = 0
    rng = (best_start, best_end) if best else (None, None)
    return cur, best, rng


def fmt(n):
    return f"{n:,}"


def short(ds):
    return dt.date.fromisoformat(ds).strftime("%b %d").upper() if ds else "—"


# ───────────────────────── render ─────────────────────────
def render(s):
    W, H = 1200, 470
    cur, best, (bs, be) = streaks(s["days"])
    now = dt.datetime.now(dt.timezone.utc)

    css = f"""
@font-face{{font-family:'IS';src:url(data:font/woff2;base64,{SERIF}) format('woff2');}}
@font-face{{font-family:'JB';src:url(data:font/woff2;base64,{MONO}) format('woff2');}}
.s{{font-family:'IS',Georgia,serif}} .m{{font-family:'JB',ui-monospace,Menlo,monospace}}
.lab{{font-size:10.5px;fill:#6a6a6a;letter-spacing:.18em}}
.up{{opacity:0;animation:up 1.1s cubic-bezier(.2,.7,.2,1) forwards}}
@keyframes up{{from{{opacity:0;transform:translateY(10px)}}to{{opacity:1;transform:none}}}}
.cell{{opacity:0;animation:c .5s ease forwards}}
@keyframes c{{to{{opacity:1}}}}
.bar{{transform-box:fill-box;transform-origin:left;animation:b 1.4s cubic-bezier(.2,.7,.2,1) both}}
@keyframes b{{from{{transform:scaleX(0)}}}}
.today{{animation:p 1.6s ease-in-out infinite}}
@keyframes p{{50%{{opacity:.25}}}}
"""
    grain = ('<filter id="g" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency=".85" '
             'numOctaves="2" stitchTiles="stitch"/><feColorMatrix values="0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 .09 0"/></filter>')
    o = [f'<rect width="{W}" height="{H}" rx="12" fill="#000"/><rect width="{W}" height="{H}" rx="12" filter="url(#g)"/>',
         f'<rect x=".5" y=".5" width="{W-1}" height="{H-1}" rx="12" stroke="#262626"/>',
         f'<text class="m" x="32" y="40" font-size="11.5" fill="#e8e8e8" letter-spacing=".22em">TELEMETRY</text>',
         f'<text class="m lab" x="{W-32}" y="40" text-anchor="end">SIGNAL ACQUIRED {now:%Y-%m-%d %H:%M} UTC</text>',
         f'<line x1="32" y1="56" x2="{W-32}" y2="56" stroke="#262626"/>']

    # big numbers
    stats = [("COMMITS", s["commits"], f"SINCE {s['since']:%b %Y}".upper()),
             ("CONTRIBUTIONS", s["contributions"], "ALL TIME"),
             ("PULL REQUESTS", s["prs"], "OPENED"),
             ("CURRENT STREAK", cur, "DAYS IN A ROW"),
             ("LONGEST STREAK", best, f"{short(bs)} → {short(be)}")]
    cw = (W - 64) / len(stats)
    for i, (lab, val, sub) in enumerate(stats):
        x = 32 + i * cw
        d = .1 + i * .12
        if i:
            o.append(f'<line x1="{x:.0f}" y1="78" x2="{x:.0f}" y2="182" stroke="#1f1f1f"/>')
        px = x + (0 if i == 0 else 22)
        o.append(f'<g class="up" style="animation-delay:{d:.2f}s">'
                 f'<text class="m lab" x="{px:.0f}" y="92">{lab}</text>'
                 f'<text class="s" x="{px-3:.0f}" y="156" font-size="66" fill="#fff">{fmt(val)}</text>'
                 f'<text class="m lab" x="{px:.0f}" y="180" fill="#4d4d4d">{sub}</text></g>')

    # heatmap — last 53 weeks, Sunday-first like GitHub
    o.append(f'<line x1="32" y1="208" x2="{W-32}" y2="208" stroke="#1f1f1f"/>')
    today = now.date()
    start = today - dt.timedelta(days=(today.weekday() + 1) % 7 + 52 * 7)
    cs, gap, hx, hy = 11, 3, 32, 252
    o.append(f'<text class="m lab" x="{hx}" y="236">LAST 53 WEEKS</text>')
    peak = max([v for k, v in s["days"].items() if k >= start.isoformat()] or [1]) or 1
    levels = ["#121212", "#3a3a3a", "#6e6e6e", "#a8a8a8", "#ffffff"]
    months_done = set()
    for k in range(53 * 7):
        d = start + dt.timedelta(days=k)
        if d > today:
            break
        wk, wd = divmod(k, 7)
        v = s["days"].get(d.isoformat(), 0)
        lvl = 0 if v == 0 else min(4, 1 + int(3.999 * (v / peak) ** .6))
        x, y = hx + wk * (cs + gap), hy + wd * (cs + gap)
        cls = "cell today" if d == today else "cell"
        o.append(f'<rect class="{cls}" x="{x}" y="{y}" width="{cs}" height="{cs}" rx="2" fill="{levels[lvl]}" '
                 f'style="animation-delay:{.3 + wk * .025:.3f}s"/>')
        if d.day <= 7 and wd == 0 and (d.year, d.month) not in months_done:
            months_done.add((d.year, d.month))
            o.append(f'<text class="m" x="{x}" y="{hy + 7*(cs+gap) + 14}" font-size="9.5" fill="#4d4d4d">{d:%b}</text>')
    lx = hx + 53 * (cs + gap) - 5 * 14 - 60
    o.append(f'<text class="m" x="{lx-8}" y="{H-26}" font-size="9.5" fill="#4d4d4d" text-anchor="end">LESS</text>')
    for i, c in enumerate(levels):
        o.append(f'<rect x="{lx + i*14}" y="{H-35}" width="10" height="10" rx="2" fill="{c}"/>')
    o.append(f'<text class="m" x="{lx + 5*14 + 4}" y="{H-26}" font-size="9.5" fill="#4d4d4d">MORE</text>')

    # languages
    lxs = hx + 53 * (cs + gap) + 40
    o.append(f'<line x1="{lxs-20}" y1="226" x2="{lxs-20}" y2="{H-24}" stroke="#1f1f1f"/>')
    o.append(f'<text class="m lab" x="{lxs}" y="236">COMPOSITION BY BYTES</text>')
    tot = sum(s["langs"].values()) or 1
    top = sorted(s["langs"].items(), key=lambda kv: -kv[1])[:6]
    bw = W - 32 - lxs
    for i, (name, b) in enumerate(top):
        y = 262 + i * 30
        pct = b / tot
        shade = ["#ffffff", "#d0d0d0", "#a8a8a8", "#868686", "#666", "#4d4d4d"][i]
        o.append(f'<text class="m" x="{lxs}" y="{y}" font-size="11.5" fill="#bdbdbd">{name}</text>'
                 f'<text class="m" x="{W-32}" y="{y}" font-size="11" fill="#6a6a6a" text-anchor="end">{pct*100:.1f}%</text>'
                 f'<rect x="{lxs}" y="{y+7}" width="{bw}" height="3" fill="#161616"/>'
                 f'<rect class="bar" x="{lxs}" y="{y+7}" width="{max(2, bw*pct):.1f}" height="3" fill="{shade}" '
                 f'style="animation-delay:{.6 + i*.1:.1f}s"/>')
    o.append(f'<text class="m lab" x="{lxs}" y="{H-26}" fill="#4d4d4d">{s["repos"]} REPOS · {fmt(s["stars"])} STARS</text>')

    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none">'
            f'<defs><style>{css}</style>{grain}</defs>{"".join(o)}</svg>')


if __name__ == "__main__":
    login, out = sys.argv[1], sys.argv[2]
    data = mock() if "--mock" in sys.argv else fetch(login, os.environ["GH_TOKEN"])
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(render(data))
    print(f"telemetry: {data['commits']} commits, {data['contributions']} contributions -> {out}")
