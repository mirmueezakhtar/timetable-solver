import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { parseCSV, loadSections, solve, parseTime, toICS, sectionKey } from '../web/solver.js';

const read = (p) => readFileSync(new URL(p, import.meta.url), 'utf8');
const sections = loadSections(parseCSV(read('../examples/bscs-fall2026.csv')));

function same(fixture, result) {
  const py = JSON.parse(read(fixture));
  assert.equal(result.total, py.total);
  assert.deepEqual(result.timetables.map((t) => t.score), py.timetables.map((t) => t.score));
  assert.deepEqual(
    result.timetables.map((t) => t.sections.map(sectionKey).sort()),
    py.timetables.map((t) => t.sections.map((s) => `${s.course}-${s.section}`).sort()),
  );
}

test('js solver matches the python cli on the sample', () => {
  same('./fixtures/sample-all.json', solve(sections, null, {}, { top: 5 }));
});

test('js solver matches the python cli with free day and gap limit', () => {
  same('./fixtures/sample-fri-gap90.json', solve(sections, null, { freeDays: new Set(['Fri']), maxGap: 90 }, { top: 5 }));
});

test('csv parser handles quotes, CRLF and blank lines', () => {
  const rows = parseCSV('course,title,day,start,end\r\nX,"Intro, part 1",Mon,8:00,9:00\r\n\r\n');
  assert.equal(rows.length, 1);
  assert.equal(rows[0].title, 'Intro, part 1');
});

test('time parsing matches python', () => {
  assert.equal(parseTime('1:30pm'), 13 * 60 + 30);
  assert.equal(parseTime('0830'), 510);
  assert.equal(parseTime('12am'), 0);
  assert.throws(() => parseTime('25:00'));
});

test('ics export has one event per meeting and a timezone', () => {
  const t = solve(sections, null, {}, { top: 1 }).timetables[0];
  const ics = toICS(t, '2027-02-01');
  const n = t.sections.reduce((a, s) => a + s.meetings.length, 0);
  assert.equal(ics.split('BEGIN:VEVENT').length - 1, n);
  assert.match(ics, /BEGIN:VTIMEZONE/);
  assert.match(ics, /DTSTART;TZID=Asia\/Karachi:2027020[0-9]T/);
});
