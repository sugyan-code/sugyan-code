#!/usr/bin/env python3
"""Builds an animated, one-sheet newspaper profile from profile.json. Standard library only.

The sheet is cut into SVG slices stacked with no gaps, so links stay clickable
while the page still looks like a single piece of paper."""
import base64
import datetime as dt
import json
import os
import re
import shutil
import struct
import textwrap
import urllib.parse
import urllib.request
from functools import lru_cache
from html import escape
from pathlib import Path

W = 840
STAR, MIDDLE = "\u273a", 'text-anchor="middle"'
PAPER, INK, FADED, TINT, LINE = "#fdfcf9", "#181715", "#77726a", "#f3f0e9", "#e4e0d6"
# face name -> (Google Fonts family, axis, fallback)
FACES = {"head": ("Fraunces", "wght@800", "Georgia, serif"),
         "lead": ("Fraunces", "ital,wght@1,500", "Georgia, serif"),
         "body": ("Inter", "wght@500", "Helvetica, Arial, sans-serif")}
STYLE = """
.up{animation:up .8s cubic-bezier(.2,.8,.2,1) both}
.pop{animation:pop .6s cubic-bezier(.3,1.6,.5,1) both;transform-box:fill-box;transform-origin:center}
.draw{animation:draw 1.1s ease-out both;transform-box:fill-box;transform-origin:left}
.grow{animation:grow .9s cubic-bezier(.2,.8,.2,1) both;transform-box:fill-box;transform-origin:bottom}
.type{animation:type 1.4s steps(36) both}
.blink{animation:blink 1.1s steps(1) infinite}
.scroll{animation:scroll 24s linear infinite}
.spin{animation:spin 12s linear infinite;transform-box:fill-box;transform-origin:center}
@keyframes up{from{opacity:0;transform:translateY(16px)}}
@keyframes pop{from{opacity:0;transform:scale(.4)}}
@keyframes draw{from{transform:scaleX(0)}}
@keyframes grow{from{transform:scaleY(0)}}
@keyframes type{from{clip-path:inset(0 100% 0 0)}to{clip-path:inset(0 0 0 0)}}
@keyframes blink{50%{opacity:0}}
@keyframes scroll{to{transform:translateX(-50%)}}
@keyframes spin{to{transform:rotate(360deg)}}
@media(prefers-reduced-motion:reduce){*{animation:none!important}}
"""


def get(url):
    request = urllib.request.Request(url, headers={"User-Agent": "profile-builder"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


@lru_cache(maxsize=None)
def font_face(face, chars):
    """Embeds only the letters used. Images on GitHub cannot load outside fonts."""
    family, axis, _ = FACES[face]
    query = urllib.parse.urlencode({"family": f"{family}:{axis}", "text": chars})
    try:
        css = get("https://fonts.googleapis.com/css2?" + query).decode()
        data = get(re.search(r"url\((https://[^)]+)\)", css).group(1))
    except Exception as error:
        print(f"font {family} unavailable, using a system font ({error})")
        return ""
    encoded = base64.b64encode(data).decode()
    return f"@font-face{{font-family:'{face}';src:url(data:font/ttf;base64,{encoded})}}"


def text(x, y, value, size, face="body", fill=INK, extra=""):
    return (f'<text x="{x}" y="{y}" class="f-{face}" font-size="{size}" '
            f'fill="{fill}" {extra}>{escape(str(value))}</text>')


def rect(x, y, w, h, fill, radius=0, extra=""):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{fill}" {extra}/>'


def group(body, kind="up", delay=0.0):
    return f'<g class="{kind}" style="animation-delay:{delay:.2f}s">{"".join(body)}</g>'


def lines(value, width, limit):
    return textwrap.wrap(str(value), width, max_lines=limit, placeholder=" ...")


def save(name, height, body, width=W, top=False, bottom=False):
    content = "".join(body)
    used = {}
    for face, value in re.findall(r'class="f-(\w+)"[^>]*>([^<]*)<', content):
        used.setdefault(face, set()).update(value.replace("&amp;", "&"))
    css = "".join(font_face(f, "".join(sorted(c))) for f, c in sorted(used.items()))
    css += "".join(f".f-{f}{{font-family:'{f}',{FACES[f][2]}}}" for f in used)
    # paper background, rounded only at the very top and very bottom of the sheet
    paper = rect(0, 0, width, height, PAPER, 28 if top or bottom else 0)
    if top:
        paper += rect(0, height / 2, width, height / 2, PAPER)
    if bottom:
        paper += rect(0, 0, width, height / 2, PAPER)
    Path("assets", name).write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height:.2f}" '
        f'viewBox="0 0 {width} {height:.2f}"><style>{css}{STYLE}</style>{paper}{content}</svg>\n',
        encoding="utf-8")


def heading(label, accent, delay):
    return [group([rect(40, 18, 8, 8, accent, 4), text(58, 27, label, 17, "head")], delay=delay),
            group([rect(40, 40, W - 80, 1.5, LINE)], "draw", delay + .1)]


def masthead(c, accent):
    title = c.get("paper_name") or f"The {c['name']} Times"
    size = min(68, int(1350 / max(len(title), 1)))
    today = dt.date.today().strftime("%A, %d %B %Y")
    body = [group([text(W / 2, 96, title, size, "head", extra='text-anchor="middle"')]),
            group([rect(40, 118, W - 80, 2.5, INK, 1)], "draw", .3),
            group([text(40, 142, today, 12, fill=FADED),
                   text(W - 40, 142, c.get("location", ""), 12, fill=FADED, extra='text-anchor="end"'),
                   f'<g class="spin">{text(W / 2, 143, STAR, 14, fill=accent, extra=MIDDLE)}</g>'],
                  delay=.4),
            group([rect(40, 154, W - 80, 1, LINE)], "draw", .5)]
    y = 202
    headline = lines(c.get("headline", ""), 46, 3)
    for i, line in enumerate(headline):
        cursor = f'<tspan class="blink" fill="{accent}"> |</tspan>' if i == len(headline) - 1 else ""
        markup = text(W / 2, y, line, 29, "lead", extra='text-anchor="middle"')
        body.append(group([markup.replace("</text>", cursor + "</text>")], "type", .7 + i * 1.2))
        y += 40
    save("masthead.svg", y, body, top=True)


def ticker(c, accent):
    run = "".join(f"{item}   \u2022   " for item in c["ticker"])
    run = run * (100 // len(run) + 1)
    length = len(run) * 8
    strip = [text(40 + n * length, 33, run, 14, fill="#ffffff",
                  extra=f'textLength="{length}" xml:space="preserve"') for n in (0, 1)]
    # moving exactly one run length makes the loop seamless
    style = (f"<style>.marquee{{animation:m {length // 45}s linear infinite}}"
             f"@keyframes m{{to{{transform:translateX(-{length}px)}}}}</style>")
    save("ticker.svg", 56, [style, '<clipPath id="c"><rect x="40" y="10" width="760" height="36" rx="18"/></clipPath>',
                            rect(40, 10, 760, 36, accent, 18),
                            '<g clip-path="url(#c)"><g class="marquee">', *strip, "</g></g>"])


def links(c, accent):
    items = c["links"][:4]
    width = W / len(items)
    out = []
    for i, link in enumerate(items):
        x = (width - 160) / 2
        pill = [rect(x, 9, 160, 38, INK, 19), rect(x + 16, 24, 8, 8, accent, 4, 'class="blink"'),
                text(width / 2 + 6, 33, link["label"], 14, fill=PAPER, extra='text-anchor="middle"')]
        save(f"link-{i}.svg", 58, [group(pill, "pop", .2 + i * .15)], width)
        out.append(image(f"link-{i}.svg", link["label"], f"{100 / len(items):.3f}%", link["url"]))
    return "".join(out)


def about(c, accent):
    columns = c["about"][:3]
    step = (W - 80) / len(columns)
    body, tallest = heading("About", accent, .1), 0
    for i, col in enumerate(columns):
        x = 40 + i * step
        wrapped = lines(col["text"], int((step - 24) / 7.6), 7)
        part = [text(x, 72, col["title"], 15, "lead", accent)]
        part += [text(x, 98 + n * 22, line, 14) for n, line in enumerate(wrapped)]
        body.append(group(part, delay=.3 + i * .15))
        tallest = max(tallest, len(wrapped))
    save("about.svg", 98 + tallest * 22 + 6, body)


def stack(c, accent):
    rows, row, used = [], [], 0
    for tool in c["stack"]:
        width = len(tool) * 8.6 + 38
        if row and used + width + 10 > W - 80:
            rows.append((row, used - 10))
            row, used = [], 0
        row.append((tool, width))
        used += width + 10
    rows.append((row, used - 10))
    body, count = heading("Tools of the trade", accent, .1), 0
    for r, (row, total) in enumerate(rows):
        x, y = (W - total) / 2, 58 + r * 46
        for tool, width in row:
            body.append(group([rect(x, y, width, 36, TINT, 18),
                               text(x + width / 2, y + 23, tool, 14, extra='text-anchor="middle"')],
                              "pop", .3 + count * .07))
            x, count = x + width + 10, count + 1
    save("stack.svg", 58 + len(rows) * 46 + 8, body)


def gif(c, accent):
    """Keeps the GIF as a real image, with paper strips on either side."""
    source = c["gif"]
    if source.startswith("http"):
        data = get(source)
    else:
        data = Path(source).read_bytes()
    if data[:3] != b"GIF":
        raise SystemExit("gif must be a direct link to a .gif file, not a web page")
    Path("assets", "clip.gif").write_bytes(data)
    w, h = struct.unpack("<HH", data[6:10])
    save("side.svg", 420 * h / w, [], 210)
    side = image("side.svg", "", "25%")
    return side + image("clip.gif", "animated clip", "50%") + side


def card(name, p, accent, width, delay):
    # outer edges sit 40 from the paper edge, the gap between a pair is 16
    left = 40 if width == W or name.endswith("0.svg") else 8
    inner = W - 80 if width == W else width - 48
    summary = lines(p["summary"], int((inner - 48) / 7.4), 4)
    title = lines(p["name"], 22, 1)
    part = [rect(left, 8, inner, 182, TINT, 18),
            text(left + 24, 42, p.get("tag", ""), 13, "lead", accent),
            text(left + 24, 76, title[0] if title else "", 28, "head")]
    part += [text(left + 24, 104 + n * 21, line, 13.5) for n, line in enumerate(summary)]
    part += [text(left + 24, 174, "Read more on GitHub \u2192", 12, fill=FADED)]
    save(name, 200, [group(part, delay=delay)], width)


def projects(c, accent):
    items, out = c["projects"], []
    save("projects-title.svg", 50, heading("Projects", accent, .1))
    for i, p in enumerate(items):
        # an odd one at the end spans the whole sheet instead of floating alone
        full = i == len(items) - 1 and len(items) % 2 == 1
        width = W if full else W // 2
        name = f"project-{i}-{i % 2}.svg"
        card(name, p, accent, width, .2 + (i % 2) * .15)
        out.append(image(name, f"{p['name']}: {p['summary']}", "100%" if full else "50%", p["url"]))
    return image("projects-title.svg", "Projects") + "".join(out)


def graphql(query, variables, token):
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        json.dumps({"query": query, "variables": variables}).encode(),
        {"Authorization": f"bearer {token}", "User-Agent": "profile-builder"})
    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.load(response)
    if "errors" in data:
        raise SystemExit(data["errors"])
    return data["data"]


def streaks(days, today):
    """days maps date to contribution count. An empty today does not break a streak."""
    longest = run = 0
    for day in sorted(d for d in days if d <= today):
        run = run + 1 if days[day] else 0
        longest = max(longest, run)
    day = today if days.get(today) else today - dt.timedelta(1)
    current = 0
    while days.get(day):
        current, day = current + 1, day - dt.timedelta(1)
    return current, longest


def fetch(login, token):
    user = graphql("""query($login:String!){user(login:$login){
        pullRequests{totalCount}
        contributionsCollection{contributionYears}}}""", {"login": login}, token)["user"]
    stars, repos, cursor = 0, 0, None
    while True:
        page = graphql("""query($login:String!,$cursor:String){user(login:$login){
            repositories(first:100,after:$cursor,ownerAffiliations:OWNER,privacy:PUBLIC){
            totalCount pageInfo{hasNextPage endCursor} nodes{stargazerCount}}}}""",
                       {"login": login, "cursor": cursor}, token)["user"]["repositories"]
        repos = page["totalCount"]
        stars += sum(n["stargazerCount"] for n in page["nodes"])
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]
    commits, total, days = 0, 0, {}
    for year in user["contributionsCollection"]["contributionYears"]:
        col = graphql("""query($login:String!,$from:DateTime!,$to:DateTime!){user(login:$login){
            contributionsCollection(from:$from,to:$to){totalCommitContributions
            contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}}}}""",
                      {"login": login, "from": f"{year}-01-01T00:00:00Z",
                       "to": f"{year}-12-31T23:59:59Z"}, token)["user"]["contributionsCollection"]
        commits += col["totalCommitContributions"]
        total += col["contributionCalendar"]["totalContributions"]
        for week in col["contributionCalendar"]["weeks"]:
            for d in week["contributionDays"]:
                days[dt.date.fromisoformat(d["date"])] = d["contributionCount"]
    today = dt.datetime.now(dt.timezone.utc).date()
    current, longest = streaks(days, today)
    numbers = [commits, user["pullRequests"]["totalCount"], stars, repos, current, longest, total]
    return numbers, [days.get(today - dt.timedelta(n), 0) for n in range(29, -1, -1)]


def stats(data, accent):
    labels = ["commits", "pull requests", "stars", "public repos",
              "day streak", "longest streak", "contributions"]
    numbers, recent = data if data else (["--"] * 7, [0] * 30)
    body = heading("The markets", accent, .1)
    for i, (label, value) in enumerate(zip(labels, numbers)):
        per_row = 4 if i < 4 else 3
        width = (W - 80) / per_row
        x = 40 + (i % 4) * width + width / 2
        y = 92 if i < 4 else 162
        shown = f"{value:,}" if isinstance(value, int) else value
        body.append(group([text(x, y, shown, 34, "head", extra='text-anchor="middle"'),
                           text(x, y + 20, label, 12, fill=FADED, extra='text-anchor="middle"')],
                          delay=.3 + i * .1))
    peak = max(recent) or 1
    body.append(text(40, 214, "Last 30 days", 13, "lead", FADED))
    for i, value in enumerate(recent):
        height = 4 + 46 * value / peak
        body.append(group([rect(40 + i * 25.5, 276 - height, 18, height,
                                accent if value else LINE, min(6, height / 2))], "grow", .8 + i * .03))
    save("stats.svg", 306, body, bottom=True)


def image(name, alt, width="100%", url=None):
    tag = f'<img src="assets/{name}" width="{width}" align="top" alt="{escape(alt)}">'
    return f'<a href="{escape(url)}">{tag}</a>' if url else tag


def main():
    c = json.loads(Path("profile.json").read_text(encoding="utf-8"))
    accent = c.get("accent", "#c8372d")
    token = os.environ.get("GITHUB_TOKEN")
    # inside GitHub Actions the username is known already
    login = c.get("github") or os.environ.get("GITHUB_REPOSITORY_OWNER", "")
    shutil.rmtree("assets", ignore_errors=True)
    Path("assets").mkdir()

    masthead(c, accent)
    page = [image("masthead.svg", f"{c['name']}: {c.get('headline', '')}")]
    if c.get("ticker"):
        ticker(c, accent)
        page.append(image("ticker.svg", ", ".join(c["ticker"])))
    if c.get("links"):
        page.append(links(c, accent))
    if c.get("about"):
        about(c, accent)
        page.append(image("about.svg", " ".join(a["text"] for a in c["about"])))
    if c.get("stack"):
        stack(c, accent)
        page.append(image("stack.svg", "Tools: " + ", ".join(c["stack"])))
    if c.get("gif"):
        page.append(gif(c, accent))
    if c.get("projects"):
        page.append(projects(c, accent))
    # stats close the sheet and carry the rounded bottom edge
    if c.get("stats", True):
        # without a token (on your own computer) the numbers stay as dashes
        stats(fetch(login, token) if token else None, accent)
        page.append(image("stats.svg", "GitHub statistics"))
    else:
        save("end.svg", 30, [], bottom=True)
        page.append(image("end.svg", ""))

    # one unbroken line: any whitespace between images would split the sheet
    Path("README.md").write_text("<p>" + "".join(page) + "</p>\n", encoding="utf-8")


if __name__ == "__main__":
    main()
