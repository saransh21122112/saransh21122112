#!/usr/bin/env python3
"""Rebuild the profile README's cards, stats and activity from public GitHub data.

Runs in GitHub Actions with the built-in GITHUB_TOKEN. Standard library only.
Reads data/profile.json, writes SVGs to assets/ and fills the marked sections
of README.md. Only public, non-fork repositories and public events are used.

Local test without network: set MOCK_DIR to a folder holding repos.json,
events.json and readmes/<repo>.md.
"""
import datetime as dt
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
GENERATED = ASSETS / "generated"
README = ROOT / "README.md"
CONFIG = json.loads((ROOT / "data" / "profile.json").read_text())
USER = os.environ.get("PROFILE_USER") or CONFIG["user"]
TOKEN = os.environ.get("GITHUB_TOKEN", "")
MOCK = os.environ.get("MOCK_DIR")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

# Palette: cream white with the WorkShield yellow. Yellow is used as a fill behind
# dark text; ACCENT is a deep gold for small text that must read on cream.
BG = "#FBF6E9"
CARD = "#FFFDF7"
LINE = "#E6DDC4"
YELLOW = "#FCE54A"
TEXT = "#1D1C17"
MUTED = "#57554C"
DIM = "#8A8678"
OLIVE = "#B8A968"
ACCENT = "#8A6A00"
SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
LANG_COLORS = ["#F5D90A", "#C9A300", "#8A6A00", "#4A4840", "#9A9684", "#D3CBB1"]


# ---------------------------------------------------------------- data

def api(path, raw=False):
    if MOCK:
        base = Path(MOCK)
        if path.startswith(f"/users/{USER}/repos"):
            return json.loads((base / "repos.json").read_text())
        if path.startswith(f"/users/{USER}/events"):
            return json.loads((base / "events.json").read_text())
        m = re.match(rf"/repos/{USER}/([^/]+)/readme", path)
        if m:
            f = base / "readmes" / f"{m.group(1)}.md"
            return f.read_text() if f.exists() else None
        return None
    req = urllib.request.Request("https://api.github.com" + path)
    req.add_header("Accept", "application/vnd.github.raw" if raw else "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    req.add_header("User-Agent", "profile-readme-refresh")
    if TOKEN:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    return body if raw else json.loads(body)


def public_repos():
    repos, page = [], 1
    while True:
        batch = api(f"/users/{USER}/repos?type=owner&sort=pushed&per_page=100&page={page}")
        if not batch:
            break
        repos.extend(batch)
        if len(batch) < 100 or MOCK:
            break
        page += 1
    return [r for r in repos if not r.get("private") and not r.get("fork") and not r.get("archived")]


def clean_paragraph(p):
    """One Markdown paragraph as plain text, keeping underscores inside words."""
    p = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", p)
    p = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", p)
    p = re.sub(r"`([^`]*)`", r"\1", p)
    p = re.sub(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1", r"\2", p)
    p = re.sub(r"(?<![\w*])\*(?=\S)(.+?)(?<=\S)\*(?![\w*])", r"\1", p)
    p = re.sub(r"(?<![\w_])_(?=\S)(.+?)(?<=\S)_(?![\w_])", r"\1", p)
    return " ".join(p.split())


def readme_blurb(repo):
    """First plain sentence or two of a README, used when a repo has no description."""
    text = api(f"/repos/{USER}/{repo}/readme", raw=True)
    if not text:
        return ""
    # Drop fenced code blocks whole, so blank lines inside them can't confuse the split.
    text = re.sub(r"^(```|~~~).*?^\1[^\n]*$", "", text, flags=re.S | re.M)
    for para in re.split(r"\n\s*\n", text):
        p = para.strip()
        if not p or p[0] in "#<>|!-*[`=~" or p.startswith("---"):
            continue
        p = clean_paragraph(p)
        if len(p) < 30:
            continue
        sentences = re.split(r"(?<=[.!?])\s+", p)
        out = ""
        for s_ in sentences:
            if len(out) + len(s_) > 130:
                break
            out = (out + " " + s_).strip()
        return out or shorten(p, 130)
    return ""


def shorten(s, n):
    if len(s) <= n:
        return s
    cut = s[: n - 1].rsplit(" ", 1)[0].rstrip(",;:")
    return cut + "…"


def when(iso):
    if not iso:
        return ""
    d = dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(IST)
    return f"{d.day} {d.strftime('%b %Y')}"


def short_day(iso):
    d = dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(IST)
    return f"{d.day} {d.strftime('%b')}"


def pretty(name):
    return re.sub(r"[-_]+", " ", name).strip().title()


# ---------------------------------------------------------------- svg helpers

def esc(s):
    return html.escape(str(s), quote=True)


def wrap(text, width, max_lines):
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + (1 if cur else 0) <= width:
            cur = f"{cur} {w}".strip()
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = shorten(lines[-1] + " …", width)
        if not lines[-1].endswith("…"):
            lines[-1] = lines[-1].rstrip(".") + "…"
    return lines


def text_w(s, size, bold=False):
    return len(s) * size * (0.6 if bold else 0.56)


def svg(w, h, label, body):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'role="img" aria-label="{esc(label)}"><title>{esc(label)}</title>{body}</svg>\n'
    )


def pill(x, y, label, fg, stroke, fill="none", size=11):
    w = text_w(label, size) + 20
    return (
        f'<g transform="translate({x:.0f},{y})"><rect width="{w:.0f}" height="22" rx="11" fill="{fill}" '
        f'stroke="{stroke}"/><text x="{w / 2:.1f}" y="15" text-anchor="middle" font-family="{SANS}" '
        f'font-size="{size}" font-weight="600" fill="{fg}">{esc(label)}</text></g>'
    ), w


# ---------------------------------------------------------------- pieces

def header():
    nodes = [(760, 90), (842, 62), (900, 128), (820, 160), (730, 180), (880, 205), (790, 235), (930, 70), (700, 120)]
    edges = [(0, 1), (1, 2), (2, 3), (3, 0), (3, 4), (3, 5), (5, 6), (4, 6), (1, 7), (0, 8), (8, 4), (2, 7), (2, 5)]
    g = "".join(
        f'<line x1="{nodes[a][0]}" y1="{nodes[a][1]}" x2="{nodes[b][0]}" y2="{nodes[b][1]}" stroke="{OLIVE}" stroke-opacity="0.55" stroke-width="1.5"/>'
        for a, b in edges
    )
    for i, (x, y) in enumerate(nodes):
        if i == 3:
            g += (
                f'<circle cx="{x}" cy="{y}" r="26" fill="{YELLOW}" fill-opacity="0.35"><animate attributeName="r" values="20;30;20" dur="4s" repeatCount="indefinite"/></circle>'
                f'<circle cx="{x}" cy="{y}" r="12" fill="{YELLOW}" stroke="{ACCENT}" stroke-width="2"/>'
            )
        else:
            g += f'<circle cx="{x}" cy="{y}" r="6" fill="{CARD}" stroke="{OLIVE}" stroke-width="2"/>'
    chips, x = "", 60
    for c in ["Data Scientist @ HRS Group", "GenAI · RAG · Agents", "India"]:
        p, w = pill(x, 250, c, TEXT, LINE, fill=CARD, size=12)
        chips += p
        x += w + 10
    body = (
        f'<defs><radialGradient id="glow" cx="0.82" cy="0.35" r="0.55"><stop offset="0" stop-color="{YELLOW}" stop-opacity="0.35"/>'
        f'<stop offset="1" stop-color="{YELLOW}" stop-opacity="0"/></radialGradient>'
        f'<pattern id="dots" width="22" height="22" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1" fill="{TEXT}" fill-opacity="0.07"/></pattern></defs>'
        f'<rect width="1000" height="300" rx="22" fill="{BG}"/><rect width="1000" height="300" rx="22" fill="url(#dots)"/>'
        f'<rect width="1000" height="300" rx="22" fill="url(#glow)"/>{g}'
        f'<text x="60" y="72" font-family="{SANS}" font-size="13" font-weight="700" letter-spacing="3" fill="{ACCENT}">DATA SCIENTIST · AI ENGINEER</text>'
        f'<text x="58" y="134" font-family="{SANS}" font-size="58" font-weight="800" fill="{TEXT}">Saransh Gupta</text>'
        f'<text x="60" y="176" font-family="{SANS}" font-size="23" font-weight="600" fill="{MUTED}">I build AI products and agent systems.</text>'
        f'<rect x="52" y="190" width="{len("Idea to production.") * 23 * 0.56 + 18:.0f}" height="36" rx="9" fill="{YELLOW}"/>'
        f'<text x="62" y="215" font-family="{SANS}" font-size="23" font-weight="800" fill="{TEXT}">Idea to production.</text>{chips}'
    )
    return svg(1000, 300, "Saransh Gupta, Data Scientist and AI Engineer", body)


def section(num, title, note=""):
    body = (
        f'<rect x="1" y="1" width="998" height="56" rx="14" fill="{BG}" stroke="{LINE}"/>'
        f'<rect x="1" y="16" width="4" height="26" rx="2" fill="{YELLOW}"/>'
        f'<text x="24" y="35" font-family="{MONO}" font-size="13" font-weight="700" fill="{ACCENT}">{num}</text>'
        f'<text x="56" y="37" font-family="{SANS}" font-size="20" font-weight="800" fill="{TEXT}">{esc(title)}</text>'
    )
    if note:
        body += f'<text x="974" y="35" text-anchor="end" font-family="{SANS}" font-size="12" fill="{DIM}">{esc(note)}</text>'
    return svg(1000, 58, title, body)


def card(title, label, desc, tags, meta, highlight=False):
    w, h = 490, 206
    border = ACCENT if highlight else LINE
    lines = wrap(desc, 54, 3)
    body = (
        f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="18" fill="{CARD}" stroke="{border}" stroke-opacity="{0.9 if highlight else 1}" stroke-width="{1.5 if highlight else 1}"/>'
    )
    lp, _ = pill(24, 22, label, TEXT, ACCENT if highlight else YELLOW, fill=YELLOW if highlight else "#FFF4B8", size=10)
    body += lp
    body += f'<text x="24" y="80" font-family="{SANS}" font-size="23" font-weight="800" fill="{TEXT}">{esc(title)}</text>'
    for i, ln in enumerate(lines):
        body += f'<text x="24" y="{106 + i * 20}" font-family="{SANS}" font-size="14" fill="{MUTED}">{esc(ln)}</text>'
    x = 24
    for t in tags[:3]:
        p, pw = pill(x, 166, t, TEXT, LINE, fill=BG, size=11)
        if x + pw > w - 24 - (text_w(meta, 11) + 8 if meta else 0):
            break
        body += p
        x += pw + 8
    if meta:
        body += f'<text x="{w - 24}" y="181" text-anchor="end" font-family="{SANS}" font-size="11" fill="{DIM}">{esc(meta)}</text>'
    return svg(w, h, f"{title}: {desc}", body)


def stats(repos):
    now = dt.datetime.now(dt.timezone.utc)
    active = sum(
        1 for r in repos
        if r.get("pushed_at") and (now - dt.datetime.fromisoformat(r["pushed_at"].replace("Z", "+00:00"))).days <= 90
    )
    stars = sum(r.get("stargazers_count", 0) for r in repos)
    langs = {}
    for r in repos:
        if r.get("language"):
            langs[r["language"]] = langs.get(r["language"], 0) + 1
    top = sorted(langs.items(), key=lambda kv: (-kv[1], kv[0]))[:6]
    total = sum(n for _, n in top) or 1
    body = f'<rect x="1" y="1" width="998" height="178" rx="18" fill="{CARD}" stroke="{LINE}"/>'
    for i, (num, lab) in enumerate([(len(repos), "Public projects"), (active, "Worked on in the last 90 days"), (stars, "Stars") if stars >= 10 else (len(langs), "Languages used")]):
        x = 36 + i * 150
        body += f'<text x="{x}" y="92" font-family="{SANS}" font-size="44" font-weight="800" fill="{ACCENT if i == 1 else TEXT}">{num}</text>'
        for j, ln in enumerate(wrap(lab, 18, 2)):
            body += f'<text x="{x}" y="{118 + j * 16}" font-family="{SANS}" font-size="12" fill="{MUTED}">{esc(ln)}</text>'
    body += f'<line x1="500" y1="34" x2="500" y2="146" stroke="{LINE}"/>'
    body += f'<text x="536" y="52" font-family="{SANS}" font-size="12" font-weight="700" letter-spacing="2" fill="{DIM}">MAIN LANGUAGE BY PROJECT</text>'
    x, bw = 536.0, 428.0
    for i, (name, n) in enumerate(top):
        seg = bw * n / total
        body += f'<rect x="{x:.1f}" y="70" width="{max(seg - 3, 2):.1f}" height="12" rx="6" fill="{LANG_COLORS[i]}"/>'
        x += seg
    for i, (name, n) in enumerate(top):
        cx, cy = 536 + (i % 3) * 146, 112 + (i // 3) * 26
        body += (
            f'<circle cx="{cx + 5}" cy="{cy - 4}" r="5" fill="{LANG_COLORS[i]}" stroke="{DIM}" stroke-opacity="0.4"/>'
            f'<text x="{cx + 16}" y="{cy}" font-family="{SANS}" font-size="13" fill="{TEXT}">{esc(name.replace(" Notebook", ""))} '
            f'<tspan fill="{DIM}">{round(100 * n / total)}%</tspan></text>'
        )
    return svg(1000, 180, f"{len(repos)} public projects, {active} worked on in the last 90 days", body)


def footer():
    body = (
        f'<rect x="1" y="1" width="998" height="88" rx="18" fill="{BG}" stroke="{LINE}"/>'
        f'<circle cx="40" cy="45" r="6" fill="{YELLOW}" stroke="{ACCENT}" stroke-width="1.5"><animate attributeName="opacity" values="1;0.35;1" dur="2.4s" repeatCount="indefinite"/></circle>'
        f'<text x="60" y="41" font-family="{SANS}" font-size="15" font-weight="700" fill="{TEXT}">This profile updates itself every day</text>'
        f'<text x="60" y="62" font-family="{SANS}" font-size="13" fill="{MUTED}">Cards, numbers and activity come from my public GitHub work, refreshed by a GitHub Action.</text>'
    )
    return svg(1000, 90, "This profile updates itself every day from public GitHub activity", body)


# ---------------------------------------------------------------- activity

def activity(events, limit):
    """One line per project per day, newest first, keeping the most notable thing done."""
    rank = {"Made public:": 5, "Started a new project:": 4, "Published a release of": 3,
            "Merged a pull request in": 2, "Wrapped up a pull request in": 2, "Opened a pull request in": 1, "Pushed new work to": 0}
    best = {}
    for e in sorted(events, key=lambda e: e.get("created_at", ""), reverse=True):
        repo = e.get("repo", {}).get("name", "")
        owner, _, name = repo.partition("/")
        if owner != USER or name in CONFIG["exclude"] or not e.get("public", True):
            continue
        p, t = e.get("payload") or {}, e.get("type")
        url = f"https://github.com/{repo}"
        if t == "PullRequestEvent":
            pr = p.get("pull_request") or {}
            action = p.get("action")
            if action == "closed" and (pr.get("merged") or pr.get("merged_at")):
                verb = "Merged a pull request in"
            elif action == "closed" and "merged" not in pr and "merged_at" not in pr:
                verb = "Wrapped up a pull request in"  # newer event payloads leave out merge details
            elif action == "opened":
                verb = "Opened a pull request in"
            else:
                continue
        elif t == "CreateEvent" and p.get("ref_type") == "repository":
            verb = "Started a new project:"
        elif t == "ReleaseEvent" and p.get("action") == "published":
            verb = "Published a release of"
        elif t == "PushEvent":
            verb = "Pushed new work to"
        elif t == "PublicEvent":
            verb = "Made public:"
        else:
            continue
        key = (short_day(e["created_at"]), name)
        if key not in best:
            best[key] = [e["created_at"], verb, url]
        elif rank[verb] > rank[best[key][1]]:
            best[key][1:] = [verb, url]
    rows = sorted(best.items(), key=lambda kv: kv[1][0], reverse=True)[:limit]
    items = [f"- <code>{day}</code> &nbsp;{verb} [{name}]({url})" for (day, name), (_, verb, url) in rows]
    return "\n".join(items) or "- Nothing public in the last few weeks."


# ---------------------------------------------------------------- main

def img_pair(cells):
    rows = []
    for i in range(0, len(cells), 2):
        pair = cells[i : i + 2]
        rows.append("<p>\n" + "\n".join(pair) + "\n</p>")
    return "\n".join(rows)


def cell(src, alt, link):
    tag = f'<img src="{src}" alt="{esc(alt)}" width="49%"/>'
    return f'<a href="{link}">{tag}</a>' if link else tag


def replace_block(text, name, content):
    start, end = f"<!-- {name}:START -->", f"<!-- {name}:END -->"
    pattern = re.compile(re.escape(start) + r".*?" + re.escape(end), re.S)
    if not pattern.search(text):
        sys.exit(f"README is missing the {name} markers")
    return pattern.sub(lambda _: f"{start}\n{content}\n{end}", text)


def main():
    repos = [r for r in public_repos() if r["name"] not in CONFIG["exclude"]]
    by_name = {r["name"]: r for r in repos}
    events = api(f"/users/{USER}/events/public?per_page=100") or []

    GENERATED.mkdir(parents=True, exist_ok=True)
    written = {}

    def put(rel, content):
        path = ASSETS / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists() or path.read_text() != content:
            path.write_text(content)
        written[path] = True

    put("header.svg", header())
    put("footer.svg", footer())
    for i, (title, note) in enumerate(
        [("What I'm building", ""), ("Recently updated", "refreshed daily"), ("Latest activity", ""),
         ("Tech I work with", ""), ("By the numbers", "public repos only"), ("Say hello", "")], 1
    ):
        put(f"section-{i}.svg", section(f"{i:02d}", title, note))

    # Featured: entries without a repo stay first, then the rest by latest push.
    featured = []
    for f in CONFIG["featured"]:
        r = by_name.get(f.get("repo", ""))
        if f.get("repo") and not r:
            continue  # repo missing or not public: leave it out
        featured.append((f, r))
    featured.sort(key=lambda fr: (fr[1] is not None, -(dt.datetime.fromisoformat(fr[1]["pushed_at"].replace("Z", "+00:00")).timestamp() if fr[1] else 0)))
    cells = []
    for f, r in featured:
        slug = re.sub(r"[^a-z0-9]+", "-", f["name"].lower()).strip("-")
        meta = ""
        if r:
            meta = f"Updated {when(r['pushed_at'])}"
            if r.get("stargazers_count"):
                meta = f"★ {r['stargazers_count']}  ·  " + meta
        put(f"generated/featured-{slug}.svg", card(f["name"], f["label"], f["description"], f["tags"], meta, f.get("highlight", False)))
        cells.append(cell(f"assets/generated/featured-{slug}.svg", f"{f['name']}: {f['description']}", r["html_url"] if r else ""))

    featured_repos = {f.get("repo") for f, _ in featured}
    recent = [r for r in repos if r["name"] not in featured_repos][: CONFIG["recent_count"]]
    rcells = []
    for r in recent:
        desc = CONFIG["descriptions"].get(r["name"]) or (r.get("description") or "").strip() or readme_blurb(r["name"]) or "Work in progress. More details soon."
        tags = [t for t in [r.get("language")] + (r.get("topics") or []) if t][:3] or ["Code"]
        meta = f"Updated {when(r['pushed_at'])}"
        put(f"generated/recent-{r['name'].lower()}.svg", card(pretty(r["name"]), "RECENT", desc, tags, meta))
        rcells.append(cell(f"assets/generated/recent-{r['name'].lower()}.svg", f"{pretty(r['name'])}: {desc}", r["html_url"]))

    put("generated/stats.svg", stats(repos))

    # Drop cards for projects no longer shown.
    for old in GENERATED.glob("*.svg"):
        if old not in written:
            old.unlink()

    text = README.read_text()
    text = replace_block(text, "FEATURED", img_pair(cells))
    text = replace_block(text, "RECENT", img_pair(rcells))
    text = replace_block(text, "ACTIVITY", activity(events, CONFIG["activity_count"]))
    README.write_text(text)
    print(f"{len(repos)} public repos, {len(featured)} featured, {len(recent)} recent")


if __name__ == "__main__":
    main()
