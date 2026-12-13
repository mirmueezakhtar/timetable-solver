# Changelog

## 1.0.0 (2026-12-13)

First release.

- CSV and JSON input, one row per meeting, flexible day and time formats
- Backtracking search with most-constrained-course-first ordering
- Constraints: courses to take, earliest and latest time, days off, longest gap, classes per day, avoided and preferred instructors, locked sections
- Ranking by days on campus, free periods, early and late classes, preferred instructors, with adjustable weights
- Clear explanation when no timetable fits
- Text and JSON output, printable HTML week grid, .ics calendar export with weekly repeats
- Static web version with the same solver in JavaScript, tested against the Python output
- Sample BSCS semester data, 18 Python tests, 5 web tests, CI and GitHub Pages
