import { Mic, Player } from './audio.js';

const $ = (s) => document.querySelector(s);
const USD_INR = 88, IN_USD_MIN = 0.005, OUT_USD_MIN = 0.018;
let S = null;                 // latest desk snapshot
let officer = null, mic = null, player = null;
let curUser = null, curAgent = null;
let secIn = 0, secOut = 0;
const callText = {};          // call id -> transcript lines

// ---------- UI socket ----------
function connectUI() {
  const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/ui`);
  ws.onmessage = (ev) => handle(JSON.parse(ev.data));
  ws.onclose = () => setTimeout(connectUI, 1000);
}
connectUI();

function handle(e) {
  if (e.type === 'state') { S = e.state; if (e.model) $('#m-model').textContent = e.model; render(); return; }
  if (e.who && e.who.startsWith('call:')) { onCallEvent(e); return; }
  switch (e.type) {
    case 'transcript': onTranscript(e); break;
    case 'interim': onInterim(e.text); break;
    case 'turn_complete': curUser = null; curAgent = null; break;
    case 'interrupted': if (curAgent) curAgent.classList.add('cut'); curAgent = null; if (player) player.flush(); break;
    case 'tool_call': addTool(e); break;
    case 'tool_result': finishTool(e); break;
    case 'latency': flash('#m-lat', `${e.ms} ms`); break;
    case 'session': $('#conn').textContent = e.status === 'connected' ? 'live' : e.status; $('#conn').classList.toggle('live', e.status === 'connected');
      $('#mic').setAttribute('aria-pressed', e.status === 'connected' ? 'true' : 'false'); $('#mic-label').textContent = e.status === 'connected' ? 'On call' : 'Start call'; if (e.status === 'connected') hideEmpty(); break;
    case 'ring': break;
    case 'cost': { const rs = ((e.in_s / 60) * IN_USD_MIN + (e.out_s / 60) * OUT_USD_MIN) * USD_INR; $('#m-cost').textContent = `Rs ${rs.toFixed(2)}`; break; }
    case 'level': if (!mic) drawLevel(e.rms, e.role === 'agent'); if (e.role === 'user' && e.who === 'officer' && e.rms > 0.02) listening(); break;
  }
}

function flash(sel, text) { const el = $(sel); el.textContent = text; el.classList.add('flash'); setTimeout(() => el.classList.remove('flash'), 600); }

function hideEmpty() { const e = $('#empty'); if (e) e.remove(); }

function bubble(role) {
  hideEmpty();
  const d = document.createElement('div');
  d.className = `msg ${role}`;
  d.innerHTML = `<div class="who">${role === 'user' ? 'Field officer' : 'Post Cover'}</div><div class="tx"></div>`;
  $('#convo').appendChild(d);
  $('#convo').scrollTop = 1e9;
  return d;
}

let live = null, liveTimer = null;
function listening() {
  if (curUser) return;
  if (!live) { live = bubble('user'); live.classList.add('listening'); live.querySelector('.tx').textContent = 'listening\u2026'; }
  clearTimeout(liveTimer); liveTimer = setTimeout(() => { if (live && live.classList.contains('listening') && live.querySelector('.tx').textContent === 'listening\u2026') { live.remove(); live = null; } }, 4000);
}
function onInterim(text) { listening(); if (live) live.querySelector('.tx').textContent = text; }
function onTranscript(e) {
  if (e.role === 'user' && live && !curUser) { curUser = live; curUser.classList.remove('listening'); curUser.querySelector('.tx').textContent = ''; live = null; }
  if (e.role === 'agent' && live) { live.remove(); live = null; }
  if (e.role === 'user') {
    if (!curUser) { curUser = bubble('user'); curAgent = null; }
    curUser.querySelector('.tx').textContent += e.text;
  } else {
    if (!curAgent) { curAgent = bubble('agent'); curUser = null; }
    curAgent.querySelector('.tx').textContent += e.text;
  }
  $('#convo').scrollTop = 1e9;
}

const toolRows = {};
function addTool(e) {
  hideEmpty();
  const d = document.createElement('div');
  d.className = 'tool';
  d.innerHTML = `<span class="nm">${e.name}</span><span class="ms">running</span>`;
  $('#convo').appendChild(d); $('#convo').scrollTop = 1e9;
  toolRows[e.id] = d; curAgent = null; curUser = null;
}
function finishTool(e) {
  const d = toolRows[e.id]; if (!d) return;
  d.querySelector('.ms').textContent = e.name === 'repair_roster' && e.result && e.result.solve_ms !== undefined
    ? `${e.ms} ms (solver ${e.result.solve_ms} ms${e.result.explain_ms ? `, explain ${e.result.explain_ms} ms` : ''})` : `${e.ms} ms`;
  if (e.scheduling) { const s = document.createElement('span'); s.className = `sch ${e.scheduling}`; s.textContent = e.scheduling; d.appendChild(s); }
  if (e.name === 'repair_roster' && e.result) flash('#m-solve', `${e.result.solve_ms ?? e.result.explain_ms ?? '\u2013'} ms`);
}

function onCallEvent(e) {
  if (e.type === 'transcript') {
    const cid = e.call; callText[cid] = callText[cid] || [];
    const arr = callText[cid];
    const role = e.role === 'user' ? 'guard' : 'desk';
    if (arr.length && arr[arr.length - 1].role === role) arr[arr.length - 1].text += e.text; else arr.push({ role, text: e.text });
    render();
  }
}

// ---------- rendering ----------
const name = (gid) => S.guards.find(g => g.id === gid)?.name ?? gid;
function render() {
  if (!S) return;
  $('#agency').textContent = S.agency;
  // header cost
  renderBoard(); renderSide();
}

function renderBoard() {
  const absent = new Set(S.absent);
  const blockedBy = conflictGuards();
  const hot = new Set((S.conflict || []).filter(c => c.startsWith('cover:')).map(c => c.split(':')[1]));
  const root = $('#sites'); root.innerHTML = '';
  for (const site of S.sites) {
    const col = document.createElement('div'); col.className = 'site';
    col.innerHTML = `<h4>${site.name}</h4><div class="area">${site.area}</div>`;
    for (const sh of ['D', 'N']) {
      const slots = S.slots.filter(s => s.site === site.id && s.shift === sh);
      if (!slots.length) continue;
      const h = document.createElement('div'); h.className = 'shift'; h.textContent = sh === 'D' ? 'Day \u00b7 8 AM to 8 PM' : 'Night \u00b7 8 PM to 8 AM';
      col.appendChild(h);
      for (const s of slots) {
        const cur = S.roster[s.id], prop = S.proposal ? S.proposal[s.id] : undefined;
        const row = document.createElement('div'); row.className = 'post' + (hot.has(s.id) ? ' hot' : ''); row.dataset.slot = s.id;
        const req = [s.needs_female && 'women only', s.needs_fire && 'fire trained', s.needs_armed && 'armed licence'].filter(Boolean).join(' \u00b7 ');
        let chips = '';
        if (cur && absent.has(cur)) chips += `<span class="chip abs">${name(cur)}</span>`;
        if (prop && prop !== cur) chips += `<span class="chip ${S.locked[s.id] === prop ? 'ok' : 'new'}">${name(prop)}</span>`;
        else if (cur && !absent.has(cur)) chips += `<span class="chip ${S.locked[s.id] === cur ? 'ok' : ''}">${name(cur)}</span>`;
        else if (S.proposal && !prop) chips += `<span class="chip gap">uncovered</span>`;
        else if (cur && absent.has(cur)) chips += `<span class="chip gap">open</span>`;
        row.innerHTML = `<div><div class="pn">${s.post}</div>${req ? `<div class="req">${req}</div>` : ''}</div><div class="chips">${chips}</div>`;
        col.appendChild(row);
      }
    }
    root.appendChild(col);
  }
  // why + blocked tray
  const why = $('#why');
  if (S.conflict_text) { why.hidden = false; $('#why-t').textContent = S.conflict_text; } else why.hidden = true;
  let tray = $('#blocked'); if (tray) tray.remove();
  if (blockedBy.length) {
    tray = document.createElement('div'); tray.className = 'blocked'; tray.id = 'blocked';
    tray.innerHTML = `<h5>Could cover it, but a rule says no</h5>` + blockedBy.map(b => `<span class="blk" data-g="${b.id}"><b>${b.name}</b><span>${b.why}</span></span>`).join('');
    why.after(tray);
  }
  requestAnimationFrame(drawSnap);
  renderStrip();
}

function renderStrip() {
  const r = S.rules;
  $('#rules').textContent = `Rule pack: ${r.state} \u00b7 ${r.regular_week_hours} h regular week, cap ${r.weekly_cap_hours} h with consent, overtime at double wages \u00b7 ${r.min_rest_hours} h rest between shifts \u00b7 no double shifts \u00b7 women-only frisking \u00b7 licensed armed posts`;
  const commit = [...S.events].reverse().find(e => e.kind === 'commit' && !e.undone);
  let t = 'Planned roster', cls = '';
  if (S.conflict && S.conflict.length) { t = `No legal roster \u00b7 ${S.conflict.length} rules in conflict`; cls = 'bad'; }
  else if (S.proposal) { const n = S.slots.filter(s => S.proposal[s.id] !== S.roster[s.id]).length; t = `Repaired \u00b7 ${n} change${n === 1 ? '' : 's'} \u00b7 ${S.chosen_rule ? '1 priced exception, needs approval' : '0 rule breaches'}`; cls = 'fix'; }
  else if (commit) { t = `Committed \u00b7 ${commit.data.changes.length} changes \u00b7 site leads notified`; cls = 'ok'; }
  else if (S.absent.length) { t = `${S.absent.length} absent \u00b7 repairing`; cls = 'bad'; }
  const el = $('#strip'); el.textContent = t; el.className = 'strip ' + cls;
}

function conflictGuards() {
  const say = { rest: 'resting after night duty', week: `would cross ${S.rules.weekly_cap_hours} h this week`, single: 'already on a post today', travel: 'too far away' };
  const out = [];
  for (const c of S.conflict || []) {
    const [k, v] = c.split(':');
    if (say[k] && S.guards.find(g => g.id === v)) {
      const g = S.guards.find(g => g.id === v);
      out.push({ id: v, name: g.name, why: k === 'week' ? `${g.hours_week} h so far, ${say[k]}` : say[k] });
    }
  }
  return out;
}

function drawSnap() {
  const svg = $('#snap'); const board = $('.board').getBoundingClientRect();
  const hots = [...document.querySelectorAll('.post.hot')];
  const blks = [...document.querySelectorAll('.blk')];
  if (!hots.length || !blks.length) {
    if (svg.childElementCount && !svg.classList.contains('release')) {   // the rule snaps: lines let go
      svg.classList.add('release');
      setTimeout(() => { svg.innerHTML = ''; svg.classList.remove('release'); }, 450);
    }
    return;
  }
  svg.classList.remove('release');
  svg.innerHTML = '';
  for (const h of hots) {
    const a = h.querySelector('.chips').getBoundingClientRect();
    for (const b of blks) {
      const r = b.getBoundingClientRect();
      const x1 = a.left - board.left + a.width / 2, y1 = a.top - board.top + a.height / 2;
      const x2 = r.left - board.left + r.width / 2, y2 = r.bottom - board.top;
      const p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      p.setAttribute('d', `M${x1},${y1} C${x1},${(y1 + y2) / 2} ${x2},${(y1 + y2) / 2} ${x2},${y2}`);
      svg.appendChild(p);
    }
  }
}
window.addEventListener('resize', () => requestAnimationFrame(drawSnap));

function renderSide() {
  // options
  const oc = $('#opts-card');
  if (S.options.length) {
    oc.hidden = false;
    const chosen = [...S.events].reverse().find(e => e.kind === 'choice')?.data?.option;
    $('#opts').innerHTML = S.options.map((o, i) => `<li class="opt ${i === 0 ? 'best' : ''} ${chosen === o.id ? 'chosen' : ''}">
      <div class="row"><span class="what">${o.id}. ${o.label}</span><span class="rs">Rs ${o.cost_inr.toLocaleString('en-IN')}</span></div>
      ${['week', 'travel'].includes(o.rule.split(':')[0]) ? '<div class="tag">needs ops head approval</div>' : ''}</li>`).join('');
  } else oc.hidden = true;
  // approvals
  const ac = $('#appr-card');
  if (S.approvals.length) {
    ac.hidden = false;
    $('#approvals').innerHTML = S.approvals.map(a => `<div class="appr ${a.status !== 'pending' ? 'done' : ''}">
      <div>${a.reason}</div><div class="rs">Rs ${Number(a.amount_inr).toLocaleString('en-IN')}</div>
      ${a.status === 'pending' ? `<div class="btns"><button class="yes" data-a="${a.id}" data-v="true">Approve</button><button data-a="${a.id}" data-v="false">Reject</button></div>`
        : `<div class="st">${a.status} by ${a.by || 'ops head'}</div>`}</div>`).join('');
  } else ac.hidden = true;
  // calls
  const cc = $('#calls-card');
  if (S.calls.length) {
    cc.hidden = false;
    $('#calls').innerHTML = S.calls.map(c => `<li><span><b>${c.name}</b> \u00b7 ${c.lang_name}</span>
      <span class="st ${c.status.split(' ')[0]}">${c.status}</span>
      <span class="sub">${c.slot_text || ''}${c.earliest ? ` \u00b7 reaching ${c.earliest}` : ''}${c.reason ? ` \u00b7 ${c.reason}` : ''}</span>
      ${(callText[c.id] || []).slice(-2).map(t => `<span class="sub"><i>${t.role}:</i> ${t.text}</span>`).join('')}
      ${['ringing'].includes(c.status) ? `<a href="/call?id=${c.id}" target="_blank" rel="noopener">open ${c.name}'s phone</a>` : ''}</li>`).join('');
  } else cc.hidden = true;
  // ledger
  const ev = S.events.slice(-14).reverse();
  $('#ledger').innerHTML = ev.length ? ev.map(e => `<li><span class="t">${new Date(e.t * 1000).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false })}</span><span>${e.text}${e.undone ? ' (undone)' : ''}</span></li>`).join('')
    : '<li class="muted">Nothing yet today.</li>';
}

document.addEventListener('click', async (ev) => {
  const b = ev.target.closest('button[data-a]');
  if (b) await fetch(`/api/approve/${b.dataset.a}?approve=${b.dataset.v}`, { method: 'POST' });
});

// ---------- officer call ----------
async function startCall(withMic = true) {
  player = player || new Player();
  player.onLevel = (r) => drawLevel(r, true);
  officer = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/officer`);
  officer.binaryType = 'arraybuffer';
  officer.onmessage = (ev) => {
    if (typeof ev.data === 'string') { const m = JSON.parse(ev.data); if (m.type === 'error') { $('#conn').textContent = m.error; stopCall(); } return; }
    secOut += ev.data.byteLength / 48000; player.play(ev.data); render();
  };
  officer.onclose = () => stopCall();
  await new Promise(r => officer.addEventListener('open', r, { once: true }));
  if (!withMic) { $('#mic-label').textContent = 'End call'; $('#mic').setAttribute('aria-pressed', 'true'); return; }
  mic = new Mic((pcm) => { if (officer?.readyState === 1) { officer.send(pcm); secIn += pcm.byteLength / 32000; } }, (r) => drawLevel(r, false));
  await mic.start();
  $('#mic').setAttribute('aria-pressed', 'true'); $('#mic-label').textContent = 'End call';
}
function stopCall() {
  if (mic) mic.stop(); mic = null;
  if (officer && officer.readyState <= 1) officer.close(); officer = null;
  $('#mic').setAttribute('aria-pressed', 'false'); $('#mic-label').textContent = 'Start call';
  $('#conn').classList.remove('live'); if ($('#conn').textContent === 'live') $('#conn').textContent = 'call ended';
}
$('#mic').addEventListener('click', () => (officer ? stopCall() : startCall(true)));
document.addEventListener('keydown', (e) => { if (e.code === 'Space' && e.target === document.body) { e.preventDefault(); $('#mic').click(); } });

$('#typed').addEventListener('submit', async (e) => {
  e.preventDefault();
  const t = $('#typed-in').value.trim(); if (!t) return;
  if (!officer) await startCall(false);
  officer.send(JSON.stringify({ type: 'text', text: t }));
  const b = bubble('user'); b.querySelector('.tx').textContent = t; curUser = null;
  $('#typed-in').value = '';
});

$('#load')?.addEventListener('click', async () => { await fetch('/api/reset', { method: 'POST' }); $('#empty .lead').textContent = 'Scenario loaded: 3 sites, 18 posts, 26 guards.'; });

// level meter
const lv = $('#level').getContext('2d'); const hist = [];
function drawLevel(r, agent) {
  hist.push({ r: Math.min(1, r * 4), agent }); if (hist.length > 55) hist.shift();
  lv.clearRect(0, 0, 220, 36);
  hist.forEach((h, i) => { lv.fillStyle = h.agent ? '#1B4FD6' : '#17181A'; const hh = Math.max(2, h.r * 34); lv.fillRect(i * 4, 18 - hh / 2, 2, hh); });
}


