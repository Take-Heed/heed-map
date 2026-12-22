/* Line Map page logic. build_map.py inlines this into map_template.html.
   DATA holds a station catalogue and compact trains; everything shown is counted here
   for the selected time range, so filtering by time recomputes the whole page. */
(() => {
const NS = 'http://www.w3.org/2000/svg';
const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
const LANE_ORDER = ['web', 'look', 'change', 'run', 'ship', 'agents'];
const ROUTE_ORDER = ['look', 'web', 'agents', 'change', 'run', 'ship'];
const LANE_C = { look: 'var(--l-look)', change: 'var(--l-change)', run: 'var(--l-run)', ship: 'var(--l-ship)', web: 'var(--l-web)', agents: 'var(--l-agents)', terminal: 'var(--fg)' };
const SOLID = new Set(['change', 'run', 'ship']);
const CODE = [null, 'errors', 'denied', 'blocked', 'unchecked', 'pending', 'unclear'];
const STATUS_KEYS = ['ok', 'error', 'denied', 'blocked', 'unchecked', 'pending', 'unclear'];
const STATUS_NAME = { error: 'Error', denied: 'Turned down', blocked: 'Blocked', unchecked: 'Unchecked', grace: 'Grace period', matched: 'Policy matched', approved: 'Approved', pending: 'Pending approval',
  unclear: 'Unknown decision', unknown: 'High risk · policy unknown', unmatched: 'High risk · no policy match', shadow: 'Shadow only' };
const COST = {reported: 'Reported cost', mixed: 'Reported + estimated cost', estimate: 'Est. cost'}[DATA.costKind];
// Theme: follows the system, or the reader's choice (same key as takeheed.ai).
(() => { const saved = localStorage.getItem('heed-theme'); if (saved) document.documentElement.dataset.theme = saved;
  document.getElementById('theme').addEventListener('click', () => {
    const dark = (document.documentElement.dataset.theme || (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark')) === 'dark';
    document.documentElement.dataset.theme = dark ? 'light' : 'dark'; localStorage.setItem('heed-theme', document.documentElement.dataset.theme); });
})();
const MAXPER = 8; // named stations per line; the rest fold into one "+N more" stop
const CAT = DATA.stations, ALL = DATA.trains;
const FAMS = DATA.families.map((f, i) => ({ ...f, c: f.name === 'Other work' ? 'var(--f5)' : `var(--f${i})` }));
const famC = Object.fromEntries(FAMS.map((f) => [f.id, f]));
const SUB = CAT.findIndex((c) => c.id === 'start-a-sub-agent');
const allStops = (t) => t.branches.length ? [...t.stops, ...t.branches.flatMap((b) => b.stops)] : t.stops;
for (const t of ALL) {
  const s = allStops(t);
  t.n = s.length; t.errors = s.filter((x) => x[1] === 1).length; t.soft = s.filter((x) => x[1] > 1 || x[3]).length;
}
const trainById = Object.fromEntries(ALL.map((t) => [t.id, t]));
const fmt = (n) => n.toLocaleString('en-US');
const esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
const money = (x) => x == null ? 'n/a' : x === 0 ? '$0.00' : x < 0.01 ? '<$0.01' : x < 100 ? '$' + x.toFixed(2) : '$' + Math.round(x).toLocaleString('en-US');
const dShort = (t) => new Date(t).toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
const svg = document.getElementById('map');
const el = (tag, a = {}, p) => { const n = document.createElementNS(NS, tag); for (const k in a) n.setAttribute(k, a[k]); if (p) p.appendChild(n); return n; };
const ui = { view: 'over', sel: null, focusLane: null, famFilter: null, sort: 'new', train: null };
let A = null, st = {};

/* ---------- counting for a time range ---------- */
function aggregate(lo, hi) {
  const T = ALL.filter((t) => t.t >= lo && t.t < hi);
  const S = CAT.map((c, i) => ({ id: c.id, label: c.label, lane: c.lane, i, calls: 0, errors: 0, pending: 0, unclear: 0, denied: 0, blocked: 0, unchecked: 0, risky: 0, priced: 0, cost: 0, pos: 0, visits: 0 }));
  for (const t of T) for (const seq of [t.stops, ...t.branches.map((b) => b.stops)]) {
    const n = seq.length;
    seq.forEach(([i, code, c, r], k) => { const s = S[i]; s.calls++; if (c != null) s.priced++; s.pos += k / Math.max(1, n - 1); s.cost += c; s.risky += r; if (code) s[CODE[code]]++; });
  }
  const flags = (s) => s.errors + s.pending + s.unclear + s.denied + s.blocked + s.unchecked + s.risky;
  const weight = (s) => s.calls + 40 * flags(s);
  const inRange = (x) => x.t >= lo && x.t < hi;
  const map = new Array(CAT.length), stations = [];
  for (const lane of LANE_ORDER) {
    const row = S.filter((s) => s.lane === lane && s.calls).sort((a, b) => weight(b) - weight(a));
    const keep = row.length > MAXPER + 1 ? row.slice(0, MAXPER) : row, rest = row.slice(keep.length);
    for (const s of keep) { map[s.i] = s.id; s.samples = CAT[s.i].samples.filter(inRange); s.examples = CAT[s.i].examples; stations.push(s); }
    if (rest.length) {
      const m = { id: 'more-' + lane, label: `+${rest.length} more`, lane, members: rest, calls: 0, errors: 0, pending: 0, unclear: 0, denied: 0, blocked: 0, unchecked: 0, risky: 0, priced: 0, cost: 0, pos: 0, samples: [], examples: [] };
      for (const s of rest) {
        map[s.i] = m.id;
        for (const k of ['calls', 'errors', 'pending', 'unclear', 'denied', 'blocked', 'unchecked', 'risky', 'priced', 'cost', 'pos']) m[k] += s[k];
        m.samples.push(...CAT[s.i].samples.filter(inRange));
      }
      stations.push(m);
    }
  }
  for (const s of stations) { s.avgPos = s.pos / Math.max(1, s.calls); s.flags = flags(s); s.soft = s.flags - s.errors; s.visits = 0; }
  stations.sort((a, b) => weight(b) - weight(a)).forEach((s, i) => { s.rank = i; });
  const byId = Object.fromEntries(stations.map((s) => [s.id, s]));
  const subId = SUB >= 0 ? map[SUB] : null;
  const edges = new Map(), add = (a, b) => { if (a && b && a !== b) { const k = a + '>' + b; edges.set(k, (edges.get(k) || 0) + 1); } };
  let reply = 0;
  for (const t of T) {
    const seq = ['prompt', ...t.stops.map((x) => map[x[0]]), 'reply'];
    for (let k = 1; k < seq.length; k++) add(seq[k - 1], seq[k]);
    for (const b of t.branches) { const bs = [subId, ...b.stops.map((x) => map[x[0]])]; for (let k = 1; k < bs.length; k++) add(bs[k - 1], bs[k]); }
    new Set(allStops(t).map((x) => map[x[0]])).forEach((id) => { byId[id].visits++; });
    reply += t.reply || 0;
  }
  const edgeList = [...edges].map(([k, n]) => { const [a, b] = k.split('>'); return { a, b, n }; }).sort((x, y) => y.n - x.n);
  byId.prompt = { id: 'prompt', label: 'Start', lane: 'terminal', calls: T.length, avgPos: 0, rank: -1 };
  byId.reply = { id: 'reply', label: 'Finish', lane: 'terminal', calls: T.length, avgPos: 1, rank: -1, priced: T.filter(t => t.cost != null).length, cost: reply };
  const allS = [...stations, byId.prompt, byId.reply];
  const total = stations.reduce((n, s) => n + s.calls, 0) || 1;
  const areas = [];
  for (const lane of ROUTE_ORDER) {
    const ls = stations.filter((s) => s.lane === lane);
    if (!ls.length) continue;
    const sum = (k) => ls.reduce((n, s) => n + s[k], 0);
    areas.push({ id: lane, name: DATA.lanes[lane], calls: sum('calls'), share: Math.round(100 * sum('calls') / total), errors: sum('errors'),
      blocked: sum('blocked') + sum('denied') + sum('pending') + sum('unclear'), unchecked: sum('unchecked'), risky: sum('risky'), priced: sum('priced'), cost: sum('cost'),
      top: [...ls].sort((a, b) => b.calls - a.calls).slice(0, 5).map((s) => s.id), stations: ls.reduce((n, s) => n + (s.members ? s.members.length : 1), 0) });
  }
  const families = [];
  for (const f of FAMS) {
    const ft = T.filter((t) => t.family === f.id);
    if (!ft.length) continue;
    const share = {}, sc = {};
    for (const t of ft) {
      new Set(allStops(t).map((x) => CAT[x[0]].lane)).forEach((l) => { share[l] = (share[l] || 0) + 1; });
      for (const x of allStops(t)) sc[map[x[0]]] = (sc[map[x[0]]] || 0) + 1;
    }
    let route = ROUTE_ORDER.filter((l) => (share[l] || 0) / ft.length >= 0.4);
    if (!route.length) route = [Object.entries(share).sort((a, b) => b[1] - a[1])[0][0]];
    const costed = ft.filter((t) => t.cost != null), csum = costed.reduce((n, t) => n + t.cost, 0);
    families.push({ ...f, route, trains: ft.length, share: Math.round(100 * ft.length / T.length), avgStops: Math.round(ft.reduce((n, t) => n + t.n, 0) / ft.length),
      cost: costed.length ? csum : null, priced: costed.length, avgCost: costed.length ? csum / costed.length : null,
      errors: ft.reduce((n, t) => n + t.errors, 0), soft: ft.reduce((n, t) => n + t.soft, 0),
      topStations: Object.entries(sc).sort((a, b) => b[1] - a[1]).slice(0, 5),
      samples: [...ft].sort((a, b) => (b.cost ?? 0) - (a.cost ?? 0) || b.n - a.n).slice(0, 3).map((t) => t.prompt.slice(0, 90)) });
  }
  const sum = (k) => stations.reduce((n, s) => n + s[k], 0);
  const costed = T.filter((t) => t.cost != null);
  return { T, lo, hi, map, raw: S.filter((s) => s.calls), stations: allS, st: byId, edges: edgeList, areas, area: Object.fromEntries(areas.map((a) => [a.id, a])),
    families, fam: Object.fromEntries(families.map((f) => [f.id, f])),
    totals: { priced: costed.length, trains: T.length, calls: sum('calls'), cost: costed.length ? costed.reduce((n, t) => n + t.cost, 0) : null,
      errors: sum('errors'), blocked: sum('blocked') + sum('denied') + sum('pending') + sum('unclear'), unchecked: sum('unchecked'), risky: sum('risky'),
      subs: T.reduce((n, t) => n + t.branches.length, 0) } };
}

/* ---------- header and the written summary ---------- */
function plural(n, one, many = one + 's') { return `${fmt(n)} ${n === 1 ? one : many}`; }
const advice = {
  unchecked: 'Check plugin availability and the audit reason. Retest the failing check before relying on enforcement.',
  pending: 'Find the final decision in Heed before retrying this request.',
  unclear: 'Verify the decision in the original audit record and check the plugin version.',
  blocked: 'Check whether the block was expected. Investigate repeated retries before changing the rule.',
  denied: 'Check who declined the request and review the requested scope before retrying.',
  shadow: 'Compare the simulated decision with the intended outcome before enabling enforcement.',
  unmatched: 'Test a narrowly scoped approval rule in shadow mode.',
  unknown: 'Check the corresponding audit record for a policy decision before adding a rule.'
};
function reviewGroups(trains) {
  const groups = new Map();
  for (const t of trains) for (const [i, code, , risk, policy] of allStops(t)) {
    const kind = code > 1 ? STATUS_KEYS[code] : risk ? policy : null;
    if (!kind) continue;
    const key = JSON.stringify([i, kind, t.source]);
    if (!groups.has(key)) groups.set(key, {station: CAT[i], kind, source: t.source, runs: new Set(), count: 0});
    const g = groups.get(key);
    g.count++;
    g.runs.add(t);
  }
  const priority = ['unchecked', 'unmatched', 'pending', 'unclear', 'shadow', 'blocked', 'denied', 'unknown'];
  return [...groups.values()].sort((a,b) => priority.indexOf(a.kind) - priority.indexOf(b.kind) || b.count - a.count);
}
function renderReview() {
  const panel = document.getElementById('review');
  const groups = reviewGroups(A.T);
  panel.hidden = !groups.length;
  panel.replaceChildren();
  if (!groups.length) return;
  const heading = document.createElement('summary');
  heading.textContent = 'Recommended reviews · ' + plural(groups.length, 'group');
  panel.append(heading);
  for (const {station, kind, source, count, runs} of groups) {
    const row = document.createElement('div');
    let tip = advice[kind];
    if (kind === 'unknown' || kind === 'unmatched' || kind === 'shadow') {
      if (station.id === 'git-push' && kind === 'unmatched') tip = 'Check the remote and protected branch scope first. Then test a narrowly scoped rule in shadow mode.';
      else if (station.id === 'git-push') tip += ' Check the remote and branch. Consider requiring approval for protected branches.';
      else if (station.label.includes('drush')) tip += ' Separate read-only Drupal checks from production changes.';
      else if (station.lane === 'look') tip += ' Verify whether the read exposed sensitive data.';
      else if (station.lane === 'run') tip += ' Check the full command for writes or external calls.';
      else tip += ' Verify the target environment and scope of the change.';
    }
    row.innerHTML = `<b>${esc(station.label)} · ${plural(count, 'record')}</b>
      <p class="note">${STATUS_NAME[kind]} · ${esc(source)}</p><p>${esc(tip)}</p>`;
    const select = document.createElement('select');
    select.setAttribute('aria-label', 'Run for ' + station.label);
    const list = [...runs].reverse();
    for (const t of list) select.add(new Option(new Date(t.t).toLocaleString() + ' · ' + t.project));
    const btn = document.createElement('button');
    btn.className = 'btn';
    btn.textContent = 'Inspect run';
    btn.onclick = () => { traceTrain(list[select.selectedIndex]); insp.scrollIntoView({block:'center'}); };
    row.append(select, btn);
    panel.append(row);
  }
}

function coveredCost(s) {
  return DATA.hasCost && s.priced ? money(s.cost) + ' (' + fmt(s.priced) + '/' + fmt(s.calls) + ' calls)' : 'n/a';
}
function writeStory() {
  const T = A.totals, S = A.raw, story = []; // real stations, not folded "+N more" stops
  if (!T.trains) return { head: 'Nothing ran in this range.', story };
  const d0 = dShort(A.T[0].t), d1 = dShort(A.T.at(-1).t);
  let head = `${plural(T.trains, 'run')} made ${plural(T.calls, 'tool call')} ${d0 === d1 ? 'on ' + d0 : `between ${d0} and ${d1}`}`;
  head += '.';
  if (DATA.hasCost) head += T.priced
    ? ` ${COST} ${money(T.cost)} across ${fmt(T.priced)} of ${plural(T.trains, 'run')}.`
    : ' Cost unavailable for this range.';
  const f0 = [...A.families].sort((a, b) => b.trains - a.trains)[0];
  story.push({ text: `Most of it was ${f0.name.toLowerCase()} work: ${plural(f0.trains, 'run')} (${f0.share}%), averaging ${f0.avgStops} stops` + (f0.avgCost != null ? ` and ${money(f0.avgCost)} per priced run (${f0.priced}/${f0.trains}).` : '.'), ref: ['family', f0.id] });
  const proj = {};
  for (const t of A.T) proj[t.project] = (proj[t.project] || 0) + t.n;
  const pj = Object.entries(proj).sort((a, b) => b[1] - a[1]);
  if (pj.length > 1) story.push({ text: `${Math.round(100 * pj[0][1] / T.calls)}% of calls were in ${pj[0][0]}${pj[1] ? `, then ${pj[1][0]} (${Math.round(100 * pj[1][1] / T.calls)}%)` : ''}.`, ref: ['project', pj[0][0]] });
  const a0 = [...A.areas].sort((a, b) => b.calls - a.calls)[0];
  const VERB = { look: 'looking things up', web: 'on the web', agents: 'on agents and tools', change: 'changing things', run: 'running and testing', ship: 'sending and shipping' };
  story.push({ text: `${a0.share}% of all moves were spent ${VERB[a0.id]}, mostly “${[...S].filter((s) => s.lane === a0.id).sort((a, b) => b.calls - a.calls)[0].label}”.`, ref: ['area', a0.id] });
  const trouble = [...S].sort((a, b) => b.errors - a.errors)[0];
  if (trouble && trouble.errors >= 2) story.push({ text: `Trouble spot: “${trouble.label}” failed ${trouble.errors} times, ${(100 * trouble.errors / trouble.calls).toFixed(0)}% of its calls.`, ref: ['station', trouble.id], tone: 'err' });
  if (T.risky) {
    const r = S.filter((s) => s.risky).sort((a, b) => b.risky - a.risky);
    story.push({ text: `${plural(T.risky, 'high-risk call')} flagged for review, mostly at “${r[0].label}”${r[1] ? ` and “${r[1].label}”` : ''}.`, ref: ['station', r[0].id], tone: 'bad' });
  }
  if (T.unchecked) {
    const u = S.filter((s) => s.unchecked).sort((a, b) => b.unchecked - a.unchecked)[0];
    story.push({ text: `${plural(T.unchecked, 'call')} recorded a fail-open event.`, ref: ['station', u.id], tone: 'bad' });
  }
  if (DATA.hasCost && A.T.some((t) => t.cost != null)) {
    const dear = A.T.filter((t) => t.cost != null).sort((a, b) => b.cost - a.cost)[0];
    story.push({ text: `The highest recorded run cost was ${money(dear.cost)} over ${dear.n} stops: “${dear.prompt.slice(0, 70)}”.`, ref: ['train', dear.id] });
  } else {
    const big = [...A.T].sort((a, b) => b.n - a.n)[0];
    story.push({ text: `The longest run made ${fmt(big.n)} calls in ${big.project}: “${big.prompt.slice(0, 70)}”.`, ref: ['train', big.id] });
  }
  if (T.subs && A.st['start-a-sub-agent']) story.push({ text: `Sub-agents ran ${plural(T.subs, 'time')}, as branch trains off “Start a sub-agent”.`, ref: ['station', 'start-a-sub-agent'] });
  return { head, story };
}
function renderHeader() {
  const T = A.totals;
  document.getElementById('src').textContent = DATA.sources.join(' + ');
  const needs = T.risky + T.unchecked + T.blocked;
  document.getElementById('stats').innerHTML = [
    ['Runs', fmt(T.trains)], ['Tool calls', fmt(T.calls)], ...(DATA.hasCost ? [[COST, money(T.cost)]] : []),
    ['Review flags', fmt(needs), needs ? 'bad' : ''], ['Errors', fmt(T.errors), T.errors ? 'warn' : ''],
  ].map(([k, v, c]) => `<div><dt>${k}</dt><dd class="${c || ''}">${v}</dd></div>`).join('')
    + `<p class="note">${needs ? [T.risky && `${plural(T.risky, 'high-risk flag')}`, T.blocked && `${plural(T.blocked, 'decision flag')}`, T.unchecked && `${fmt(T.unchecked)} unchecked`].filter(Boolean).join(' · ') + '.' : 'Nothing flagged in this range.'}${DATA.hasCost ? (DATA.costKind === 'reported' ? ' Cost as reported by the agent.' : ' ' + esc(DATA.costNote || 'Cost estimated at API list prices.')) : ''}</p>`;
  if (DATA.hasCost && T.trains) {
    const note = document.querySelector('#stats .note');
    const sources = [...new Set(A.T.map(t => t.source))];
    note.append(' Cost coverage by source (runs with data): ' + sources.map(source => {
      const runs = A.T.filter(t => t.source === source);
      return source + ' ' + runs.filter(t => t.cost != null).length + '/' + runs.length;
    }).join(', ') + '. Missing costs are excluded.');
  }
  renderReview();
  if (A.T.some(t => allStops(t).some(s => s[3] && s[4] === 'unknown'))) {
    document.querySelector('#stats .note').append(' Unknown coverage means the log cannot establish whether a policy applied.');
  }
  const { head, story } = writeStory();
  document.getElementById('headline').textContent = head;
  const storyEl = document.getElementById('story'); storyEl.innerHTML = '';
  for (const s of story) {
    const li = document.createElement('li'); if (s.tone) li.className = s.tone;
    const b = document.createElement('button'); b.type = 'button'; b.innerHTML = `<span>${esc(s.text)}</span>`;
    b.addEventListener('click', () => go(s.ref)); li.appendChild(b); storyEl.appendChild(li);
  }
}
function go([kind, id]) {
  if (kind === 'family') { setView('over'); selectFamily(id); }
  else if (kind === 'area') { setView('over'); selectArea(id); }
  else if (kind === 'station') { const s = st[id] || st[A.map[CAT.findIndex((c) => c.id === id)]]; if (!s) return; setView('stn', s.lane); selectStation(s.id); }
  else if (kind === 'train') { traceTrain(trainById[id]); }
  else if (kind === 'project') { ui.famFilter = null; ui.project = id; renderBoard(); document.querySelector('.board').scrollIntoView({ behavior: still ? 'auto' : 'smooth' }); }
}

/* ---------- time range ---------- */
const DAY = 864e5;
const sod = (t) => new Date(t).setHours(0, 0, 0, 0);
const days = [];
for (let d = new Date(sod(ALL[0].t)); d.getTime() <= sod(ALL.at(-1).t); d.setDate(d.getDate() + 1)) days.push(d.getTime());
const dayIdx = new Map(days.map((d, i) => [d, i]));
const bins = days.map(() => ({ calls: 0, runs: 0, flags: 0 }));
for (const t of ALL) { const b = bins[dayIdx.get(sod(t.t))]; b.calls += t.n; b.runs++; b.flags += t.soft; }
const endOf = (i) => { const d = new Date(days[i]); d.setDate(d.getDate() + 1); return d.getTime(); };
const range = { i0: 0, i1: days.length - 1, preset: 0 };
const tl = document.getElementById('tl');
const TW = 1400, TH = 84, PADX = 8, BASE = 60, bw = (TW - 2 * PADX) / days.length, maxBin = Math.max(...bins.map((b) => b.calls));
function drawTimeline(i0 = range.i0, i1 = range.i1) {
  tl.innerHTML = ''; tl.setAttribute('viewBox', `0 0 ${TW} ${TH}`); tl.setAttribute('preserveAspectRatio', 'none');
  el('rect', { class: 'tl-sel', x: PADX + i0 * bw, y: 2, width: (i1 - i0 + 1) * bw, height: BASE - 1, rx: 3 }, tl);
  bins.forEach((b, i) => {
    const out = i < i0 || i > i1, x = PADX + i * bw;
    if (b.calls) {
      const h = Math.max(2, Math.sqrt(b.calls / maxBin) * (BASE - 12));
      el('rect', { class: 'tl-bar' + (out ? ' out' : ''), x: x + bw * 0.12, y: BASE - h, width: Math.max(1, bw * 0.76), height: h, rx: Math.min(2, bw * 0.3) }, tl);
      if (b.flags) el('circle', { class: 'tl-flag' + (out ? ' out' : ''), cx: x + bw / 2, cy: BASE - h - 5, r: Math.min(3, Math.max(1.6, bw * 0.35)) }, tl);
    }
    const d = new Date(days[i]);
    if (d.getDate() === 1 || i === 0) {
      el('line', { class: 'tl-tick', x1: x, x2: x, y1: BASE, y2: BASE + 6 }, tl);
      const t = el('text', { class: 'tl-month', x: x + 3, y: TH - 6 }, tl); t.textContent = d.toLocaleDateString('en-US', { month: 'short' }) + (i === 0 && d.getDate() !== 1 ? ' ' + d.getDate() : '');
    }
  });
  el('line', { class: 'tl-base', x1: PADX, x2: TW - PADX, y1: BASE, y2: BASE }, tl);
  const lo = days[i0], hi = endOf(i1);
  const runs = bins.slice(i0, i1 + 1).reduce((n, b) => n + b.runs, 0), calls = bins.slice(i0, i1 + 1).reduce((n, b) => n + b.calls, 0);
  const sameYear = new Date(lo).getFullYear() === new Date(hi - 1).getFullYear();
  const f = (t, y) => new Date(t).toLocaleDateString('en-US', { month: 'short', day: 'numeric', ...(y ? { year: 'numeric' } : {}) });
  document.getElementById('rangeLabel').textContent = i0 === i1 ? f(lo, true) : `${f(lo, !sameYear)} – ${f(hi - 1, true)}`;
  document.getElementById('rangeSub').textContent = `${plural(runs, 'run')} · ${plural(calls, 'call')}` + (range.i0 === 0 && range.i1 === days.length - 1 ? ' · whole log' : '');
  tl.setAttribute('aria-valuetext', document.getElementById('rangeLabel').textContent);
  document.getElementById('prev').disabled = i0 === 0;
  document.getElementById('next').disabled = i1 === days.length - 1;
  document.querySelectorAll('#presets button').forEach((b) => b.setAttribute('aria-pressed', String(+b.dataset.days === range.preset)));
}
function setRange(i0, i1, preset = null) {
  range.i0 = Math.max(0, Math.min(i0, i1)); range.i1 = Math.min(days.length - 1, Math.max(i0, i1)); range.preset = preset;
  A = aggregate(days[range.i0], endOf(range.i1)); st = A.st;
  ui.famFilter = null; ui.project = null; ui.train = null;
  drawTimeline(); renderHeader();
  if (!A.T.length) { clearTrains(); svg.innerHTML = DEFS; insp.innerHTML = '<p class="empty">No runs in this range. Pick another range above.</p>'; renderBoard(); return; }
  setView(ui.view, ui.view === 'stn' && ui.focusLane && A.area[ui.focusLane] ? ui.focusLane : null); showDefault(); renderBoard();
}
const idxAt = (e) => { const r = tl.getBoundingClientRect(); const x = (e.clientX - r.left) / r.width * TW; return Math.max(0, Math.min(days.length - 1, Math.floor((x - PADX) / bw))); };
let brush = null;
tl.addEventListener('pointerdown', (e) => { brush = { a: idxAt(e) }; brush.b = brush.a; tl.setPointerCapture(e.pointerId); drawTimeline(brush.a, brush.a); });
tl.addEventListener('pointermove', (e) => { if (!brush) return; brush.b = idxAt(e); drawTimeline(Math.min(brush.a, brush.b), Math.max(brush.a, brush.b)); });
tl.addEventListener('pointerup', () => { if (!brush) return; const { a, b } = brush; brush = null; setRange(a, b); });
tl.addEventListener('keydown', (e) => { if (e.key === 'ArrowLeft') { e.preventDefault(); shift(-1); } if (e.key === 'ArrowRight') { e.preventDefault(); shift(1); } });
function shift(dir) {
  const w = range.i1 - range.i0 + 1;
  let i0 = range.i0 + dir * w; i0 = Math.max(0, Math.min(days.length - w, i0));
  if (i0 !== range.i0) setRange(i0, i0 + w - 1, range.preset);
}
document.getElementById('prev').addEventListener('click', () => shift(-1));
document.getElementById('next').addEventListener('click', () => shift(1));
document.querySelectorAll('#presets button').forEach((b) => b.addEventListener('click', () => {
  const n = +b.dataset.days, last = days.length - 1;
  if (!n) return setRange(0, last, 0);
  setRange(Math.max(0, last - n + 1), last, n);
}));

/* ---------- shared animation ---------- */
let playing = !still, live = [], gT, gFx, nextSpawn = 0, last = performance.now();
// The red signal lamp (HAL's eye): glow, bezel, lamp. Marks what was flagged.
function lamp(g, x, y, r) {
  el('circle', { class: 'lampglow', cx: x, cy: y, r: r * 2.8, fill: 'url(#lampglow)' }, g);
  el('circle', { class: 'bezel', cx: x, cy: y, r: r + 1.6 }, g);
  el('circle', { cx: x, cy: y, r, fill: 'url(#lamp)' }, g);
}
const pulse = (x, y, color) => { if (still || !gFx) return; const c = el('circle', { class: 'pulse', cx: x, cy: y, r: 9, stroke: color }, gFx); setTimeout(() => c.remove(), 950); };
function clearTrains() { live.forEach((t) => t.dot.remove()); live = []; }
function tick(now) {
  const dt = Math.min(64, now - last); last = now;
  if (playing && gT && A && A.T.length) { (ui.view === 'over' ? tickOver : tickStn)(now, dt); }
  requestAnimationFrame(tick);
}
requestAnimationFrame(tick);
const playBtn = document.getElementById('play');
const setPlay = (p) => { playing = p; playBtn.setAttribute('aria-pressed', String(p)); playBtn.textContent = p ? 'Pause trains' : 'Play trains'; };
setPlay(playing);
playBtn.addEventListener('click', () => setPlay(!playing));
const pick = () => A.T[Math.floor(Math.random() * A.T.length)];

/* ---------- overview: kinds of work through areas ---------- */
const OW = 1300, OH = 540;
const APOS = { look: [300, 290], web: [510, 120], agents: [510, 460], change: [720, 290], run: [930, 290], ship: [1110, 290] };
const PROMPT = [70, 290], REPLY = [1240, 290];
let famPaths = {};
const seg = (P, Q) => {
  const dx = Q[0] - P[0], dy = Q[1] - P[1], sx = Math.sign(dx) || 1, sy = Math.sign(dy) || 1;
  if (Math.abs(dx) >= Math.abs(dy)) return `L${Q[0] - sx * Math.abs(dy)} ${P[1]} L${Q[0]} ${Q[1]}`;
  return `L${P[0]} ${Q[1] - sy * Math.abs(dx)} L${Q[0]} ${Q[1]}`;
};
const DEFS = svg.querySelector('defs').outerHTML;
function drawOverview() {
  svg.innerHTML = DEFS; svg.setAttribute('viewBox', `0 0 ${OW} ${OH}`); svg.classList.remove('grab');
  const gL = el('g', {}, svg), gA = el('g', {}, svg); gT = el('g', {}, svg); gFx = el('g', {}, svg);
  const F = A.families.length, GAP = 12;
  famPaths = {};
  A.families.forEach((f, k) => {
    const off = (k - (F - 1) / 2) * GAP;
    const pts = [PROMPT, ...f.route.filter((l) => APOS[l] && A.area[l]).map((l) => APOS[l]), REPLY].map(([x, y]) => [x, y + off]);
    let d = `M${pts[0][0]} ${pts[0][1]}`;
    for (let i = 1; i < pts.length; i++) d += ' ' + seg(pts[i - 1], pts[i]);
    const p = el('path', { class: 'famline', d, stroke: f.c, 'data-fam': f.id }, gL);
    const hit = el('path', { class: 'famhit', d }, gL);
    hit.addEventListener('click', () => selectFamily(f.id));
    famPaths[f.id] = { p, len: p.getTotalLength() };
  });
  const capH = F * GAP + 22;
  const cap = (x, y, g) => el('rect', { class: 'cap', x: x - 17, y: y - capH / 2, width: 34, height: capH, rx: 17 }, g);
  for (const [, [x, y], label] of [['prompt', PROMPT, 'Start'], ['reply', REPLY, 'Finish']]) {
    const g = el('g', { class: 'area' }, gA); cap(x, y, g);
    const t = el('text', { class: 'aname', x, y: y - capH / 2 - 12, 'text-anchor': 'middle' }, g); t.textContent = label;
  }
  for (const a of A.areas) {
    const [x, y] = APOS[a.id];
    const g = el('g', { class: 'area' + (ui.sel === 'area:' + a.id ? ' sel' : ''), tabindex: 0, role: 'button', 'aria-label': `${a.name}, ${a.calls} calls`, 'data-area': a.id }, gA);
    cap(x, y, g);
    const t = el('text', { class: 'aname', x, y: y - capH / 2 - 12, 'text-anchor': 'middle' }, g); t.textContent = a.name;
    const s = el('text', { class: 'astat', x, y: y + capH / 2 + 20, 'text-anchor': 'middle' }, g);
    s.textContent = `${a.share}% of moves` + (DATA.hasCost && a.priced ? ` · ${coveredCost(a)}` : '');
    const needs = a.blocked + a.risky + a.unchecked;
    if (needs) { lamp(g, x + 26, y - capH / 2 + 4, 6); const c = el('text', { class: 'cnt sig', x: x + 37, y: y - capH / 2 + 8 }, g); c.textContent = fmt(needs); }
    if (a.errors) { const c = el('text', { class: 'cnt err', x: x + 22, y: y + capH / 2 - 2 }, g); c.textContent = `${fmt(a.errors)} err`; }
    g.addEventListener('click', () => selectArea(a.id));
    g.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); selectArea(a.id); } });
  }
  if (still) A.families.forEach((f) => { const P = famPaths[f.id]; const q = P.p.getPointAtLength(P.len * .45); el('circle', { class: 'train', cx: q.x, cy: q.y, r: 6, fill: 'var(--fg)' }, gT); });
}
function tickOver(now, dt) {
  if (now > nextSpawn && live.length < 7) {
    const t = pick(), P = famPaths[t.family];
    if (P) { const dot = el('circle', { class: 'train', r: 6, fill: t.soft ? 'var(--signal)' : t.errors ? 'var(--warn)' : 'var(--fg)' }, gT); live.push({ dot, P, pos: 0, speed: .16 + Math.random() * .08 }); }
    nextSpawn = now + 650 + Math.random() * 700;
  }
  for (let k = live.length - 1; k >= 0; k--) {
    const t = live[k]; t.pos += t.speed * dt;
    if (!t.P || t.pos >= t.P.len) { t.dot.remove(); live.splice(k, 1); continue; }
    const q = t.P.p.getPointAtLength(t.pos); t.dot.setAttribute('cx', q.x); t.dot.setAttribute('cy', q.y);
  }
}

/* ---------- stations: every station, with zoom ---------- */
const W = 1400, X0 = 230, X1 = 1250, LANE_Y0 = 90, LANE_DY = 105, H = LANE_Y0 + LANE_DY * (LANE_ORDER.length - 1) + 80;
const midY = LANE_Y0 + LANE_DY * 2.5;
function layoutStations() {
  const real = A.stations.filter((s) => s.lane !== 'terminal');
  const maxCalls = Math.max(1, ...real.map((s) => s.calls));
  for (const lane of LANE_ORDER) {
    const row = real.filter((s) => s.lane === lane).sort((a, b) => (a.members ? 2 : a.avgPos) - (b.members ? 2 : b.avgPos));
    const y = LANE_Y0 + LANE_DY * LANE_ORDER.indexOf(lane), GAP = 124;
    let xs = row.map((s) => X0 + 40 + Math.min(1, s.avgPos) * (X1 - X0 - 80));
    for (let i = 1; i < xs.length; i++) xs[i] = Math.max(xs[i], xs[i - 1] + GAP);
    const over = xs.length ? xs[xs.length - 1] - (X1 - 20) : 0;
    if (over > 0) xs = xs.map((x) => x - over);
    for (let i = xs.length - 2; i >= 0; i--) xs[i] = Math.min(xs[i], xs[i + 1] - GAP);
    row.forEach((s, i) => { s.x = Math.max(X0 - 10, xs[i]); s.y = y; s.above = i % 2 === 0; });
  }
  Object.assign(st.prompt, { x: 90, y: midY }); Object.assign(st.reply, { x: W - 70, y: midY });
  for (const s of A.stations) s.r = s.lane === 'terminal' ? 11 : 5 + 8 * Math.sqrt(s.calls / maxCalls);
}
const edgePath = (P, Q) => `M${P.x} ${P.y} ` + seg([P.x, P.y], [Q.x, Q.y]);
let xfers = [], vb = { x: 0, y: 0, w: W, h: H };
const zoomLevel = () => W / vb.w;
function labelBudget() { const z = zoomLevel(); return z < 1.3 ? 10 : z < 1.8 ? 20 : 999; }
function applyLabels() {
  const budget = labelBudget();
  for (const s of A.stations) {
    if (!s.lbl) continue;
    const show = s.lane === 'terminal' || s.rank < budget || s.members || s.lane === ui.focusLane || ui.sel === 'stn:' + s.id;
    s.lbl.classList.toggle('hide', !show);
    s.g.classList.toggle('dimlane', !!ui.focusLane && s.lane !== ui.focusLane && s.lane !== 'terminal');
  }
  document.getElementById('mapfoot').textContent = ui.view === 'stn'
    ? `Zoom ${zoomLevel().toFixed(1)}×. Each line shows its ${MAXPER} busiest stations; quieter ones fold into a “+N more” stop. Smaller stations name themselves as you zoom in or hover. Scroll to zoom, drag to move.`
    : '';
}
function setVB() { svg.setAttribute('viewBox', `${vb.x} ${vb.y} ${vb.w} ${vb.h}`); applyLabels(); }
function drawStations() {
  layoutStations();
  svg.innerHTML = DEFS; svg.classList.add('grab');
  vb = { x: 0, y: 0, w: W, h: H };
  const gLanes = el('g', {}, svg), gX = el('g', {}, svg), gS = el('g', {}, svg); gT = el('g', {}, svg); gFx = el('g', {}, svg);
  for (const lane of LANE_ORDER) {
    const row = A.stations.filter((s) => s.lane === lane);
    if (!row.length) continue;
    const y = row[0].y, xa = Math.min(...row.map((s) => s.x)) - 28, xb = Math.max(...row.map((s) => s.x)) + 28;
    const gl = el('g', { class: ui.focusLane && ui.focusLane !== lane ? 'dimlane' : '' }, gLanes);
    el('line', { class: 'laneline', x1: xa, y1: y, x2: xb, y2: y, stroke: LANE_C[lane] }, gl);
    const t = el('text', { class: 'lanelbl', x: 150, y: y + 4, 'text-anchor': 'end' }, gl); t.textContent = DATA.lanes[lane];
  }
  const maxN = Math.max(1, ...A.edges.map((e) => e.n));
  const cross = A.edges.filter((e) => st[e.a] && st[e.b] && st[e.a].lane !== st[e.b].lane);
  const major = new Set([...cross.filter((e) => e.a !== 'prompt' && e.b !== 'reply' && e.n >= 3).slice(0, 22), ...cross.filter((e) => e.a === 'prompt').slice(0, 3), ...cross.filter((e) => e.b === 'reply').slice(0, 3)]);
  xfers = cross.map((e) => { const p = el('path', { class: 'xfer' + (major.has(e) ? '' : ' minor'), d: edgePath(st[e.a], st[e.b]), 'stroke-width': (1.2 + 4.5 * Math.log(1 + e.n) / Math.log(1 + maxN)).toFixed(2) }, gX); p.dataset.a = e.a; p.dataset.b = e.b; return p; });
  for (const s of A.stations) {
    const g = el('g', { class: 'stn', tabindex: 0, role: 'button', 'aria-label': `${s.label}, ${fmt(s.calls)} calls` }, gS);
    el('circle', { class: 'hit', cx: s.x, cy: s.y, r: Math.max(16, s.r + 6) }, g);
    el('circle', { class: 'ring', cx: s.x, cy: s.y, r: s.r + 6 }, g);
    el('circle', { class: 'mark', cx: s.x, cy: s.y, r: s.r, fill: SOLID.has(s.lane) || s.lane === 'terminal' ? 'var(--fg)' : 'var(--panel)', ...(s.members ? { 'stroke-dasharray': '3 2.5' } : {}) }, g);
    const ly = s.lane === 'terminal' ? s.y - s.r - 12 : s.above ? s.y - s.r - 9 : s.y + s.r + 18;
    s.lbl = el('text', { class: 'lbl' + (s.lane === 'terminal' ? ' term' : ''), x: s.x, y: ly, 'text-anchor': 'middle' }, g); s.lbl.textContent = s.label;
    const needs = (s.pending || 0) + (s.unclear || 0) + (s.denied || 0) + (s.blocked || 0) + (s.risky || 0) + (s.unchecked || 0);
    const by = s.above ? s.y + s.r + 9 : s.y - s.r - 9; // opposite side to the label
    if (needs) { lamp(g, s.x + s.r + 8, by, 5); const c = el('text', { class: 'cnt sig', x: s.x + s.r + 17, y: by + 4 }, g); c.textContent = fmt(needs); }
    if (s.errors) { const c = el('text', { class: 'cnt err', x: s.x - s.r - 6, y: by + 4, 'text-anchor': 'end' }, g); c.textContent = `${fmt(s.errors)} err`; }
    s.g = g;
    g.addEventListener('click', (e) => { e.stopPropagation(); selectStation(s.id); });
    g.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); selectStation(s.id); } });
  }
  if (ui.focusLane) {
    const row = A.stations.filter((s) => s.lane === ui.focusLane);
    if (row.length) {
      const xa = Math.min(...row.map((s) => s.x)) - 120, xb = Math.max(...row.map((s) => s.x)) + 120;
      const w = Math.max(700, xb - xa), cy = row[0].y;
      vb = { x: Math.max(0, (xa + xb) / 2 - w / 2), y: cy - (w * H / W) / 2, w, h: w * H / W };
    }
  }
  setVB();
}
svg.addEventListener('wheel', (e) => {
  if (ui.view !== 'stn') return;
  e.preventDefault();
  const r = svg.getBoundingClientRect(), px = vb.x + (e.clientX - r.left) / r.width * vb.w, py = vb.y + (e.clientY - r.top) / r.height * vb.h;
  const k = e.deltaY > 0 ? 1.15 : 1 / 1.15, nw = Math.min(W, Math.max(W / 4, vb.w * k)), nh = nw * H / W;
  vb = { x: px - (px - vb.x) * nw / vb.w, y: py - (py - vb.y) * nh / vb.h, w: nw, h: nh }; setVB();
}, { passive: false });
let drag = null;
svg.addEventListener('pointerdown', (e) => { if (ui.view === 'stn' && !e.target.closest('.stn')) { drag = { x: e.clientX, y: e.clientY, vx: vb.x, vy: vb.y }; svg.setPointerCapture(e.pointerId); } });
svg.addEventListener('pointermove', (e) => { if (!drag) return; const r = svg.getBoundingClientRect(); vb.x = drag.vx - (e.clientX - drag.x) / r.width * vb.w; vb.y = drag.vy - (e.clientY - drag.y) / r.height * vb.h; setVB(); });
svg.addEventListener('pointerup', () => { drag = null; });
document.getElementById('zoom').addEventListener('click', (e) => {
  const z = e.target.dataset.z; if (!z) return;
  if (z === 'reset') { vb = { x: 0, y: 0, w: W, h: H }; return setVB(); }
  const k = z === 'in' ? 1 / 1.3 : 1.3, cx = vb.x + vb.w / 2, cy = vb.y + vb.h / 2, nw = Math.min(W, Math.max(W / 4, vb.w * k)), nh = nw * H / W;
  vb = { x: cx - nw / 2, y: cy - nh / 2, w: nw, h: nh }; setVB();
});
const stopsOf = (seq) => seq.map(([i, code, , r]) => ({ s: A.map[i], st: code ? CODE[code] : r ? 'risky' : 'ok' }));
function runStationTrain(train, opts = {}) {
  const seq = opts.sub ? opts.stops : [{ s: 'prompt', st: 'ok' }, ...stopsOf(train.stops), { s: 'reply', st: 'ok' }];
  const dot = el('circle', { class: 'train' + (opts.sub ? ' sub' : ''), r: opts.sub ? 4.5 : 6, fill: 'var(--fg)' }, gT);
  live.push({ seq, i: 0, f: 0, dot, train, sub: !!opts.sub, hop: opts.hop || (seq.length > 60 ? 90 : 240) });
}
function tickStn(now, dt) {
  if (now > nextSpawn && live.filter((t) => !t.sub).length < 3 && !ui.train) { runStationTrain(pick()); nextSpawn = now + 1100 + Math.random() * 900; }
  for (let k = live.length - 1; k >= 0; k--) {
    const t = live[k]; t.f += dt / t.hop;
    while (t.f >= 1 && t.i < t.seq.length - 1) {
      t.f -= 1; t.i++;
      const stop = t.seq[t.i], S = st[stop.s];
      if (S && stop.st === 'errors') pulse(S.x, S.y, 'var(--warn)'); else if (S && stop.st !== 'ok') pulse(S.x, S.y, 'var(--signal)');
      if (!t.sub) { const br = t.train.branches.find((b) => b.at === t.i - 1); if (br && br.stops.length && SUB >= 0) runStationTrain(t.train, { sub: true, stops: [{ s: A.map[SUB], st: 'ok' }, ...stopsOf(br.stops)], hop: 180 }); }
    }
    if (t.i >= t.seq.length - 1) { t.dot.remove(); live.splice(k, 1); continue; }
    const P = st[t.seq[t.i].s], Q = st[t.seq[t.i + 1].s];
    if (!P || !Q || P.x == null || Q.x == null) { t.dot.remove(); live.splice(k, 1); continue; }
    t.dot.setAttribute('cx', P.x + (Q.x - P.x) * t.f); t.dot.setAttribute('cy', P.y + (Q.y - P.y) * t.f);
    t.dot.setAttribute('fill', LANE_C[(t.f < .5 ? P : Q).lane] || 'var(--fg)');
  }
}

/* ---------- view switching, legend, crumbs ---------- */
function setView(v, lane = null) {
  ui.view = v; ui.focusLane = v === 'stn' ? lane : null; ui.train = null;
  clearTrains(); svg.classList.remove('focus');
  document.getElementById('v-over').setAttribute('aria-pressed', String(v === 'over'));
  document.getElementById('v-stn').setAttribute('aria-pressed', String(v === 'stn'));
  document.getElementById('zoom').hidden = v !== 'stn';
  if (!A.T.length) return;
  (v === 'over' ? drawOverview : drawStations)();
  drawLegend(); drawCrumbs();
  if (v === 'over') document.getElementById('mapfoot').textContent = 'Each line is a kind of work, found by grouping runs by the areas they pass through. Each big station is an area. Red trains passed something that was flagged. Select an area to open its stations.';
}
document.getElementById('v-over').addEventListener('click', () => { setView('over'); showDefault(); });
document.getElementById('v-stn').addEventListener('click', () => { setView('stn'); showDefault(); });
function drawCrumbs() {
  const c = document.getElementById('crumbs');
  if (ui.view === 'over') c.innerHTML = '<b>Overview</b>';
  else c.innerHTML = `<button type="button" id="cr-over">Overview</button><span>›</span>` + (ui.focusLane ? `<button type="button" id="cr-all">All stations</button><span>›</span><b>${esc(DATA.lanes[ui.focusLane])}</b>` : '<b>All stations</b>');
  c.querySelector('#cr-over')?.addEventListener('click', () => { setView('over'); showDefault(); });
  c.querySelector('#cr-all')?.addEventListener('click', () => setView('stn'));
}
function drawLegend() {
  const lg = document.getElementById('legend'); lg.innerHTML = '';
  if (ui.view === 'over') {
    for (const f of A.families) {
      const b = document.createElement('button'); b.className = 'chip'; b.type = 'button'; b.style.setProperty('--c', f.c);
      b.setAttribute('aria-pressed', String(ui.sel === 'fam:' + f.id));
      b.innerHTML = `<i></i>${esc(f.name)} <small>${f.trains}</small>`;
      b.addEventListener('click', () => selectFamily(f.id)); lg.appendChild(b);
    }
  } else {
    for (const lane of LANE_ORDER) {
      if (!A.area[lane]) continue;
      const b = document.createElement('button'); b.className = 'chip'; b.type = 'button'; b.style.setProperty('--c', LANE_C[lane]);
      b.setAttribute('aria-pressed', String(ui.focusLane === lane));
      b.innerHTML = `<i></i>${esc(DATA.lanes[lane])}`;
      b.addEventListener('click', () => { setView('stn', ui.focusLane === lane ? null : lane); if (ui.focusLane) showArea(lane); }); lg.appendChild(b);
    }
  }
}

/* ---------- inspector ---------- */
const insp = document.getElementById('insp');
const rangeWords = () => document.getElementById('rangeLabel').textContent;
function highlightFamily(id) {
  if (ui.view !== 'over') return;
  svg.classList.toggle('focus', !!id);
  svg.querySelectorAll('.famline').forEach((p) => p.classList.toggle('on', p.dataset.fam === id));
}
function selectFamily(id) {
  const f = A.fam[id]; if (!f) return;
  ui.sel = 'fam:' + id; highlightFamily(id); drawLegend();
  svg.querySelectorAll('.area').forEach((g) => g.classList.remove('sel'));
  insp.innerHTML = `
    <div><p class="eyebrow">Kind of work · ${esc(rangeWords())}</p><h2>${esc(f.name)}</h2><div class="tags"><span class="tag" style="--c:${f.c}"><i></i>${f.share}% of runs</span>${f.errors ? `<span class="tag err">${f.errors} errors</span>` : ''}${f.soft ? `<span class="tag sig">${f.soft} flagged</span>` : ''}</div></div>
    <dl class="kv"><div><dt>Runs</dt><dd>${fmt(f.trains)}</dd></div><div><dt>Stops per run</dt><dd>${f.avgStops}</dd></div><div><dt>${COST} each (${f.priced}/${f.trains})</dt><dd>${money(f.avgCost)}</dd></div></dl>
    <div class="sec"><h3>Usual route</h3><div class="route"><span>Start</span>›${f.route.map((l) => `<span>${esc(DATA.lanes[l])}</span>`).join('›')}›<span>Finish</span></div></div>
    <div class="sec"><h3>Busiest stations</h3><ul class="list">${f.topStations.map(([sid, n]) => `<li><button type="button" data-stn="${sid}">${esc(st[sid]?.label)}</button><b>${fmt(n)}</b></li>`).join('')}</ul></div>
    <div class="sec"><h3>${DATA.hasCost ? 'Costliest' : 'Longest'} runs of this kind</h3><ul class="quotes">${f.samples.map((q) => `<li>${esc(q)}</li>`).join('')}</ul></div>
    <div class="acts"><button class="btn" type="button" id="showtrains">Show these ${fmt(f.trains)} trains</button></div>`;
  insp.querySelectorAll('[data-stn]').forEach((b) => b.addEventListener('click', () => go(['station', b.dataset.stn])));
  insp.querySelector('#showtrains').addEventListener('click', () => { ui.famFilter = id; ui.project = null; renderBoard(); document.querySelector('.board').scrollIntoView({ behavior: still ? 'auto' : 'smooth' }); });
}
function showArea(id) {
  const a = A.area[id]; if (!a) return;
  insp.innerHTML = `
    <div><p class="eyebrow">Area · ${esc(rangeWords())}</p><h2>${esc(a.name)}</h2><div class="tags"><span class="tag" style="--c:${LANE_C[id]}"><i></i>${a.share}% of moves</span>${a.errors ? `<span class="tag err">${a.errors} errors</span>` : ''}${a.unchecked ? `<span class="tag sig">${a.unchecked} unchecked</span>` : ''}${a.blocked ? `<span class="tag sig">${a.blocked} decision flags</span>` : ''}${a.risky ? `<span class="tag sig">${a.risky} high-risk flags</span>` : ''}</div></div>
    <dl class="kv"><div><dt>Calls</dt><dd>${fmt(a.calls)}</dd></div><div><dt>Stations</dt><dd>${a.stations}</dd></div><div><dt>${COST}</dt><dd>${coveredCost(a)}</dd></div></dl>
    <div class="sec"><h3>Busiest stations</h3><ul class="list">${a.top.map((sid) => `<li><button type="button" data-stn="${sid}">${esc(st[sid].label)}</button><b>${fmt(st[sid].calls)}${st[sid].errors ? ` · <span style="color:var(--danger)">${st[sid].errors} err</span>` : ''}</b></li>`).join('')}</ul></div>
    ${ui.view === 'over' ? `<div class="acts"><button class="btn" type="button" id="openarea">Open this area’s stations</button></div>` : ''}`;
  insp.querySelectorAll('[data-stn]').forEach((b) => b.addEventListener('click', () => go(['station', b.dataset.stn])));
  insp.querySelector('#openarea')?.addEventListener('click', () => { setView('stn', id); showArea(id); });
}
function selectArea(id) {
  ui.sel = 'area:' + id; highlightFamily(null); drawLegend();
  svg.querySelectorAll('.area').forEach((g) => g.classList.toggle('sel', g.dataset.area === id));
  showArea(id);
}
const flagged = new Set();
function selectStation(id) {
  const s = st[id]; if (!s) return;
  ui.sel = 'stn:' + id;
  A.stations.forEach((x) => x.g?.classList.toggle('sel', x.id === id));
  xfers.forEach((p) => p.classList.toggle('hl', p.dataset.a === id || p.dataset.b === id));
  applyLabels();
  const term = s.lane === 'terminal';
  const from = A.edges.filter((e) => e.b === id && e.a !== id).slice(0, 5), to = A.edges.filter((e) => e.a === id && e.b !== id).slice(0, 5);
  const bad = (s.errors || 0) + (s.unchecked || 0), soft = (s.pending || 0) + (s.unclear || 0) + (s.denied || 0) + (s.blocked || 0);
  const flow = (list, key) => list.length ? `<ul class="list">${list.map((e) => `<li><button type="button" data-go="${e[key]}">${esc(st[e[key]]?.label || e[key])}</button><b>${fmt(e.n)}</b></li>`).join('')}</ul>` : '<p class="note">None</p>';
  const samples = (s.samples || []).sort((a, b) => b.t - a.t);
  const show = [...samples.filter((x) => !x.risk).slice(0, 4), ...samples.filter((x) => x.risk).slice(0, 6)];
  insp.innerHTML = `
    <div><p class="eyebrow">${s.members ? 'Quieter stations' : 'Station'} · ${esc(rangeWords())}</p><h2>${esc(s.members ? `${s.members.length} more ${DATA.lanes[s.lane].toLowerCase()} stations` : s.label)}</h2>
      <div class="tags">${!term ? `<span class="tag" style="--c:${LANE_C[s.lane]}"><i></i>${esc(DATA.lanes[s.lane])}</span>` : ''}${s.errors ? `<span class="tag err">${s.errors} errors</span>` : ''}${s.unchecked ? `<span class="tag sig">${s.unchecked} unchecked</span>` : ''}${soft ? `<span class="tag sig">${soft} decision flags</span>` : ''}${s.risky ? `<span class="tag sig">${s.risky} high-risk flags</span>` : ''}</div></div>
    <dl class="kv">
      <div><dt>Calls</dt><dd>${fmt(s.calls)}</dd></div>
      <div><dt>${term ? 'Runs' : 'Error rate'}</dt><dd class="${s.errors ? 'bad' : ''}">${term ? fmt(A.T.length) : (100 * (s.errors || 0) / Math.max(1, s.calls)).toFixed(1) + '%'}</dd></div>
      <div><dt>${id === 'reply' ? COST + ' of replies' : COST}</dt><dd>${coveredCost(s)}</dd></div>
    </dl>
    ${s.members ? `<div class="sec"><h3>Folded in here</h3><ul class="list">${s.members.map((m) => `<li><span>${esc(m.label)}</span><b>${fmt(m.calls)}${m.errors ? ` · <span style="color:var(--danger)">${m.errors} err</span>` : ''}</b></li>`).join('')}</ul><p class="note">Each line names its ${MAXPER} busiest stations (flagged ones first). Narrow the time range or open this area to see these on their own.</p></div>` : ''}
    ${!term && !s.members ? `<p class="note">Used in ${fmt(s.visits)} of ${fmt(A.T.length)} runs, usually ${s.avgPos < .33 ? 'early' : s.avgPos > .66 ? 'late' : 'midway'}.${DATA.hasCost ? ' Cost covers only calls with model pricing data.' : ''}</p>` : ''}
    <div class="flows"><div class="sec"><h3>Arrives from</h3>${flow(from, 'a')}</div><div class="sec"><h3>Goes on to</h3>${flow(to, 'b')}</div></div>
    ${s.examples?.length && !s.members && !DATA.redacted ? `<div class="sec"><h3>Typical calls</h3><ul class="ex">${s.examples.map((x) => `<li>${esc(x)}</li>`).join('')}</ul></div>` : ''}
    ${show.length ? `<div class="sec"><h3>What to look at</h3><ul class="ex flagged">${show.map((x) => `<li class="${x.status}"><span class="st">${STATUS_NAME[x.status] || x.status} · ${dShort(x.t)}</span> ${esc(x.cmd)}<span class="msg">${esc(x.msg)}</span></li>`).join('')}</ul></div>` : ''}
    ${!term && !s.members ? `<div class="sec"><button class="btn ${flagged.has(id) ? 'on' : ''}" type="button" id="flag">${flagged.has(id) ? 'Flagged' : 'Flag this station'}</button><p class="note">${flagged.has(id) ? 'Not saved: flags last until you close this page. In the product, a flag becomes a draft rule for this station, backtested against these trains.' : 'Mark a station whose moves look wrong. Flags are a preview and are not saved.'}</p></div>` : ''}`;
  insp.querySelectorAll('[data-go]').forEach((b) => b.addEventListener('click', () => go(['station', b.dataset.go])));
  insp.querySelector('#flag')?.addEventListener('click', () => { flagged.has(id) ? flagged.delete(id) : flagged.add(id); selectStation(id); });
}
function showDefault() {
  if (!A.T.length) return;
  if (ui.view === 'over') selectFamily([...A.families].sort((a, b) => b.trains - a.trains)[0].id);
  else selectStation(A.stations.filter((s) => s.rank >= 0).sort((a, b) => a.rank - b.rank)[0].id);
}

/* ---------- board ---------- */
function traceTrain(t) {
  if (!t) return;
  if (t.t < A.lo || t.t >= A.hi) setRange(0, days.length - 1, 0);
  setView('stn'); ui.train = t;
  const ids = new Set(['prompt', 'reply', ...allStops(t).map((x) => A.map[x[0]]), ...(t.branches.length && SUB >= 0 ? [A.map[SUB]] : [])]);
  svg.classList.add('focus');
  A.stations.forEach((s) => s.g?.classList.toggle('on', ids.has(s.id)));
  xfers.forEach((p) => p.classList.toggle('on', ids.has(p.dataset.a) && ids.has(p.dataset.b)));
  const f = famC[t.family] || { name: 'Other work', c: 'var(--f5)' };
  insp.innerHTML = `<div><p class="eyebrow">Train</p><h2>${esc(t.prompt)}</h2><div class="tags"><span class="tag" style="--c:${f.c}"><i></i>${esc(f.name)}</span>${t.errors ? `<span class="tag err">${t.errors} errors</span>` : ''}${t.soft ? `<span class="tag sig">${t.soft} flagged</span>` : ''}</div></div>
    <dl class="kv"><div><dt>Stops</dt><dd>${fmt(t.n)}</dd></div><div><dt>Sub-agents</dt><dd>${t.branches.length}</dd></div><div><dt>${COST}</dt><dd>${money(t.cost)}</dd></div></dl>
    <p class="note">${esc(t.project)} · ${esc(t.source)} · ${new Date(t.t).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}. Its route is highlighted, and the train is replaying.</p>
    ${allStops(t).map(([i, code, , , policy, cmd]) => {
      const kind = code ? STATUS_KEYS[code] : policy;
      return kind ? `<p class="note">${esc(CAT[i].label)} · ${STATUS_NAME[kind]}${cmd ? '<br><code>' + esc(cmd) + '</code>' : ''}</p>` : '';
    }).join('')}
    <div class="acts"><button class="btn ghost" type="button" id="replay">Replay</button></div>`;
  const replay = () => { clearTrains(); setPlay(true); runStationTrain(t, { hop: t.n > 60 ? 70 : 300 }); };
  insp.querySelector('#replay').addEventListener('click', replay);
  if (!still) replay();
  document.querySelectorAll('#board tr').forEach((r) => r.classList.toggle('sel', r.dataset.id === t.id));
}
document.querySelectorAll('[data-sort]').forEach((b) => b.addEventListener('click', () => { ui.sort = b.dataset.sort; document.querySelectorAll('[data-sort]').forEach((x) => x.setAttribute('aria-pressed', String(x === b))); renderBoard(); }));
const BOARD_MAX = 300;
function renderBoard() {
  const tb = document.getElementById('board');
  let rows = A.T.filter((t) => (!ui.famFilter || t.family === ui.famFilter) && (!ui.project || t.project === ui.project));
  const by = { cost: (a, b) => (b.cost ?? -1) - (a.cost ?? -1) || b.n - a.n, err: (a, b) => b.soft - a.soft || b.errors - a.errors, big: (a, b) => b.n - a.n, new: (a, b) => b.t - a.t };
  rows = [...rows].sort(by[ui.sort]);
  const filt = document.getElementById('filter');
  const what = ui.famFilter ? (famC[ui.famFilter]?.name || 'this kind') : ui.project;
  filt.innerHTML = (what ? `Showing ${esc(what)} only <button type="button" id="clearf">Show all</button> ` : '') + (rows.length > BOARD_MAX ? `<span>First ${BOARD_MAX} of ${fmt(rows.length)}</span>` : '');
  if (DATA.hasCost && rows.length) {
    const priced = rows.filter(t => t.cost != null);
    const amount = priced.reduce((sum,t) => sum + t.cost, 0);
    filt.append(' · ' + (priced.length ? COST + ' ' + money(amount) : 'Cost unavailable') +
      ' (' + priced.length + '/' + rows.length + ' runs)');
  }
  filt.querySelector('#clearf')?.addEventListener('click', () => { ui.famFilter = null; ui.project = null; renderBoard(); });
  tb.innerHTML = '';
  const frag = document.createDocumentFragment();
  for (const t of rows.slice(0, BOARD_MAX)) {
    const tr = document.createElement('tr'); tr.className = 'row' + (ui.train === t ? ' sel' : ''); tr.tabIndex = 0; tr.dataset.id = t.id;
    const d = new Date(t.t), f = famC[t.family] || { name: 'Other work', c: 'var(--f5)' };
    tr.innerHTML = `<td>${d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })} ${d.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' })}</td><td class="dim">${esc(t.project)}</td><td><span class="dot" style="--c:${f.c}"></span>${esc(f.name)}</td><td class="p">${esc(t.prompt)}</td><td>${fmt(t.n)}</td><td class="${t.soft ? 'sig' : 'dim'}">${t.soft ? '● ' + t.soft : '0'}${t.errors ? `<span class="dim"> · ${t.errors} err</span>` : ''}</td><td class="r">${money(t.cost)}</td>`;
    tr.addEventListener('click', () => traceTrain(t));
    tr.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); traceTrain(t); } });
    frag.appendChild(tr);
  }
  tb.appendChild(frag);
}

// Links: #stations opens the detailed level; #days=7 opens the last 7 days.
const hash = new URLSearchParams(location.hash.slice(1));
ui.view = hash.has('stations') ? 'stn' : 'over';
document.getElementById('costhead').textContent = COST;
document.getElementById('built').textContent = `Built ${new Date(DATA.built).toLocaleString('en-US', { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' })} from ${DATA.sources.join(', ')}${DATA.redacted ? ' · prompts, commands and paths hidden' : ''}.`;
const nd = +hash.get('days');
if (nd > 0) setRange(Math.max(0, days.length - nd), days.length - 1, [1, 7, 30, 90].includes(nd) ? nd : null);
else setRange(0, days.length - 1, 0);
})();
