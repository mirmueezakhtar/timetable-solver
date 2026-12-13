"""Command line interface."""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys

from . import __version__
from .model import DataError, load_sections, parse_day, parse_time
from .output import render_html, render_ics, render_json, render_text
from .solver import Constraints, solve


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="timetable-solver",
        description="Find clash-free timetables from a list of course sections.",
        epilog="examples:\n"
               "  timetable-solver sections.csv\n"
               "  timetable-solver sections.csv --courses CS-301,CS-303,SE-301 --free-days Fri --earliest 9:00\n"
               "  timetable-solver sections.csv --max-gap 90 --html week.html --ics week.ics --start 2027-02-01",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("file", help="CSV or JSON with one row per class meeting")
    p.add_argument("-c", "--courses", help="comma separated course codes to take (default: every course in the file)")
    p.add_argument("--earliest", metavar="HH:MM", help="no class before this time")
    p.add_argument("--latest", metavar="HH:MM", help="no class ending after this time")
    p.add_argument("--free-days", metavar="DAYS", help="days with no classes, e.g. Fri or Fri,Sat")
    p.add_argument("--max-gap", type=int, metavar="MIN", help="longest free period between classes on a day, in minutes")
    p.add_argument("--max-per-day", type=int, metavar="N", help="most classes on one day")
    p.add_argument("--avoid", metavar="NAMES", help="instructors to avoid, separated by ';'")
    p.add_argument("--prefer", metavar="NAMES", help="instructors you'd like, separated by ';' (ranks them higher)")
    p.add_argument("--lock", metavar="COURSE=SEC", action="append", default=[],
                   help="fix a course to one section, e.g. --lock CS-301=B (repeatable)")
    p.add_argument("--weight-days", type=float, help="ranking cost per campus day (default 120)")
    p.add_argument("--weight-gaps", type=float, help="ranking cost per minute of gap (default 1)")
    p.add_argument("-n", "--show", type=int, default=3, help="how many timetables to print (default 3)")
    p.add_argument("--limit", type=int, default=20000, help="stop after this many valid timetables (default 20000)")
    p.add_argument("-f", "--format", choices=["text", "json"], default="text")
    p.add_argument("--html", metavar="FILE", help="write a printable week grid of the best timetables")
    p.add_argument("--ics", metavar="FILE", help="write the best timetable as a calendar file")
    p.add_argument("--rank", type=int, default=1, help="which timetable to export with --ics (default 1)")
    p.add_argument("--start", metavar="YYYY-MM-DD", help="first day of the semester for --ics (default: next Monday)")
    p.add_argument("--weeks", type=int, default=16, help="semester length in weeks for --ics (default 16)")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def _split(value: str | None, sep: str = ",") -> list[str]:
    return [v.strip() for v in value.split(sep) if v.strip()] if value else []


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        sections = load_sections(args.file)
        locked = {}
        for item in args.lock:
            if "=" not in item:
                raise DataError(f"--lock expects COURSE=SECTION, got '{item}'")
            course, sec = item.split("=", 1)
            locked[course.strip().upper()] = sec.strip().upper()
        c = Constraints(
            earliest=parse_time(args.earliest) if args.earliest else None,
            latest=parse_time(args.latest) if args.latest else None,
            free_days={parse_day(d) for d in _split(args.free_days)},
            max_gap=args.max_gap,
            max_per_day=args.max_per_day,
            avoid_instructors={x.lower() for x in _split(args.avoid, ";")},
            prefer_instructors={x.lower() for x in _split(args.prefer, ";")},
            locked=locked,
        )
        weights = {}
        if args.weight_days is not None:
            weights["day"] = args.weight_days
        if args.weight_gaps is not None:
            weights["gap"] = args.weight_gaps
        result = solve(sections, _split(args.courses) or None, c, limit=args.limit,
                       top=max(args.show, args.rank, 1), weights=weights)
    except DataError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(render_json(result) if args.format == "json" else render_text(result, args.show))

    if args.html:
        with open(args.html, "w", encoding="utf-8") as fh:
            fh.write(render_html(result, args.show, title=os.path.splitext(os.path.basename(args.file))[0]))
        print(f"wrote {args.html}", file=sys.stderr)

    if args.ics:
        if len(result.timetables) < args.rank:
            print("error: nothing to export, no timetable at that rank", file=sys.stderr)
            return 1
        if args.start:
            try:
                start = dt.date.fromisoformat(args.start)
            except ValueError:
                print(f"error: --start must be YYYY-MM-DD, got '{args.start}'", file=sys.stderr)
                return 2
        else:
            today = dt.date.today()
            start = today + dt.timedelta(days=(7 - today.weekday()) % 7 or 7)
        with open(args.ics, "w", encoding="utf-8", newline="") as fh:
            fh.write(render_ics(result.timetables[args.rank - 1], start, args.weeks))
        print(f"wrote {args.ics} (timetable #{args.rank}, {args.weeks} weeks from {start})", file=sys.stderr)

    return 0 if result.timetables else 1


def run() -> int:
    try:
        return main()
    except BrokenPipeError:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        return 0
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(run())
