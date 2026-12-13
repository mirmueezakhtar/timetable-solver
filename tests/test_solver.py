import datetime as dt
import json
from pathlib import Path

import pytest

from timetable_solver import Constraints, DataError, load_sections, parse_time, solve
from timetable_solver.cli import main
from timetable_solver.model import Meeting, Section, parse_day
from timetable_solver.output import render_html, render_ics

EX = Path(__file__).resolve().parent.parent / "examples" / "bscs-fall2026.csv"


def sec(course, s, *meetings, instructor=""):
    return Section(course, s, instructor, meetings=[Meeting(d, parse_time(a), parse_time(b)) for d, a, b in meetings])


def test_parse_time_formats():
    assert parse_time("8:30") == 510
    assert parse_time("0830") == 510
    assert parse_time("1:30 PM") == 810
    assert parse_time("12am") == 0
    with pytest.raises(DataError):
        parse_time("8h")
    with pytest.raises(DataError):
        parse_time("24:10")


def test_parse_day_aliases():
    assert parse_day("thursday") == "Thu"
    assert parse_day("R") == "Thu"
    with pytest.raises(DataError):
        parse_day("Funday")


def test_load_sample_merges_rows_into_sections():
    secs = load_sections(str(EX))
    hu_a = [s for s in secs if s.key == "HU-301-A"][0]
    # one row Mon, one row Thu, same section
    assert [m.day for m in hu_a.meetings] == ["Mon", "Thu"]
    db_a = [s for s in secs if s.key == "CS-301-A"][0]
    assert [m.day for m in db_a.meetings] == ["Mon", "Wed"]


def test_json_input(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"sections": [
        {"course": "cs1", "section": "a", "meetings": [{"day": "Mon", "start": "8:00", "end": "9:00"}]},
        {"course": "cs2", "section": "a", "day": "Mon", "start": "8:30", "end": "9:30"},
        {"course": "cs2", "section": "b", "day": "Tue", "start": "8:30", "end": "9:30"},
    ]}))
    r = solve(load_sections(str(p)))
    assert r.total == 1
    assert sorted(s.key for s in r.timetables[0].sections) == ["CS1-A", "CS2-B"]


def test_bad_rows_give_clear_errors(tmp_path):
    p = tmp_path / "bad.csv"
    p.write_text("course,day,start,end\nCS1,Mon,10:00,9:00\n")
    with pytest.raises(DataError, match="ends before"):
        load_sections(str(p))
    with pytest.raises(DataError, match="not found"):
        load_sections(str(tmp_path / "nope.csv"))


def test_clash_detection_and_touching_classes():
    a = sec("A", "1", ("Mon", "8:00", "9:00"))
    b1 = sec("B", "1", ("Mon", "8:30", "9:30"))
    b2 = sec("B", "2", ("Mon", "9:00", "10:00"))  # back to back is fine
    r = solve([a, b1, b2])
    assert r.total == 1 and sorted(s.key for s in r.timetables[0].sections) == ["A-1", "B-2"]


def test_sample_counts():
    secs = load_sections(str(EX))
    assert solve(secs).total == 352
    assert solve(secs, constraints=Constraints(free_days={"Fri"}, max_gap=90)).total == 9


def test_best_timetable_has_fewest_days():
    best = solve(load_sections(str(EX))).timetables[0]
    assert best.stats["days"] == 3


def test_constraints_exclude_sections_with_reasons():
    secs = load_sections(str(EX))
    r = solve(secs, constraints=Constraints(earliest=parse_time("9:00"), free_days={"Fri"}))
    assert r.total == 0
    assert r.excluded["MA-301"]["C"] == "meets on Fri"
    assert r.excluded["CS-301"]["A"] == "starts too early"


def test_course_with_no_usable_section_is_reported():
    secs = load_sections(str(EX))
    r = solve(secs, ["SE-301"], Constraints(latest=parse_time("12:00")))
    assert r.missing == ["SE-301"]


def test_max_gap_and_per_day():
    a = sec("A", "1", ("Mon", "8:00", "9:00"))
    b = sec("B", "1", ("Mon", "12:00", "13:00"))
    b2 = sec("B", "2", ("Tue", "12:00", "13:00"))
    assert solve([a, b, b2], constraints=Constraints(max_gap=60)).total == 1
    assert solve([a, b, b2], constraints=Constraints(max_per_day=1)).total == 1
    assert solve([a, b, b2]).total == 2


def test_lock_avoid_and_prefer():
    secs = load_sections(str(EX))
    r = solve(secs, ["CS-301"], Constraints(locked={"CS-301": "C"}))
    assert [s.key for s in r.timetables[0].sections] == ["CS-301-C"]
    r = solve(secs, ["CS-303"], Constraints(avoid_instructors={"dr. imran shah"}))
    assert [s.key for s in r.timetables[0].sections] == ["CS-303-C"]
    r = solve(secs, ["SE-301"], Constraints(prefer_instructors={"dr. rabia khan"}))
    assert r.timetables[0].sections[0].instructor == "Dr. Rabia Khan"


def test_limit_marks_truncated():
    r = solve(load_sections(str(EX)), limit=10)
    assert r.truncated and r.total == 10


def test_unknown_course_is_an_error():
    with pytest.raises(DataError, match="no sections for"):
        solve(load_sections(str(EX)), ["CS-999"])


def test_ics_starts_on_the_right_weekday():
    t = solve(load_sections(str(EX)), ["MA-301"], Constraints(locked={"MA-301": "C"})).timetables[0]
    ics = render_ics(t, dt.date(2027, 2, 1), weeks=10)  # 1 Feb 2027 is a Monday, class is on Friday
    assert "DTSTART;TZID=Asia/Karachi:20270205T090000" in ics
    assert "RRULE:FREQ=WEEKLY;COUNT=10;BYDAY=FR" in ics


def test_html_escapes_names():
    s = sec("<b>X", "1", ("Mon", "8:00", "9:00"), instructor="A & B")
    html = render_html(solve([s]))
    assert "&lt;b&gt;X" in html and "A &amp; B" in html


def test_cli_end_to_end(tmp_path, capsys):
    out_html, out_ics = tmp_path / "w.html", tmp_path / "w.ics"
    code = main([str(EX), "--free-days", "Fri", "--max-gap", "90", "--html", str(out_html), "--ics", str(out_ics),
                 "--start", "2027-02-01", "-n", "1"])
    assert code == 0
    assert "Found 9 clash-free timetables" in capsys.readouterr().out
    assert out_html.read_text().startswith("<!doctype html>")
    assert "BEGIN:VCALENDAR" in out_ics.read_text()


def test_cli_exit_codes(capsys):
    assert main([str(EX), "--earliest", "9:00", "--free-days", "Fri"]) == 1
    assert main([str(EX), "--lock", "nonsense"]) == 2
    assert main([str(EX), "--courses", "CS-999"]) == 2
