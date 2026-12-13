"""Text, JSON, iCalendar and HTML output."""

from __future__ import annotations

import datetime as dt
import html
import json
from collections import defaultdict

from .model import DAYS, fmt_time
from .solver import SolveResult, Timetable


def _days_used(t: Timetable) -> list[str]:
    used = {m.day for m, _ in t.meetings()}
    return [d for d in DAYS if d in used]


def describe(t: Timetable) -> str:
    st = t.stats
    gap = (f"{st['gap_minutes'] // 60}h {st['gap_minutes'] % 60:02d}m of free periods" if st["gap_minutes"]
           else "no free periods between classes")
    return (f"{st['days']} days on campus, {gap}, "
            f"{fmt_time(st['earliest'])} to {fmt_time(st['latest'])}")


def render_text(result: SolveResult, show: int = 3) -> str:
    out: list[str] = []
    if not result.timetables:
        out.append("No timetable fits these constraints.")
        for course in result.missing:
            reasons = result.excluded.get(course, {})
            why = "; ".join(f"{sec}: {r}" for sec, r in sorted(reasons.items()))
            out.append(f"  {course} has no usable section ({why})")
        if not result.missing:
            out.append("  Every course has usable sections, but they always clash or break the gap/per-day limits.")
            n = sum(len(v) for v in result.excluded.values())
            if n:
                out.append(f"  ({n} sections were already ruled out by the time window, free days or instructors.)")
        out.append("Try removing a free day, widening the time window, or raising --max-gap.")
        return "\n".join(out)

    more = "+" if result.truncated else ""
    noun = "timetable" if result.total == 1 and not more else "timetables"
    out.append(f"Found {result.total}{more} clash-free {noun} ({result.explored} sections tried). Best {min(show, len(result.timetables))}:")
    for rank, t in enumerate(result.timetables[:show], 1):
        out.append("")
        out.append(f"#{rank}  score {t.score:g}  ({describe(t)})")
        out.append("    " + ", ".join(s.key for s in sorted(t.sections, key=lambda s: s.course)))
        by_day = defaultdict(list)
        for m, s in t.meetings():
            by_day[m.day].append((m, s))
        for day in _days_used(t):
            items = "  ".join(f"{fmt_time(m.start)}-{fmt_time(m.end)} {s.course}{'/' + s.section if s.section else ''}"
                              for m, s in by_day[day])
            out.append(f"    {day}  {items}")
    if result.excluded:
        n = sum(len(v) for v in result.excluded.values())
        out.append("")
        out.append(f"{n} section{'s' if n != 1 else ''} skipped because of your constraints (use --format json to see why).")
    return "\n".join(out)


def to_dict(t: Timetable, rank: int) -> dict:
    return {
        "rank": rank,
        "score": t.score,
        "stats": t.stats,
        "sections": [
            {
                "course": s.course, "section": s.section, "title": s.title, "instructor": s.instructor,
                "credits": s.credits,
                "meetings": [{"day": m.day, "start": fmt_time(m.start), "end": fmt_time(m.end),
                              "room": m.room, "type": m.kind} for m in s.meetings],
            }
            for s in sorted(t.sections, key=lambda s: s.course)
        ],
    }


def render_json(result: SolveResult) -> str:
    return json.dumps({
        "total": result.total,
        "truncated": result.truncated,
        "explored": result.explored,
        "excluded": result.excluded,
        "no_section_left": result.missing,
        "timetables": [to_dict(t, i) for i, t in enumerate(result.timetables, 1)],
    }, indent=2)


def _ics_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def render_ics(t: Timetable, start_date: dt.date, weeks: int = 16, tz: str = "Asia/Karachi") -> str:
    """One weekly repeating event per meeting, starting the first matching day on or after start_date."""
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//timetable-solver//EN", "CALSCALE:GREGORIAN",
             f"X-WR-TIMEZONE:{tz}"]
    if tz == "Asia/Karachi":
        # Pakistan has no daylight saving, so one fixed offset is enough
        lines += ["BEGIN:VTIMEZONE", "TZID:Asia/Karachi", "BEGIN:STANDARD", "DTSTART:19700101T000000",
                  "TZOFFSETFROM:+0500", "TZOFFSETTO:+0500", "TZNAME:PKT", "END:STANDARD", "END:VTIMEZONE"]
    byday = {"Mon": "MO", "Tue": "TU", "Wed": "WE", "Thu": "TH", "Fri": "FR", "Sat": "SA", "Sun": "SU"}
    for i, (m, s) in enumerate(t.meetings()):
        offset = (DAYS.index(m.day) - start_date.weekday()) % 7
        day = start_date + dt.timedelta(days=offset)
        begin = dt.datetime.combine(day, dt.time(m.start // 60, m.start % 60))
        end = dt.datetime.combine(day, dt.time(m.end // 60, m.end % 60))
        title = f"{s.course} {s.title}".strip() + (f" ({m.kind})" if m.kind else "")
        desc = f"Section {s.section}" + (f", {s.instructor}" if s.instructor else "")
        lines += [
            "BEGIN:VEVENT",
            f"UID:{s.course}-{s.section}-{m.day}-{m.start}-{i}@timetable-solver",
            f"DTSTAMP:{stamp}",
            f"DTSTART;TZID={tz}:{begin:%Y%m%dT%H%M%S}",
            f"DTEND;TZID={tz}:{end:%Y%m%dT%H%M%S}",
            f"RRULE:FREQ=WEEKLY;COUNT={weeks};BYDAY={byday[m.day]}",
            f"SUMMARY:{_ics_escape(title)}",
            f"DESCRIPTION:{_ics_escape(desc)}",
        ]
        if m.room:
            lines.append(f"LOCATION:{_ics_escape(m.room)}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


_COLORS = ["#dbeafe", "#dcfce7", "#fef3c7", "#fce7f3", "#e0e7ff", "#ccfbf1", "#fee2e2", "#ede9fe", "#ffedd5", "#e2e8f0"]


def render_html(result: SolveResult, show: int = 3, title: str = "My timetable") -> str:
    """Printable week grid, one page per timetable."""
    parts = [f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{html.escape(title)}</title>
<style>
body{{font-family:system-ui,Segoe UI,Roboto,sans-serif;margin:24px;color:#111}}
h1{{font-size:20px;margin:0 0 4px}} .meta{{color:#555;margin:0 0 12px;font-size:13px}}
.tt{{page-break-after:always;margin-bottom:36px}} .tt:last-child{{page-break-after:auto}}
.grid{{display:grid;grid-template-columns:52px repeat(var(--days),1fr);position:relative;border:1px solid #ccc;border-radius:6px;overflow:hidden}}
.head{{background:#f3f4f6;font-weight:600;font-size:13px;padding:6px;text-align:center;border-bottom:1px solid #ccc}}
.col{{position:relative;border-left:1px solid #e5e7eb;height:var(--h)}}
.hours{{position:relative;height:var(--h);font-size:11px;color:#666}}
.hours span{{position:absolute;right:6px;transform:translateY(-50%)}} .hours span:first-child{{transform:none}} .hours span:last-child{{transform:translateY(-100%)}}
.line{{position:absolute;left:0;right:0;border-top:1px dashed #eee}}
.ev{{position:absolute;left:3px;right:3px;border-radius:5px;padding:3px 5px;font-size:11.5px;line-height:1.25;overflow:hidden;border:1px solid rgba(0,0,0,.08)}}
.ev b{{display:block;font-size:12px}}
table.list{{border-collapse:collapse;margin-top:10px;font-size:12.5px}} .list td,.list th{{border:1px solid #ddd;padding:3px 8px;text-align:left}}
@media print{{body{{margin:10mm}}}}
</style></head><body>"""]
    if not result.timetables:
        parts.append("<p>No timetable fits these constraints.</p></body></html>")
        return "".join(parts)
    for rank, t in enumerate(result.timetables[:show], 1):
        days = _days_used(t) or DAYS[:5]
        first = (t.stats["earliest"] // 60) * 60
        last = -(-t.stats["latest"] // 60) * 60
        px = 1.1  # pixels per minute
        height = int((last - first) * px)
        colors = {}
        for s in sorted(t.sections, key=lambda s: s.course):
            colors[s.course] = _COLORS[len(colors) % len(_COLORS)]
        parts.append(f'<section class="tt"><h1>{html.escape(title)} #{rank}</h1>'
                     f'<p class="meta">{html.escape(describe(t))}. Score {t.score:g}.</p>')
        parts.append(f'<div class="grid" style="--days:{len(days)};--h:{height}px"><div class="head"></div>')
        parts += [f'<div class="head">{d}</div>' for d in days]
        hours = "".join(f'<span style="top:{int((h - first) * px)}px">{fmt_time(h)}</span>'
                        for h in range(first, last + 1, 60))
        parts.append(f'<div class="hours">{hours}</div>')
        for d in days:
            parts.append('<div class="col">')
            for h in range(first, last + 1, 60):
                parts.append(f'<div class="line" style="top:{int((h - first) * px)}px"></div>')
            for m, s in t.meetings():
                if m.day != d:
                    continue
                top = int((m.start - first) * px)
                h = int((m.end - m.start) * px) - 2
                room = f" · {html.escape(m.room)}" if m.room else ""
                parts.append(f'<div class="ev" style="top:{top}px;height:{h}px;background:{colors[s.course]}">'
                             f'<b>{html.escape(s.course)} ({html.escape(s.section)})</b>'
                             f'{fmt_time(m.start)}-{fmt_time(m.end)}{room}<br>{html.escape(s.instructor)}</div>')
            parts.append("</div>")
        parts.append("</div><table class=\"list\"><tr><th>Course</th><th>Section</th><th>Title</th><th>Instructor</th></tr>")
        for s in sorted(t.sections, key=lambda s: s.course):
            parts.append(f"<tr><td>{html.escape(s.course)}</td><td>{html.escape(s.section)}</td>"
                         f"<td>{html.escape(s.title)}</td><td>{html.escape(s.instructor)}</td></tr>")
        parts.append("</table></section>")
    parts.append("</body></html>")
    return "\n".join(parts)
