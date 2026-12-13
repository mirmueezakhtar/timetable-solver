"""Loading course sections from CSV or JSON."""

from __future__ import annotations

import csv
import json
import os
from dataclasses import dataclass, field

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
_DAY_ALIASES = {
    "mon": "Mon", "monday": "Mon", "m": "Mon",
    "tue": "Tue", "tues": "Tue", "tuesday": "Tue", "t": "Tue",
    "wed": "Wed", "wednesday": "Wed", "w": "Wed",
    "thu": "Thu", "thur": "Thu", "thurs": "Thu", "thursday": "Thu", "r": "Thu",
    "fri": "Fri", "friday": "Fri", "f": "Fri",
    "sat": "Sat", "saturday": "Sat", "s": "Sat",
    "sun": "Sun", "sunday": "Sun", "u": "Sun",
}


class DataError(Exception):
    pass


@dataclass(frozen=True)
class Meeting:
    day: str
    start: int  # minutes after midnight
    end: int
    room: str = ""
    kind: str = ""  # lecture, lab, ...

    def overlaps(self, other: "Meeting") -> bool:
        return self.day == other.day and self.start < other.end and other.start < self.end


@dataclass
class Section:
    course: str
    section: str
    instructor: str = ""
    title: str = ""
    credits: float = 0
    meetings: list[Meeting] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.course}-{self.section}"


def parse_day(value: str) -> str:
    v = str(value).strip().lower().rstrip(".")
    if v in _DAY_ALIASES:
        return _DAY_ALIASES[v]
    raise DataError(f"unknown day '{value}' (use Mon, Tue, Wed, Thu, Fri, Sat, Sun)")


def parse_time(value: str) -> int:
    """Accepts 8:30, 08:30, 830, 1:30pm, 13:30."""
    v = str(value).strip().lower().replace(".", ":").replace(" ", "")
    pm = v.endswith("pm")
    am = v.endswith("am")
    v = v.removesuffix("pm").removesuffix("am")
    if ":" in v:
        h, m = v.split(":", 1)
    elif v.isdigit() and len(v) in (3, 4):
        h, m = v[:-2], v[-2:]
    elif v.isdigit():
        h, m = v, "0"
    else:
        raise DataError(f"bad time '{value}' (use HH:MM)")
    try:
        hour, minute = int(h), int(m)
    except ValueError as exc:
        raise DataError(f"bad time '{value}' (use HH:MM)") from exc
    if pm and hour < 12:
        hour += 12
    if am and hour == 12:
        hour = 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise DataError(f"bad time '{value}'")
    return hour * 60 + minute


def fmt_time(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _add_row(sections: dict, row: dict, where: str) -> None:
    def get(*names, default=""):
        for n in names:
            if n in row and str(row[n]).strip() != "":
                return str(row[n]).strip()
        return default

    course = get("course", "code", "course_code")
    sec = get("section", "sec", "group", default="A")
    if not course:
        raise DataError(f"{where}: missing course code")
    days_raw = get("day", "days")
    if not days_raw:
        raise DataError(f"{where}: missing day for {course}")
    start = parse_time(get("start", "from", "start_time"))
    end = parse_time(get("end", "to", "end_time"))
    if end <= start:
        raise DataError(f"{where}: {course} ends before it starts")
    key = (course.upper(), sec.upper())
    if key not in sections:
        try:
            credits = float(get("credits", "cr", default="0"))
        except ValueError:
            credits = 0
        sections[key] = Section(course=course.upper(), section=sec.upper(),
                                instructor=get("instructor", "teacher", "faculty"),
                                title=get("title", "name", "course_name"), credits=credits)
    # "Mon/Wed" or "Mon,Wed" in one row means the same time on both days
    for d in days_raw.replace("/", ",").replace(";", ",").split(","):
        if d.strip():
            sections[key].meetings.append(Meeting(parse_day(d), start, end, get("room", "venue"), get("type", "kind")))


def load_sections(path: str) -> list[Section]:
    if not os.path.exists(path):
        raise DataError(f"file not found: {path}")
    sections: dict = {}
    if path.lower().endswith(".json"):
        with open(path, encoding="utf-8") as fh:
            try:
                data = json.load(fh)
            except json.JSONDecodeError as exc:
                raise DataError(f"{path}: invalid JSON ({exc})") from exc
        rows = data["sections"] if isinstance(data, dict) and "sections" in data else data
        if not isinstance(rows, list):
            raise DataError(f"{path}: expected a list of meetings")
        for i, row in enumerate(rows, 1):
            meetings = row.get("meetings")
            if meetings:
                for m in meetings:
                    _add_row(sections, {**row, **m}, f"{path} item {i}")
            else:
                _add_row(sections, row, f"{path} item {i}")
    else:
        with open(path, encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            if not reader.fieldnames:
                raise DataError(f"{path}: empty file")
            reader.fieldnames = [f.strip().lower() for f in reader.fieldnames]
            for i, row in enumerate(reader, 2):
                if not any((v or "").strip() for v in row.values()):
                    continue
                _add_row(sections, row, f"{path} line {i}")
    if not sections:
        raise DataError(f"{path}: no sections found")
    return list(sections.values())
