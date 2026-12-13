// Browser port of src/timetable_solver (model.py + solver.py).
// tests/web.test.mjs checks it against the Python output for the sample data.

export const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const DAY_ALIASES = {
  mon: 'Mon', monday: 'Mon', m: 'Mon', tue: 'Tue', tues: 'Tue', tuesday: 'Tue', t: 'Tue',
  wed: 'Wed', wednesday: 'Wed', w: 'Wed', thu: 'Thu', thur: 'Thu', thurs: 'Thu', thursday: 'Thu', r: 'Thu',
  fri: 'Fri', friday: 'Fri', f: 'Fri', sat: 'Sat', saturday: 'Sat', s: 'Sat', sun: 'Sun', sunday: 'Sun', u: 'Sun',
};

export function parseDay(v) {
  const d = DAY_ALIASES[String(v).trim().toLowerCase().replace(/\.$/, '')];
  if (!d) throw new Error(`unknown day '${v}'`);
  return d;
}

export function parseTime(value) {
  let v = String(value).trim().toLowerCase().replace(/\./g, ':').replace(/\s/g, '');
  const pm = v.endsWith('pm');
  const am = v.endsWith('am');
  v = v.replace(/(am|pm)$/, '');
  let h; let m;
  if (v.includes(':')) [h, m] = v.split(':');
  else if (/^\d{3,4}$/.test(v)) { h = v.slice(0, -2); m = v.slice(-2); }
  else if (/^\d+$/.test(v)) { h = v; m = '0'; }
  else throw new Error(`bad time '${value}'`);
  let hour = Number(h); const minute = Number(m);
  if (!Number.isInteger(hour) || !Number.isInteger(minute)) throw new Error(`bad time '${value}'`);
  if (pm && hour < 12) hour += 12;
  if (am && hour === 12) hour = 0;
  if (hour < 0 || hour > 23 || minute < 0 || minute > 59) throw new Error(`bad time '${value}'`);
  return hour * 60 + minute;
}

export const fmtTime = (x) => `${String(Math.floor(x / 60)).padStart(2, '0')}:${String(x % 60).padStart(2, '0')}`;

// Small CSV parser that handles quoted fields with commas.
export function parseCSV(text) {
  const rows = [];
  let row = [''];
  let q = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (q) {
      if (ch === '"' && text[i + 1] === '"') { row[row.length - 1] += '"'; i++; }
      else if (ch === '"') q = false;
      else row[row.length - 1] += ch;
    } else if (ch === '"') q = true;
    else if (ch === ',') row.push('');
    else if (ch === '\n') { rows.push(row); row = ['']; }
    else if (ch !== '\r') row[row.length - 1] += ch;
  }
  if (row.length > 1 || row[0] !== '') rows.push(row);
  const header = (rows.shift() || []).map((h) => h.trim().toLowerCase().replace(/^\ufeff/, ''));
  return rows.filter((r) => r.some((c) => c.trim())).map((r) => Object.fromEntries(header.map((h, i) => [h, (r[i] || '').trim()])));
}

export function loadSections(rows) {
  const map = new Map();
  rows.forEach((row, i) => {
    const get = (...names) => { for (const n of names) if (row[n] !== undefined && String(row[n]).trim() !== '') return String(row[n]).trim(); return ''; };
    const course = get('course', 'code', 'course_code').toUpperCase();
    const section = (get('section', 'sec', 'group') || 'A').toUpperCase();
    if (!course) throw new Error(`row ${i + 2}: missing course code`);
    const daysRaw = get('day', 'days');
    if (!daysRaw) throw new Error(`row ${i + 2}: missing day for ${course}`);
    const start = parseTime(get('start', 'from', 'start_time'));
    const end = parseTime(get('end', 'to', 'end_time'));
    if (end <= start) throw new Error(`row ${i + 2}: ${course} ends before it starts`);
    const key = `${course}|${section}`;
    if (!map.has(key)) {
      map.set(key, { course, section, instructor: get('instructor', 'teacher', 'faculty'), title: get('title', 'name', 'course_name'), credits: Number(get('credits', 'cr')) || 0, meetings: [] });
    }
    for (const d of daysRaw.replace(/[/;]/g, ',').split(',')) {
      if (d.trim()) map.get(key).meetings.push({ day: parseDay(d), start, end, room: get('room', 'venue'), kind: get('type', 'kind') });
    }
  });
  if (!map.size) throw new Error('no sections found');
  return [...map.values()];
}

const overlaps = (a, b) => a.day === b.day && a.start < b.end && b.start < a.end;
export const sectionKey = (s) => `${s.course}-${s.section}`;

function allowed(sec, c) {
  if (c.locked?.[sec.course] && c.locked[sec.course] !== sec.section) return 'locked to another section';
  if (sec.instructor && c.avoid?.has(sec.instructor.toLowerCase())) return `instructor ${sec.instructor} avoided`;
  for (const m of sec.meetings) {
    if (c.freeDays?.has(m.day)) return `meets on ${m.day}`;
    if (c.earliest != null && m.start < c.earliest) return 'starts too early';
    if (c.latest != null && m.end > c.latest) return 'ends too late';
  }
  for (let i = 0; i < sec.meetings.length; i++) for (let j = i + 1; j < sec.meetings.length; j++) {
    if (overlaps(sec.meetings[i], sec.meetings[j])) return 'its own meetings overlap';
  }
  return null;
}

function dayOk(ms, c) {
  if (c.maxPerDay != null && ms.length > c.maxPerDay) return false;
  if (c.maxGap != null && ms.length > 1) {
    const o = [...ms].sort((a, b) => a.start - b.start);
    for (let i = 1; i < o.length; i++) if (o[i].start - o[i - 1].end > c.maxGap) return false;
  }
  return true;
}

export function stats(sections) {
  const byDay = new Map();
  for (const s of sections) for (const m of s.meetings) { if (!byDay.has(m.day)) byDay.set(m.day, []); byDay.get(m.day).push(m); }
  let gaps = 0; let longest = 0; let earliest = 24 * 60; let latest = 0; let classes = 0;
  for (const ms of byDay.values()) {
    ms.sort((a, b) => a.start - b.start);
    earliest = Math.min(earliest, ms[0].start);
    latest = Math.max(latest, ms[ms.length - 1].end);
    classes += ms.length;
    for (let i = 1; i < ms.length; i++) { const g = Math.max(0, ms[i].start - ms[i - 1].end); gaps += g; longest = Math.max(longest, g); }
  }
  return { days: byDay.size, gap_minutes: gaps, longest_gap: longest, earliest: byDay.size ? earliest : null, latest: byDay.size ? latest : null, classes };
}

export function score(sections, c, weights = {}) {
  const w = { day: 120, gap: 1, early: 0.5, late: 0.25, prefer: -60, ...weights };
  const st = stats(sections);
  let s = st.days * w.day + st.gap_minutes * w.gap;
  for (const sec of sections) {
    for (const m of sec.meetings) {
      s += Math.max(0, 9 * 60 - m.start) * w.early;
      s += Math.max(0, m.end - 16 * 60) * w.late;
    }
    if (sec.instructor && c.prefer?.has(sec.instructor.toLowerCase())) s += w.prefer;
  }
  return { score: Math.round(s * 100) / 100, stats: st };
}

export function solve(sections, courses, c = {}, { limit = 20000, top = 10, weights = {} } = {}) {
  const byCourse = new Map();
  for (const s of sections) { if (!byCourse.has(s.course)) byCourse.set(s.course, []); byCourse.get(s.course).push(s); }
  let wanted = courses?.length ? courses.map((x) => x.trim().toUpperCase()) : [...byCourse.keys()].sort();
  wanted = [...new Set(wanted)];
  const missingData = wanted.filter((x) => !byCourse.has(x));
  if (missingData.length) throw new Error(`no sections for: ${missingData.join(', ')}`);

  const options = new Map();
  const excluded = {};
  for (const course of wanted) {
    const ok = [];
    for (const s of byCourse.get(course)) {
      const r = allowed(s, c);
      if (r) (excluded[course] ||= {})[s.section] = r; else ok.push(s);
    }
    options.set(course, ok);
  }
  const empty = wanted.filter((k) => !options.get(k).length);
  if (empty.length) return { timetables: [], explored: 0, truncated: false, excluded, missing: empty, total: 0 };

  // stable sort keeps the same order as Python's sorted()
  const order = [...wanted].sort((a, b) => options.get(a).length - options.get(b).length);
  const found = [];
  const chosen = [];
  const load = new Map(DAYS.map((d) => [d, []]));
  let explored = 0;
  let truncated = false;

  const place = (i) => {
    if (i === order.length) {
      if ([...load.values()].every((ms) => !ms.length || dayOk(ms, c))) {
        const r = score(chosen, c, weights);
        found.push({ sections: [...chosen], ...r });
        if (found.length >= limit) { truncated = true; return false; }
      }
      return true;
    }
    for (const sec of options.get(order[i])) {
      explored++;
      if (sec.meetings.some((m) => load.get(m.day).some((o) => overlaps(m, o)))) continue;
      for (const m of sec.meetings) load.get(m.day).push(m);
      let keep = true;
      if (c.maxPerDay == null || sec.meetings.every((m) => load.get(m.day).length <= c.maxPerDay)) {
        chosen.push(sec);
        keep = place(i + 1);
        chosen.pop();
      }
      for (const m of sec.meetings) { const arr = load.get(m.day); arr.splice(arr.indexOf(m), 1); }
      if (!keep) return false;
    }
    return true;
  };
  place(0);

  const tie = (t) => t.sections.map(sectionKey).sort().join(',');
  found.sort((a, b) => a.score - b.score || (tie(a) < tie(b) ? -1 : tie(a) > tie(b) ? 1 : 0));
  return { timetables: top ? found.slice(0, top) : found, explored, truncated, excluded, missing: [], total: found.length };
}

export function toICS(t, startDate, weeks = 16, tz = 'Asia/Karachi') {
  const pad = (n) => String(n).padStart(2, '0');
  const esc = (s) => String(s).replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,').replace(/\n/g, '\\n');
  const byday = { Mon: 'MO', Tue: 'TU', Wed: 'WE', Thu: 'TH', Fri: 'FR', Sat: 'SA', Sun: 'SU' };
  const now = new Date();
  const stamp = `${now.getUTCFullYear()}${pad(now.getUTCMonth() + 1)}${pad(now.getUTCDate())}T${pad(now.getUTCHours())}${pad(now.getUTCMinutes())}${pad(now.getUTCSeconds())}Z`;
  const lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//timetable-solver//EN', 'CALSCALE:GREGORIAN', `X-WR-TIMEZONE:${tz}`];
  if (tz === 'Asia/Karachi') lines.push('BEGIN:VTIMEZONE', 'TZID:Asia/Karachi', 'BEGIN:STANDARD', 'DTSTART:19700101T000000', 'TZOFFSETFROM:+0500', 'TZOFFSETTO:+0500', 'TZNAME:PKT', 'END:STANDARD', 'END:VTIMEZONE');
  const [y, mo, d] = startDate.split('-').map(Number);
  const base = new Date(Date.UTC(y, mo - 1, d));
  const baseIdx = (base.getUTCDay() + 6) % 7; // Monday = 0
  let i = 0;
  for (const s of t.sections) {
    for (const m of s.meetings) {
      const day = new Date(base);
      day.setUTCDate(base.getUTCDate() + ((DAYS.indexOf(m.day) - baseIdx + 7) % 7));
      const ymd = `${day.getUTCFullYear()}${pad(day.getUTCMonth() + 1)}${pad(day.getUTCDate())}`;
      const hm = (x) => `${pad(Math.floor(x / 60))}${pad(x % 60)}00`;
      lines.push('BEGIN:VEVENT', `UID:${s.course}-${s.section}-${m.day}-${m.start}-${i++}@timetable-solver`, `DTSTAMP:${stamp}`,
        `DTSTART;TZID=${tz}:${ymd}T${hm(m.start)}`, `DTEND;TZID=${tz}:${ymd}T${hm(m.end)}`,
        `RRULE:FREQ=WEEKLY;COUNT=${weeks};BYDAY=${byday[m.day]}`,
        `SUMMARY:${esc(`${s.course} ${s.title}`.trim() + (m.kind ? ` (${m.kind})` : ''))}`,
        `DESCRIPTION:${esc(`Section ${s.section}` + (s.instructor ? `, ${s.instructor}` : ''))}`);
      if (m.room) lines.push(`LOCATION:${esc(m.room)}`);
      lines.push('END:VEVENT');
    }
  }
  lines.push('END:VCALENDAR');
  return lines.join('\r\n') + '\r\n';
}
