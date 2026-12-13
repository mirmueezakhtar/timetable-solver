import { DAYS, parseCSV, loadSections, parseTime, fmtTime, solve, toICS, sectionKey } from './solver.js';

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const COLORS = ['#dbeafe', '#dcfce7', '#fef3c7', '#fce7f3', '#e0e7ff', '#ccfbf1', '#fee2e2', '#ede9fe', '#ffedd5', '#e2e8f0'];
let sections = [];
let last = null;

function save() { try { localStorage.setItem('tts:csv', $('#csv').value); } catch { /* ignore */ } }

function parse() {
  const msg = $('#parse-msg');
  try {
    sections = loadSections(parseCSV($('#csv').value));
    const courses = [...new Set(sections.map((s) => s.course))].sort();
    msg.textContent = `${sections.length} sections, ${courses.length} courses`;
    msg.className = 'msg ok';
    const checked = new Set([...document.querySelectorAll('#courses input:checked')].map((i) => i.value));
    const keepOld = checked.size > 0;
    $('#courses').innerHTML = courses.map((c) => {
      const s = sections.find((x) => x.course === c);
      const n = sections.filter((x) => x.course === c).length;
      const on = !keepOld || checked.has(c) ? ' checked' : '';
      return `<label><input type="checkbox" value="${esc(c)}"${on}> <b>${esc(c)}</b> ${esc(s.title)} <small>${n} section${n > 1 ? 's' : ''}</small></label>`;
    }).join('');
  } catch (e) {
    sections = [];
    $('#courses').innerHTML = '';
    msg.textContent = e.message;
    msg.className = 'msg err';
  }
}

function grid(t) {
  const days = DAYS.filter((d) => t.sections.some((s) => s.meetings.some((m) => m.day === d)));
  const first = Math.floor(t.stats.earliest / 60) * 60;
  const last = Math.ceil(t.stats.latest / 60) * 60;
  const px = 0.9;
  const colors = {};
  [...t.sections].sort((a, b) => a.course.localeCompare(b.course)).forEach((s, i) => { colors[s.course] = COLORS[i % COLORS.length]; });
  let html = `<div class="week" style="--days:${days.length};--h:${(last - first) * px}px"><div></div>${days.map((d) => `<div class="dh">${d}</div>`).join('')}<div class="hours">`;
  for (let h = first; h <= last; h += 60) html += `<span style="top:${(h - first) * px}px">${fmtTime(h)}</span>`;
  html += '</div>';
  for (const d of days) {
    html += '<div class="col">';
    for (const s of t.sections) for (const m of s.meetings) {
      if (m.day !== d) continue;
      html += `<div class="ev" style="top:${(m.start - first) * px}px;height:${(m.end - m.start) * px - 2}px;background:${colors[s.course]}"><b>${esc(s.course)} (${esc(s.section)})</b>${fmtTime(m.start)}-${fmtTime(m.end)}${m.room ? ' · ' + esc(m.room) : ''}<br>${esc(s.instructor)}</div>`;
    }
    html += '</div>';
  }
  return html + '</div>';
}

function describe(st) {
  const gap = st.gap_minutes ? `${Math.floor(st.gap_minutes / 60)}h ${String(st.gap_minutes % 60).padStart(2, '0')}m of free periods` : 'no free periods between classes';
  return `${st.days} days on campus, ${gap}, ${fmtTime(st.earliest)} to ${fmtTime(st.latest)}`;
}

function run() {
  const out = $('#results');
  if (!sections.length) { out.innerHTML = '<p class="msg err">Add some sections first.</p>'; return; }
  const courses = [...document.querySelectorAll('#courses input:checked')].map((i) => i.value);
  if (!courses.length) { out.innerHTML = '<p class="msg err">Pick at least one course.</p>'; return; }
  const num = (id) => ($(id).value === '' ? null : Number($(id).value));
  const c = {
    earliest: $('#earliest').value ? parseTime($('#earliest').value) : null,
    latest: $('#latest').value ? parseTime($('#latest').value) : null,
    freeDays: new Set([...document.querySelectorAll('#freedays input:checked')].map((i) => i.value)),
    maxGap: num('#maxgap'),
    maxPerDay: num('#maxday'),
  };
  const t0 = performance.now();
  const r = solve(sections, courses, c, { top: 5 });
  const ms = Math.round(performance.now() - t0);
  last = r;
  if (!r.timetables.length) {
    const why = r.missing.length
      ? r.missing.map((k) => `<li><b>${esc(k)}</b>: every section is ruled out (${Object.entries(r.excluded[k] || {}).map(([s, w]) => `${esc(s)} ${esc(w)}`).join('; ')})</li>`).join('')
      : '<li>Every course has usable sections, but they always clash or break your gap or per-day limit.</li>';
    out.innerHTML = `<section class="card"><h2>No timetable fits</h2><ul>${why}</ul><p>Try fewer days off, a wider time window or a longer free period.</p></section>`;
    return;
  }
  const monday = (() => { const d = new Date(); d.setDate(d.getDate() + ((8 - d.getDay()) % 7 || 7)); return d.toISOString().slice(0, 10); })();
  out.innerHTML = `<p class="summary no-print">${r.total}${r.truncated ? '+' : ''} clash-free timetables found in ${ms} ms. Showing the best ${r.timetables.length}.
    <label>Semester starts <input type="date" id="start" value="${monday}"></label> <button type="button" class="ghost" onclick="window.print()">Print</button></p>`
    + r.timetables.map((t, i) => `<section class="card tt"><div class="tt-head"><h2>#${i + 1}</h2><span>${esc(describe(t.stats))}</span>
      <button type="button" class="ghost ics no-print" data-i="${i}">Add to calendar (.ics)</button></div>
      <p class="keys">${t.sections.map(sectionKey).sort().map(esc).join(' · ')}</p>${grid(t)}</section>`).join('');
}

$('#results').addEventListener('click', (e) => {
  const b = e.target.closest('.ics');
  if (!b || !last) return;
  const t = last.timetables[Number(b.dataset.i)];
  const blob = new Blob([toICS(t, $('#start').value || new Date().toISOString().slice(0, 10))], { type: 'text/calendar' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `timetable-${Number(b.dataset.i) + 1}.ics`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
});

$('#freedays').innerHTML = DAYS.map((d) => `<label><input type="checkbox" value="${d}"> ${d}</label>`).join('');
$('#csv').addEventListener('input', () => { save(); parse(); });
$('#load-sample').addEventListener('click', async () => { $('#csv').value = await (await fetch('sample.csv')).text(); $('#courses').innerHTML = ''; save(); parse(); });
$('#file').addEventListener('change', async (e) => { const f = e.target.files[0]; if (f) { $('#csv').value = await f.text(); $('#courses').innerHTML = ''; save(); parse(); } });
$('#solve').addEventListener('click', run);

try { const saved = localStorage.getItem('tts:csv'); if (saved) { $('#csv').value = saved; parse(); } } catch { /* ignore */ }
