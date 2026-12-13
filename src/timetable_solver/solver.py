"""Backtracking search for clash-free timetables.

Courses are tried in order of fewest valid sections first, so dead ends
show up early. Hard constraints (time window, free days, clashes) are
checked while building; gap and per-day limits are checked as soon as a
day's classes could already break them.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from .model import DAYS, DataError, Meeting, Section


@dataclass
class Constraints:
    earliest: int | None = None  # no class before this
    latest: int | None = None  # no class after this
    free_days: set[str] = field(default_factory=set)
    max_gap: int | None = None  # minutes between classes on the same day
    max_per_day: int | None = None  # classes per day
    avoid_instructors: set[str] = field(default_factory=set)
    prefer_instructors: set[str] = field(default_factory=set)
    locked: dict[str, str] = field(default_factory=dict)  # course -> section


@dataclass
class Timetable:
    sections: list[Section]
    score: float = 0.0
    stats: dict = field(default_factory=dict)

    def meetings(self) -> list[tuple[Meeting, Section]]:
        out = [(m, s) for s in self.sections for m in s.meetings]
        return sorted(out, key=lambda x: (DAYS.index(x[0].day), x[0].start))


def _allowed(sec: Section, c: Constraints) -> str | None:
    """Return a reason if the section breaks a hard constraint."""
    if c.locked.get(sec.course) and c.locked[sec.course] != sec.section:
        return "locked to another section"
    if sec.instructor and sec.instructor.lower() in c.avoid_instructors:
        return f"instructor {sec.instructor} avoided"
    for m in sec.meetings:
        if m.day in c.free_days:
            return f"meets on {m.day}"
        if c.earliest is not None and m.start < c.earliest:
            return "starts too early"
        if c.latest is not None and m.end > c.latest:
            return "ends too late"
    # a section can clash with itself if the data has two overlapping rows
    ms = sec.meetings
    for i in range(len(ms)):
        for j in range(i + 1, len(ms)):
            if ms[i].overlaps(ms[j]):
                return "its own meetings overlap"
    return None


def _day_ok(day_meetings: list[Meeting], c: Constraints) -> bool:
    if c.max_per_day is not None and len(day_meetings) > c.max_per_day:
        return False
    if c.max_gap is not None and len(day_meetings) > 1:
        ordered = sorted(day_meetings, key=lambda m: m.start)
        for a, b in zip(ordered, ordered[1:]):
            if b.start - a.end > c.max_gap:
                return False
    return True


def stats(sections: list[Section]) -> dict:
    by_day: dict[str, list[Meeting]] = defaultdict(list)
    for s in sections:
        for m in s.meetings:
            by_day[m.day].append(m)
    gaps = 0
    longest_gap = 0
    earliest = 24 * 60
    latest = 0
    for ms in by_day.values():
        ms.sort(key=lambda m: m.start)
        earliest = min(earliest, ms[0].start)
        latest = max(latest, ms[-1].end)
        for a, b in zip(ms, ms[1:]):
            g = max(0, b.start - a.end)
            gaps += g
            longest_gap = max(longest_gap, g)
    return {
        "days": len(by_day),
        "gap_minutes": gaps,
        "longest_gap": longest_gap,
        "earliest": earliest if by_day else None,
        "latest": latest if by_day else None,
        "classes": sum(len(v) for v in by_day.values()),
    }


def score_timetable(sections: list[Section], c: Constraints, weights: dict | None = None) -> tuple[float, dict]:
    """Lower is better. Each campus day costs about as much as 2 hours of gaps."""
    w = {"day": 120, "gap": 1, "early": 0.5, "late": 0.25, "prefer": -60}
    if weights:
        w.update(weights)
    st = stats(sections)
    score = st["days"] * w["day"] + st["gap_minutes"] * w["gap"]
    for s in sections:
        for m in s.meetings:
            score += max(0, 9 * 60 - m.start) * w["early"]  # pain of 8 am classes
            score += max(0, m.end - 16 * 60) * w["late"]
        if s.instructor and s.instructor.lower() in c.prefer_instructors:
            score += w["prefer"]
    return round(score, 2), st


@dataclass
class SolveResult:
    timetables: list[Timetable]
    explored: int
    truncated: bool
    excluded: dict[str, dict[str, str]]  # course -> {section: reason}
    missing: list[str]
    total: int = 0


def solve(sections: list[Section], courses: list[str] | None = None, constraints: Constraints | None = None,
          limit: int = 20000, top: int = 10, weights: dict | None = None) -> SolveResult:
    c = constraints or Constraints()
    by_course: dict[str, list[Section]] = defaultdict(list)
    for s in sections:
        by_course[s.course].append(s)

    wanted = [x.strip().upper() for x in courses] if courses else sorted(by_course)
    wanted = list(dict.fromkeys(wanted))
    missing = [x for x in wanted if x not in by_course]
    if missing:
        raise DataError(f"no sections for: {', '.join(missing)}")

    options: dict[str, list[Section]] = {}
    excluded: dict[str, dict[str, str]] = {}
    for course in wanted:
        ok = []
        for s in by_course[course]:
            reason = _allowed(s, c)
            if reason:
                excluded.setdefault(course, {})[s.section] = reason
            else:
                ok.append(s)
        options[course] = ok
    if any(not v for v in options.values()):
        return SolveResult([], 0, False, excluded, [k for k, v in options.items() if not v])

    order = sorted(wanted, key=lambda k: len(options[k]))
    found: list[Timetable] = []
    explored = 0
    truncated = False
    chosen: list[Section] = []
    day_load: dict[str, list[Meeting]] = defaultdict(list)

    def place(i: int) -> bool:
        nonlocal explored, truncated
        if i == len(order):
            # gaps can shrink when more classes are added, so check the full days only now
            if all(_day_ok(ms, c) for ms in day_load.values()):
                score, st = score_timetable(chosen, c, weights)
                found.append(Timetable(list(chosen), score, st))
                if len(found) >= limit:
                    truncated = True
                    return False
            return True
        for sec in options[order[i]]:
            explored += 1
            if any(m.overlaps(o) for m in sec.meetings for o in day_load[m.day]):
                continue
            for m in sec.meetings:
                day_load[m.day].append(m)
            # per-day count can only grow, so it is safe to prune here
            if c.max_per_day is None or all(len(day_load[m.day]) <= c.max_per_day for m in sec.meetings):
                chosen.append(sec)
                keep_going = place(i + 1)
                chosen.pop()
            else:
                keep_going = True
            for m in sec.meetings:
                day_load[m.day].remove(m)
            if not keep_going:
                return False
        return True

    place(0)
    found.sort(key=lambda t: (t.score, [s.key for s in sorted(t.sections, key=lambda s: s.course)]))
    return SolveResult(found[:top] if top else found, explored, truncated, excluded, [], len(found))
