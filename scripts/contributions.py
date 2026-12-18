"""Refresh the public GitHub profile assets. Python 3.10+, standard library only."""
from __future__ import annotations

import collections
import datetime as dt
import html
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import time
from urllib.request import Request, urlopen
import xml.etree.ElementTree as XML

USER = "AbdallahThyab1"
ROOT = Path(__file__).resolve().parents[1] / "assets"
DAY = dt.timedelta(days=1)
INK, SOFT, MINT, LILAC = "#F0F8FC", "#ACC1CE", "#8EF4D0", "#B3A3FF"
RAMP = ["#1D3040", "#245746", "#32846D", "#53BD99", MINT]
ACCENTS = [MINT, LILAC, "#71B8F6", "#FFC981", "#F195AF", "#72D9E1"]


def fetch(url: str) -> str:
    headers = {"User-Agent": "AbdallahThyab1-profile", "Accept-Language": "en-US,en;q=0.8"}
    if url.startswith("https://api.github.com/") and os.environ.get("GH_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers=headers), timeout=25) as response:
                return response.read().decode("utf-8")
        except (OSError, UnicodeError):
            if attempt == 2:
                raise
            time.sleep(2 ** (attempt + 1))
    raise RuntimeError("No response from GitHub")


class Calendar(HTMLParser):
    """Pair GitHub's date squares with their accessible daily count labels."""
    def __init__(self) -> None:
        super().__init__()
        self.cells = {}
        self.labels = {}
        self.active = None

    def handle_starttag(self, tag, attributes):
        a = dict(attributes)
        if a.get("data-date") and a.get("data-level") is not None and a.get("id"):
            self.cells[a["id"]] = (dt.date.fromisoformat(a["data-date"]), int(a["data-level"]))
        if tag == "tool-tip" and a.get("for"):
            self.active = a["for"]
            self.labels[self.active] = ""

    def handle_data(self, data):
        if self.active:
            self.labels[self.active] += data

    def handle_endtag(self, tag):
        if tag == "tool-tip":
            self.active = None

    def days(self, today):
        series = {}
        for key, (date, level) in self.cells.items():
            if not 0 <= level < len(RAMP):
                raise ValueError("Unexpected GitHub contribution level")
            match = re.match(r"(No|[\d,]+) contributions?\b", self.labels.get(key, "").strip(), re.I)
            if not match:
                raise ValueError(f"Missing count on {date}. Keeping prior charts.")
            label = match[1].lower().replace(",", "")
            count = 0 if label == "no" else int(label)
            if (level == 0) != (count == 0):
                raise ValueError("Inconsistent calendar labels")
            if date <= today:
                series[date] = (count, level)
        if not series or not 0 <= (today - max(series)).days <= 2:
            raise ValueError("Missing or stale calendar. Keeping prior charts.")
        end = max(series)
        dates = [end - i * DAY for i in reversed(range(365))]
        if not all(d in series for d in dates):
            raise ValueError("Incomplete calendar. Keeping prior charts.")
        return {d: series[d] for d in dates}


def repositories():
    result = {}
    page = 1
    while True:
        query = "?per_page=100" + (f"&page={page}" if page > 1 else "")
        rows = json.loads(fetch(f"https://api.github.com/users/{USER}/repos{query}"))
        if not isinstance(rows, list):
            raise RuntimeError("Failed to load GitHub repositories")
        for item in rows:
            if not item["private"] and not item["fork"] and item["owner"]["login"].lower() == USER.lower():
                result[item["id"]] = item["language"]
        if len(rows) < 100:
            break
        page += 1
    if not result:
        raise ValueError("GitHub returned no public repositories")
    return result


def canvas(w, h, title, desc, contents):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-labelledby="t d">
<title id="t">{html.escape(title)}</title><desc id="d">{html.escape(desc)}</desc>
<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#101D2B"/><stop offset="1" stop-color="#09131E"/></linearGradient></defs>
<rect x=".65" y=".65" width="{w-1.3}" height="{h-1.3}" fill="url(#bg)" stroke="#2A414F" stroke-width="1.3" rx="17"/>
<g font-family="Arial, Helvetica, sans-serif">{contents}</g>
</svg>
"""


def label(x, y, string, size=14, color=SOFT, weight=400, anchor="start"):
    return (f'<text x="{x}" y="{y}" fill="{color}" font-weight="{weight}" '
            f'font-size="{size}" text-anchor="{anchor}">{html.escape(str(string))}</text>')


def streaks(counts):
    best = run = 0
    for n in counts:
        run = run + 1 if n else 0
        best = max(best, run)
    # Consecutive active days through the most recent calendar date, including it.
    return run, best


def overview(series, repos):
    counts = [n for n, _ in series.values()]
    current, best = streaks(counts)
    active = sum(n > 0 for n in counts)
    body = label(22, 33, "GitHub overview", 19, INK, 700)
    body += label(408, 33, "365 DAYS", 11, MINT, 700, "end")
    body += '<path d="M22 47H408M207 61V169" stroke="#2D414F"/>'
    entries = [(22, 87, len(repos), "Public repos"), (230, 87, active, "Active days"),
               (22, 151, current, "Current streak"), (230, 151, best, "Longest streak")]
    for x, y, n, caption in entries:
        value = f"{n}d" if "streak" in caption else str(n)
        body += label(x, y, value, 29, MINT if x == 22 else LILAC, 700)
        body += label(x, y+20, caption, 14.5)
    body += label(22, 198, "Repository count excludes forks.", 12.5)
    desc = f"{len(repos)} owned public non-fork repositories. {active} active days. Current streak {current}d. Best streak {best}d in this 365-day window."
    return canvas(430, 215, "GitHub overview", desc, body)


def languages(repos):
    counts = collections.Counter(name for name in repos.values() if name)
    total = sum(counts.values())
    pairs = sorted(counts.items(), key=lambda p: (-p[1], p[0]))
    if len(pairs) > 6:
        pairs = pairs[:5] + [("Other", sum(n for _, n in pairs[5:]))]
    body = label(22, 33, "Primary languages", 19, INK, 700)
    body += label(408, 33, f"{total} REPOS", 11, LILAC, 700, "end")
    body += '<clipPath id="bar"><rect x="22" y="57" width="386" height="11" rx="5.5"/></clipPath>'
    start = 22.
    for i, (lang, count) in enumerate(pairs):
        color = ACCENTS[i]
        width = count * 386 / total
        body += f'<rect clip-path="url(#bar)" x="{start:.3f}" y="57" width="{width:.3f}" height="11" fill="{color}"/>'
        start += width
        x, y = 26 + (i % 2) * 200, 99 + (i // 2) * 30
        name = lang if len(lang) <= 15 else lang[:14] + "…"
        body += f'<circle cx="{x}" cy="{y-5}" r="4.7" fill="{color}"/>'
        body += label(x+13, y, name, 15, INK) + label(x+174, y, count, 15, color, 700, "end")
    if not pairs:
        body += label(22, 112, "No primary languages reported.")
    body += label(22, 198, "One primary language per classified repository.", 12.5)
    return canvas(430, 215, "Primary languages", ", ".join(f"{s} {n}" for s, n in pairs), body)


def heatmap(series):
    first, last = min(series), max(series)
    origin = first - DAY * ((first.weekday() + 1) % 7)
    total = sum(n for n, _ in series.values())
    title = f"{total:,} contributions" if total != 1 else "1 contribution"
    period = f"{first:%d %b %Y} – {last:%d %b %Y}"
    body = label(23, 34, title, 21, INK, 700)
    body += label(845, 34, period, 15, SOFT, 400, "end")
    step = 14.7
    prev = -4
    for date, (n, level) in sorted(series.items()):
        week, row = divmod((date - origin).days, 7)
        x, y = 60 + week * step, 76 + row * step
        if date.day == 1 and week >= prev + 3 and week <= 51:
            body += label(round(x, 1), 63, date.strftime("%b"), 12.5)
            prev = week
        tip = f'{date.isoformat()} · {n} contribution' + ('s' if n != 1 else '')
        body += f'<rect x="{x:.1f}" y="{y:.1f}" rx="2.6" width="11.7" height="11.7" fill="{RAMP[level]}"><title>{tip}</title></rect>\n'
    for row, name in [(1, "Mon"), (3, "Wed"), (5, "Fri")]:
        body += label(22, round(85.5 + step * row, 1), name, 12.5)
    body += label(695, 201, "Less", 12)
    for i, color in enumerate(RAMP):
        body += f'<rect x="{730+15*i}" y="191" rx="2.5" width="11.7" height="11.7" fill="{color}"/>'
    body += label(812, 201, "More", 12)
    return canvas(868, 218, title, "Public GitHub calendar, " + period, body)


def compact_map(series):
    """Fold the same 365 days into two rows for phone screens."""
    first, last = min(series), max(series)
    origin = first - DAY * ((first.weekday() + 1) % 7)
    count = sum(n for n, _ in series.values())
    title = f"{count:,} contributions" if count != 1 else "1 contribution"
    period = f"{first:%d %b %Y} – {last:%d %b %Y}"
    body = label(19, 33, title, 19, INK, 700)
    body += label(19, 56, period, 14)
    step = 13.25
    for panel in (0, 1):
        start = panel * 26
        stop = 26 if panel == 0 else 53
        previous = -3
        top = 98 + 132 * panel
        for date, (n, level) in sorted(series.items()):
            week, row = divmod((date-origin).days, 7)
            if not start <= week < stop:
                continue
            col = week - start
            x, y = 50 + col * step, top + row * step
            if date.day == 1 and col >= previous + 3 and col <= 24:
                body += label(round(x, 2), top-11, date.strftime("%b"), 12.2)
                previous = col
            body += f'<rect x="{x:.2f}" y="{y:.2f}" width="10.6" height="10.6" rx="2.3" fill="{RAMP[level]}"><title>{date.isoformat()} · {n}</title></rect>\n'
        for row, name in [(1, "Mon"), (3, "Wed"), (5, "Fri")]:
            body += label(15, round(top + 9 + row*step, 2), name, 12)
    return canvas(430, 343, title, period, body)


def main():
    calendar = Calendar()
    calendar.feed(fetch(f"https://github.com/users/{USER}/contributions"))
    calendar.close()
    series = calendar.days(dt.datetime.now(dt.timezone.utc).date())
    repos = repositories()
    charts = {"overview": overview(series, repos), "languages": languages(repos), "contributions": heatmap(series), "calendar-compact": compact_map(series)}
    for svg in charts.values():
        XML.fromstring(svg)
    ROOT.mkdir(parents=True, exist_ok=True)
    for name, svg in charts.items():
        (ROOT / f"{name}.svg").write_text(svg, encoding="utf-8")
    print(f"Updated through {max(series)}. {sum(n for n, _ in series.values())} contributions, {len(repos)} repositories.")


if __name__ == "__main__":
    main()
