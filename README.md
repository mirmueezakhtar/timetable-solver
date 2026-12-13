# timetable-solver

[![tests](https://github.com/mirmueezakhtar/timetable-solver/actions/workflows/tests.yml/badge.svg)](https://github.com/mirmueezakhtar/timetable-solver/actions/workflows/tests.yml)

**Web version: https://mirmueezakhtar.github.io/timetable-solver/** (nothing to install)

Give it the list of course sections your university offers this semester, tell it which courses you're taking and what you want (no classes before 9, Friday off, no huge gaps), and it finds **every** clash-free timetable and ranks them. Then print the best one as a week grid or add it to Google Calendar / your phone as an `.ics` file.

It comes as a Python CLI and as a static web page that runs the same algorithm in the browser.

<img src="docs/screenshot.png" alt="Web version showing the best timetable as a week grid" width="720">

## Why I made it

Course registration week at most Pakistani universities goes like this: the department posts a timetable spreadsheet with 3 or 4 sections per course, and everyone spends an evening with a pen trying combinations, only to find the lab clashes with the lecture. With 8 courses and 2-3 sections each there can be hundreds of combinations. A computer should do this part.

## Install

```bash
pip install git+https://github.com/mirmueezakhtar/timetable-solver
```

Python 3.10+, no other dependencies. Or skip installing and use the [web version](https://mirmueezakhtar.github.io/timetable-solver/).

## Input

A CSV (or JSON) file with one row per class meeting. Rows with the same course and section are joined into one section, so a lecture on Monday and a lab on Thursday can be two rows.

```csv
course,section,title,credits,instructor,day,start,end,room,type
CS-301,A,Database Systems,3,Dr. Ayesha Malik,Mon/Wed,08:00,09:30,CR-12,lecture
CS-301,B,Database Systems,3,Mr. Hamza Qureshi,Tue/Thu,11:00,12:30,CR-14,lecture
CS-301L,A,Database Systems Lab,1,Ms. Sana Iqbal,Thu,14:00,17:00,Lab-3,lab
HU-301,A,Technical and Business Writing,3,Ms. Mariam Tariq,Mon,15:30,17:00,CR-02,lecture
HU-301,A,Technical and Business Writing,3,Ms. Mariam Tariq,Thu,11:00,12:30,CR-02,lecture
```

- `course`, `day`, `start`, `end` are required. `section` defaults to `A`.
- Days: `Mon`, `Monday`, `M`, and several days in one cell with `/` or `,` (`Mon/Wed`).
- Times: `8:30`, `08:30`, `0830`, `1:30pm`.
- If a lab must be taken with a specific lecture section, give it the same course code; otherwise give the lab its own code (like `CS-301L`) so it's picked separately.

`examples/bscs-fall2026.csv` is a full sample for a BSCS 5th semester (8 courses including labs, 22 sections). The names and rooms are made up.

## Usage

All courses in the file, best timetable:

```
$ timetable-solver examples/bscs-fall2026.csv -n 1
Found 352 clash-free timetables (1526 sections tried). Best 1:

#1  score 585  (3 days on campus, 2h 00m of free periods, 08:00 to 17:00)
    CS-301-B, CS-301L-A, CS-303-B, CS-305-B, CS-305L-A, HU-301-C, MA-301-C, SE-301-B
    Tue  08:00-09:30 CS-303/B  09:30-11:00 CS-305/B  11:00-12:30 CS-301/B  12:30-14:00 SE-301/B  14:00-17:00 CS-305L/A
    Thu  08:00-09:30 CS-303/B  09:30-11:00 CS-305/B  11:00-12:30 CS-301/B  12:30-14:00 SE-301/B  14:00-17:00 CS-301L/A
    Fri  09:00-12:00 MA-301/C  14:00-17:00 HU-301/C
```

Only some courses, nothing before 9, Mondays and Fridays off:

```
$ timetable-solver examples/bscs-fall2026.csv --courses CS-301,CS-303,SE-301 --earliest 9:00 --free-days Fri,Mon -n 1
Found 1 clash-free timetable (3 sections tried). Best 1:

#1  score 240  (2 days on campus, no free periods between classes, 11:00 to 15:30)
    CS-301-B, CS-303-C, SE-301-B
    Tue  11:00-12:30 CS-301/B  12:30-14:00 SE-301/B  14:00-15:30 CS-303/C
    Thu  11:00-12:30 CS-301/B  12:30-14:00 SE-301/B  14:00-15:30 CS-303/C

5 sections skipped because of your constraints (use --format json to see why).
```

When nothing fits, it tells you why:

```
$ timetable-solver examples/bscs-fall2026.csv --earliest 9:00 --free-days Fri
No timetable fits these constraints.
  Every course has usable sections, but they always clash or break the gap/per-day limits.
  (8 sections were already ruled out by the time window, free days or instructors.)
Try removing a free day, widening the time window, or raising --max-gap.
```

Export the best one:

```bash
timetable-solver examples/bscs-fall2026.csv --free-days Fri --max-gap 90 \
    --html week.html --ics week.ics --start 2027-02-01 --weeks 16
```

`week.html` is a printable week grid (one page per timetable). `week.ics` has one weekly repeating event per class for 16 weeks, starting on the first matching weekday from `--start`. Import it in Google Calendar (Settings, Import) or open it on your phone.

### Options

| Option | Meaning |
|---|---|
| `-c, --courses` | Course codes to take, comma separated. Default: all in the file. |
| `--earliest HH:MM` | No class starting before this. |
| `--latest HH:MM` | No class ending after this. |
| `--free-days` | Days with no classes, e.g. `Fri` or `Fri,Sat`. |
| `--max-gap MIN` | Longest free period allowed between two classes on the same day. |
| `--max-per-day N` | Most classes on one day. |
| `--avoid "A;B"` | Instructors to avoid (`;` separated). |
| `--prefer "A;B"` | Instructors you like; ranks their sections higher. |
| `--lock COURSE=SEC` | Force a section, e.g. you're already registered in it. Repeatable. |
| `--weight-days`, `--weight-gaps` | Change the ranking (see below). |
| `-n, --show` | How many to print. Default 3. |
| `--limit` | Stop after this many valid timetables. Default 20000. |
| `-f json` | Full results as JSON, including why each skipped section was skipped. |
| `--html FILE`, `--ics FILE` | Exports. `--rank` picks which timetable goes into the `.ics`. |

Exit code is 0 when at least one timetable was found, 1 when none fits, 2 for input errors.

## How it works

1. **Filter.** Every section is checked against the hard limits first (time window, days off, avoided instructors, locked sections). Sections that fail are dropped, and the reason is kept for the "why" message.
2. **Order.** Courses with the fewest remaining sections are placed first. If a course has only one option, any clash with it shows up immediately instead of deep in the search.
3. **Backtrack.** Pick a section for course 1, then for course 2 that doesn't overlap anything chosen so far, and so on. On a clash, try the next section; when a course runs out of sections, go back one step. Classes that only touch (9:30 to 11:00 after 8:00 to 9:30) don't clash.
4. **Check the day limits.** `--max-per-day` is checked while building because the count only grows. `--max-gap` is checked when a timetable is complete, because a later class can fill a gap.
5. **Rank.** Lower score is better: 120 per day on campus, 1 per minute of gaps, a little for every minute before 9:00 or after 16:00, and a bonus for preferred instructors. So one extra day on campus costs about as much as two hours of free periods. Change it with `--weight-days` and `--weight-gaps`.

The sample has 3 x 2 x 3 x 2 x 3 x 2 x 3 x 3 = 1944 combinations; the search tries 1526 section placements to find the 352 that work and takes well under a second. The worst case is still exponential, so `--limit` stops it on huge inputs.

The web page uses a JavaScript copy of the same code (`web/solver.js`). A test runs both on the sample and checks they find the same number of timetables with the same scores in the same order.

## Compared to other tools

- **Doing it on paper / in Excel**: fine for 4 courses, painful for 8 with labs, and easy to miss the best option.
- **Course-planning sites** like Coursicle or university-specific schedulers: nicer, but only for the universities they support. Most Pakistani universities publish timetables as spreadsheets or PDFs, so this tool takes a plain CSV you can build from any of them.

## Limitations

- You have to type or copy the sections into a CSV. There's no PDF importer yet.
- It doesn't know prerequisites, credit hour limits or section capacity.
- Labs that must match their lecture section need to share the course code; there's no "lecture A goes with lab A1 or A2" rule yet.
- Weekly patterns only. Alternate-week labs or one-off sessions can't be expressed.

## Project layout

```
src/timetable_solver/
  model.py     reading CSV/JSON, times and days
  solver.py    filtering, backtracking search, scoring
  output.py    text, JSON, .ics and printable HTML
  cli.py       command line
web/           static web version (index.html, app.js, solver.js, style.css)
examples/      sample BSCS sections
tests/         pytest for Python, node --test for the web solver
```

## Tests

```bash
pip install -e . pytest
pytest -q        # 18 tests
npm test         # 5 tests, Node 22, no packages needed
```

## Things I want to add

- Import from a pasted PDF/Excel timetable
- Linked lecture and lab sections
- Credit hour and per-week hour limits
- Show "almost works" timetables when nothing fits, with what to change

## License

MIT
