'use strict';
const $ = (id) => document.getElementById(id), esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const ROLES = [['crm', 'CRM team'], ['manager', 'Project manager'], ['sales', 'Sales']], WHO = { manager: 'project manager', crm: 'CRM team' };
let TODAY = '2026-01-01', items = [], chats = {}, me = {}, role = 'crm', open = null, undo = null, said = '', bad = '', ask = '', form = false, moved = null, timer = 0, spin = 0, fresh = false, busy = false, skips = [], drawn = null, fbOpen = null, fbSkip = false, asked = +new URLSearchParams(location.search).get('stage') || null;      // ?stage= comes from an email's link
const add = (d, n) => { const x = new Date(d + 'T00:00Z'); x.setUTCDate(x.getUTCDate() + n); return x.toISOString().slice(0, 10); };
const fmt = (d) => d ? new Date(d.slice(0, 10) + 'T00:00Z').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' }) : '';
const days = (a, b) => { const n = Math.round((new Date(b.slice(0, 10)) - new Date(a.slice(0, 10))) / 864e5); return n + (n === 1 ? ' day' : ' days'); };
const cur = () => items.find((i) => i.id === open), late = (i) => i.due && i.due < TODAY && i.st !== 'raised', forCrm = (i) => i.alert || ['crm', 'draft', 'blocked'].includes(i.st), mine = (i) => role === 'crm' || role === 'sales' ? forCrm(i) : i.st === role;
const cr = (n) => n ? (n >= .1 ? `₹${+n.toFixed(2)}${Number.isInteger(+n.toFixed(2)) ? '.0' : ''} cr` : `₹${+(n * 100).toFixed(1)} lakh`) : 'No amount';

const ORDER = ['alert', 'crm', 'draft', 'blocked', 'manager', 'planned', 'raised'], at = (x) => ORDER.indexOf(x.alert ? 'alert' : x.st), byNeed = (a, b) => at(a) - at(b) || (a.plan < b.plan ? -1 : 1);
const urgent = (not) => [...items].sort(byNeed).find((i) => mine(i) && i.id !== not);

// ---- tower drawing (same as the website) ----
const S = 54, W = 6, D = 4, H = 1.9, T = .27, BASE = 545;
const P = (x, y, z) => [(400 + (x - y) * .866 * S).toFixed(1), (BASE + (x + y) * .5 * S - z * S).toFixed(1)].join();
const poly = (c, ...p) => `<polygon class="${c}" points="${p.map((q) => P(...q)).join(' ')}"/>`;
const L = (c, x0, x1, z0, z1, y = D) => poly(c, [x0, y, z0], [x1, y, z0], [x1, y, z1], [x0, y, z1]);
const R = (c, y0, y1, z0, z1, x = W) => poly(c, [x, y0, z0], [x, y1, z0], [x, y1, z1], [x, y0, z1]);
const box = (x, y, z, a, b, h, l, r, t) => L(l, x, x + a, z, z + h, y + b) + R(r, y, y + b, z, z + h, x + a) + poly(t, [x, y, z + h], [x + a, y, z + h], [x + a, y + b, z + h], [x, y + b, z + h]);
const line = (c, a, b) => `<path class="${c}" d="M${P(...a)}L${P(...b)}"/>`;
const floor = (n, bare) => {
  const z = (n - 1) * H, h = H - T; let s = L('inL', 0, W, z, z + h) + R('inR', 0, D, z, z + h);
  for (let k = 0; k < 4; k++) { const a = k * 1.5 + .2, b = a + 1.2; s += bare ? L('bL', a, b, z, z + (k % 2 ? .5 : .28)) + line('rail', [a + .4, D, z + .3], [a + .4, D, z + h]) + line('rail', [a + .8, D, z + .3], [a + .8, D, z + h]) : L('bL', a, b, z, z + h) + L('inL', a + .24, b - .24, z + .5, z + 1.3) + L('gl', a + .29, b - .29, z + .5, z + 1.24) + L('slL', a + .16, b - .16, z + .42, z + .5); }
  for (let k = 0; k < 3; k++) { const a = k * 1.333 + .2, b = a + 1.03; s += bare ? R('bR', a, b, z, z + (k % 2 ? .28 : .5)) + line('rail', [W, a + .5, z + .3], [W, a + .5, z + h]) : R('bR', a, b, z, z + h) + R('inR', a + .2, b - .2, z + .5, z + 1.3) + R('gr', a + .25, b - .25, z + .5, z + 1.24); }
  for (let k = 0; k < 5; k++) { const a = Math.min(k * 1.5, W - .26); s += L('wL', a, a + .26, z, z + h); }
  for (let k = 0; k < 4; k++) { const a = Math.min(k * 1.333, D - .26); s += R('wR', a, a + .26, z, z + h); }
  return s + L('sh', 0, W, z + h - .26, z + h) + R('sh', 0, D, z + h - .14, z + h) + box(-.14, -.14, z + h, W + .28, D + .28, T, 'slL', 'slR', 'slT');
};
const man = (n) => { const [x, y] = P(3.4, 1.7, n * H).split(',').map(Number); let s = ''; for (const [a, b] of [[.3, .3], [2.9, .3], [5.6, .3], [.3, 3.6], [2.9, 3.6], [5.6, 3.6]]) for (const [c, d] of [[0, 0], [.17, 0], [0, .17], [.17, .17]]) s += line('bar', [a + c, b + d, n * H], [a + c, b + d, n * H + .72]);
  return s + `<g transform="translate(${x} ${y})"><path d="M-46 6L-4 -5L10 3L-30 16Z" fill="#0b1f17" opacity=".2"/><path d="M-9 0V-24H-1V0ZM2 0V-24H10V0Z" fill="#0a2a1e"/><path d="M-13 -22V-46Q-13 -54 -4 -54H6Q14 -54 14 -46V-22Z" fill="#ff6b2c"/><path d="M-13 -38H14M-5 -54V-22M7 -54V-22" stroke="#fff4c9" stroke-width="3.4"/><circle cx="1" cy="-62" r="8" fill="#9a6240"/><path d="M-11 -65A12 11 0 0 1 12 -65H16V-61H-11Z" fill="#fff"/></g>`; };
const lattice = (x, y0, y1, w, n) => { const h = (y1 - y0) / n; let d = `M${x} ${y0}V${y1}M${x + w} ${y0}V${y1}`; for (let i = 0; i < n; i++) { const y = y0 + i * h; d += `M${x} ${y}H${x + w}M${i % 2 ? x : x + w} ${y}L${i % 2 ? x + w : x} ${y + h}`; } return d; };
const built = (t) => { const own = items.filter((x) => x.t === t), done = own.filter((x) => x.fin || x.st === 'raised').map((x) => x.n), left = own.filter((x) => !x.fin).map((x) => x.n - 1); return Math.max(0, ...done, left.length ? Math.min(...left) : 0); };
const solid = (i) => i.n <= built(i.t) || items.some((x) => x.t === i.t && x.n === i.n && x.fin);
let key = '';
const tower = () => {
  const i = cur(), here = [i, ...items.filter((x) => x.t === i.t && x !== i)], up = Math.max(built(i.t), ...here.map((x) => x.n)), top = Math.max(built(i.t), ...here.filter(solid).map((x) => x.n));
  if (key !== i.t + up + '/' + top) { key = i.t + up + '/' + top;
    const y = BASE - Math.max(up, 3) * H * S - 175; let j = `M-60 ${y}H745M-20 ${y - 24}H640M640 ${y - 24}L668 ${y - 74}L745 ${y}M668 ${y - 74}L200 ${y - 24}M385 ${y}V${y + 62}`; for (let k = 0; k < 17; k++) j += `M${-60 + k * 40} ${y}l20 -24l20 24`;
    $('tower').innerHTML = `<g id="cam"><path class="steel" d="${j}${lattice(660, y, 560, 34, Math.round((560 - y) / 38))}"/><rect x="700" y="${y}" width="42" height="40" fill="#b9b7ae"/>${poly('gd', [-3.2, -3, 0], [9.5, -3, 0], [9.5, 7, 0], [-3.2, 7, 0])}${poly('sh', [0, D, 0], [W, D, 0], [W - 2, 6.9, 0], [-3, 6.9, 0], [-3, 3, 0], [0, 0, 0])}${Array.from({ length: up }, (_, k) => { const n = k + 1, x = here.find((q) => q.n === n); return `<g class="fl" id="f${n}" ${x ? `data-a="open" data-v="${x.id}"` : ''}>${floor(n, n > top - 2 && n > 1)}</g>${n === top ? man(n) : ''}`; }).join('')}<g id="tag"></g></g>`; }
  for (let n = 1; n <= up; n++) { const x = here.find((q) => q.n === n), c = $('f' + n).classList; c.toggle('sel', x === i); c.toggle('go', x === i && i.st === 'raised'); c.toggle('ghost', !!x && !solid(x)); c.toggle('over', here.some((q) => q.n === n && late(q))); c.toggle('set', fresh && x === i); }
  const z = (i.n - .5) * H, a = P(0, D, z).split(',').map(Number), small = innerWidth <= 860;
  $('tag').innerHTML = `<path class="tagline" d="M${a[0] - 8} ${a[1]}H${a[0] - 60}"/><text class="tag" text-anchor="end" x="${a[0] - 68}" y="${a[1] + 10}">${esc(i.t.slice(0, 5))}${i.nf ? '' : ' ' + i.n}</text>`;
  $('tower').setAttribute('viewBox', small ? '40 90 720 470' : '0 0 800 900');
  $('cam').setAttribute('style', `transform:translateY(${((small ? 185 : 330) - (BASE - i.n * H * S)).toFixed(1)}px)`);
};
const sky2 = (seed, y, lo, hi) => { let x = -20, r = seed, s = ''; const n = () => (r = (r * 16807) % 2147483647) / 2147483647; while (x < 920) { const w = 50 + n() * 80, h = lo + n() * (hi - lo); s += `M${x | 0} 900V${(y - h) | 0}h${w | 0}V900Z`; x += w + n() * 22; } return s; };
$('c1').setAttribute('d', sky2(71, 760, 60, 330)); $('c2').setAttribute('d', sky2(19, 900, 40, 190));

// ---- panels ----
const btn = (a, t, c = 'main') => `<button type="button" class="${c}" data-a="${a}">${t}</button>`;
const status = (i) => ({ crm: role === 'crm' ? 'Is the demand raised?' : 'With the CRM team', draft: role === 'crm' ? 'Ask the project manager?' : 'Not asked yet', planned: 'Asks on ' + fmt(i.askon), blocked: 'Blocked: ' + esc(i.why), raised: 'Raised ' + fmt(i.raised) }[i.st] || i.alert && 'No reply since ' + fmt(i.since) || `With the ${WHO[i.st]}, ${late(i) ? days(i.due, TODAY) + ' late' : 'due ' + fmt(i.due)}`);
const mark = (i) => i.alert || i.st === 'blocked' ? 'l' : mine(i) && role !== 'manager' ? 'n' : i.st === 'raised' ? 'd' : i.st === 'planned' ? 'p' : '';
const rows = (i) => { const w = (n, v) => `<div><dt>${n}</dt><dd>${v}</dd></div>`, done = i.fin || i.st === 'raised'; return `<dl class="who">${w('Work finished', done ? fmt(i.fin) : i.done ? fmt(i.done) + ', proof not in yet' : 'Not confirmed')}${w('Photos', i.photos.length ? i.photos.length : 'None yet')}${w('Architect’s certificate', !i.hascert ? 'None yet' : i.certpdf ? `<a href="${esc(i.certurl)}" target="_blank" rel="noopener">Open ${esc(i.cert || 'PDF')}</a>` : `<button type="button" class="link" data-a="look" data-v="${i.photos.length}">Open ${esc(i.cert || 'certificate')}</button>`)}</dl>`; };
const pics = (list, live) => list.length ? `<div class="pics">${list.slice(0, 8).map((u, k) => { const img = `<img src="${esc(u)}" alt="Site photo ${k + 1}" loading="lazy">`; return live ? `<button type="button" data-a="look" data-v="${k}" aria-label="Open photo ${k + 1} of ${list.length}">${img}</button>` : img; }).join('')}</div>` : '';
const SPOT = ['Whole floor', 'Close-up 1', 'Close-up 2', 'Building from outside'];
const shots = (i) => [...i.photos.map((u, k) => [me.sample ? SPOT[k] : `Photo ${k + 1} of ${i.photos.length}`, `<img src="${esc(u)}" alt="">`]), ...(i.hascert && !i.certpdf ? [['Architect’s certificate', i.certurl ? `<img src="${esc(i.certurl)}" alt="">` : `<div class="paper"><b>Stage certificate</b><dl><dt>Number</dt><dd>${esc(i.cert)}</dd><dt>Stage</dt><dd>${esc(i.m)}</dd><dt>Finished</dt><dd>${fmt(i.fin)}</dd></dl><p>Sample. Not a real certificate.</p></div>`]] : [])];
let spot = 0;
const look = (k) => { const i = cur(), all = shots(i), d = $('look'); spot = (k + all.length) % all.length; d.innerHTML = `<div class="bar"><b>${esc(all[spot][0])}</b>${btn('shut', 'Close', 'alt')}</div><div class="shot">${all[spot][1]}</div>${all.length > 1 ? `<div class="bar">${btn('prev', 'Previous', 'alt')}<span>${spot + 1} of ${all.length}</span>${btn('onward', 'Next', 'alt')}</div>` : ''}`; if (!d.open) d.showModal(); };
const REASON = { material: 'Material', labour: 'Labour', drawings: 'Drawings', other: 'Other' };
const shift = (i) => { const m = i.moved; if (!m || i.st === 'raised') return ''; const names = (m.kind || '').split(',').filter(Boolean).map((k) => REASON[k]).join(', '), own = m.words && m.words.toLowerCase() !== m.kind ? m.words.replace(/[.\s]+$/, '') : '', why = own && names.includes(',') ? `${names}: ${own}` : own || names; return `<p class="shift"><b>${m.new === i.plan ? `Was ${fmt(m.old)}, now ${fmt(m.new)}.` : `Now ${fmt(i.plan)}.`}</b> ${why ? esc(why[0].toUpperCase() + why.slice(1)) + '.' : 'No reason given yet.'} Moved ${m.n === 1 ? 'once' : m.n + ' times'}.</p>`; };
const head = (i, t) => `<div><h1>${t || esc(i.m)}</h1></div><div><div class="sum" id="sum">${cr(i.amt)}</div><p class="flats">${t ? esc(i.m) + (i.flats ? ', ' + i.flats + ' flats' : '') : i.flats ? 'from ' + i.flats + ' flats' : 'Number of flats not given'}</p></div>${t ? '' : shift(i)}`;
const NAMES = { ask: 'asked the project manager', early: 'opened it early', call: 'logged a call', 'call undone': 'undid a call note', 'no reply': 'asked for a call', finish: 'marked it ready for demand', send_back: 'sent it back', raise: 'raised the demand', unraise: 'undid the raise', delay: 'moved the date', block: 'marked it blocked', remind_me: 'brought it to the CRM team', plan: 'changed the planned date', lock: 'changed the date setting' };
const story = (i) => i.log.length ? `<details id="log"><summary>What happened so far</summary><ul class="log">${i.log.map((h) => `<li><b>${esc(h.who)}</b> ${esc(NAMES[h.action] || h.action)}${h.detail ? '. ' + esc(h.detail) : ''}<br><span>${fmt(h.at)}, ${esc(h.at.slice(11))}</span></li>`).join('')}</ul></details>` : '';
const heard = (i) => i.calls.length ? `<section class="calls"><h2>Calls</h2>${i.calls.map((c) => `<div><p>${esc(c.summary)}</p><span>${esc(c.who)}, ${fmt(c.at)}${c.voice ? ', from a recording' : ''}</span>${c.words !== c.summary ? `<details><summary>${c.voice ? 'Full transcript' : 'What was typed'}</summary><p>${esc(c.words)}</p></details>` : ''}</div>`).join('')}</section>` : '';
const logger = (i) => `<form class="fields" id="call"><label for="cw">What did ${esc(i.pm || 'the project manager')} say?<textarea id="cw" rows="3" maxlength="2000" required placeholder="Drawings are late, slab will be done by 5 Jan"></textarea></label><div class="act"><button class="main">Log the call</button>${me.hear ? '<label class="alt up" for="cf">Send a recording<input id="cf" type="file" accept="audio/*,.ogg,.m4a,.mp3,.opus,.amr"></label>' : ''}${i.alert ? '' : btn('nocall', 'Cancel', 'alt')}</div><p class="small">SiteYes writes a short summary and updates the date.</p></form>`;
const card = (i) => {
  const crm = role === 'crm', talks = crm || role === 'sales', warn = i.q ? `<p class="note"><b>Please check</b>${esc(i.q)}</p>` : '', calling = talks && ask === 'call', end = heard(i) + story(i), offer = talks && !calling ? btn('call', 'Log a call', 'alt') : '';
  if (i.st === 'raised') return head(i, i.flats ? `Raised for ${i.flats} flats` : 'Raised') + rows(i) + `<p>Finished to raised in ${days(i.fin, i.raised)}.</p>` + (crm && !me.told && fbOpen === i.id ? `<form class="fields" id="fb"><label for="ft">What should we change in SiteYes?<input id="ft" maxlength="500" required placeholder="One line is enough"></label><div class="act"><button class="main">Send</button>${btn('skipfb', 'Skip', 'alt')}</div></form>` : '') + end;
  if (i.st === 'crm') return head(i) + warn + rows(i) + pics(i.photos, true) + (crm ? ask === 'back' ? `<form class="fields" id="back"><label for="bw">What is wrong?<input id="bw" maxlength="200" required placeholder="Photos are not clear"></label><div class="act"><button class="main">Send back</button>${btn('nocall', 'Cancel', 'alt')}</div></form>` : `<p class="q">Is the demand raised in your CRM?</p><div class="act">${btn('raise', 'Yes, it’s raised')}${btn('later', 'Not yet', 'alt')}</div><p>${btn('back', 'Something is wrong with the proof', 'link')}</p>` : '') + end;
  if (i.st === 'draft') return head(i) + `<dl class="who"><div><dt>Planned finish</dt><dd>${fmt(i.plan)}</dd></div><div><dt>Reply needed by</dt><dd>${fmt(add(TODAY, 1))}</dd></div></dl>` + (crm ? `<p class="q">Ask the project manager if it’s finished?</p><div class="act">${btn('ask', 'Yes, ask')}${btn('week', 'Next week', 'alt')}</div>` : '') + end;
  if (i.st === 'planned') return head(i) + (crm ? `<label class="date" for="pd">Planned finish<input id="pd" type="date" value="${i.plan}"></label><label class="lock"><input id="lk" type="checkbox" ${i.lock ? 'checked' : ''}>This date is fixed</label><p>${i.lock ? 'SiteYes will ask the project manager by itself on ' : 'SiteYes will check with you on '}${fmt(i.askon)}.</p>${calling ? logger(i) : `<div class="act">${btn('ask', 'Ask now', 'alt')}${offer}</div>`}` : `<dl class="who"><div><dt>Planned finish</dt><dd>${fmt(i.plan)}</dd></div></dl>` + (calling ? logger(i) : `<div class="act">${offer}</div>`)) + end;
  if (i.st === 'blocked') return head(i) + `<p class="q late">Blocked: ${esc(i.why)}</p>` + (calling ? logger(i) : `<div class="act">${crm ? btn('ask', 'Ask again') : ''}${offer}</div>`) + end;
  if (i.alert) return head(i) + `<p class="q late">No reply from ${esc(i.pm || 'the project manager')} since ${fmt(i.since)}</p>` + warn + (talks ? `<p>${i.phone ? `Call <a href="tel:${esc(i.phone.replace(/[^\d+]/g, ''))}">${esc(i.phone)}</a>, then write what you heard.` : 'Please call, then write what you heard.'}</p>` + logger(i) : '') + rows(i) + end;
  return head(i) + warn + rows(i) + pics(i.photos, true) + (calling ? logger(i) : talks ? `<div class="act">${me.sample ? btn('as', 'Open the project manager’s chat', 'alt') : ''}${offer}</div>` : '') + end;
};
// ---- the sample chat, in place of Telegram ----
const chat = (i) => {
  const about = i || (moved && moved.st !== role ? moved : null), list = (chats[role] || []).filter((m) => about && m.stage === about.id).slice(-4), others = items.filter((x) => x.st === role && x !== i), talk = list.map((m) => m.mine ? `<div class="b me">${m.photos ? pics(me.pics) : ''}${m.text ? `<span>${esc(m.text)}</span>` : ''}</div>` : `<div class="b">${m.photos ? pics(me.pics) : ''}<span>${esc(m.text)}</span></div>`).join('');
  if (!i) return `<div class="chat">${talk || '<p>Nothing is waiting for you.</p>'}</div>${about && chats.manager_step === 'cause' ? `<div class="replies">${Object.entries(REASON).map(([k, t]) => { const on = about.kinds.split(',').includes(k); return `<button type="button" class="alt${on ? ' on' : ''}" aria-pressed="${on}" data-a="tap-c-${k}">${on ? '✓ ' : ''}${t}</button>`; }).join('')}${btn('tap-c-done', 'Done')}</div>` : ''}${about && ['cause', 'more'].includes(chats.manager_step) ? '<form class="say" id="say"><input id="msg" maxlength="500" autocomplete="off" aria-label="Details" placeholder="Type the details"><button class="alt">Send</button></form>' : ''}`;
  const st = chats.manager_step, causes = btn('tap-c-material', 'Material', 'alt') + btn('tap-c-labour', 'Labour', 'alt') + btn('tap-c-drawings', 'Drawings', 'alt') + btn('tap-c-other', 'Other', 'alt'), asked = list.at(-1)?.text.startsWith('When did the work finish');
  const quick = st === 'why' ? causes : !i.done && asked ? btn('tap-d0', 'Today') + btn('tap-d1', 'Yesterday', 'alt') : !i.done ? btn('tap-fin', 'Finished') + btn('tap-when', 'Not finished', 'alt') + btn('tap-why', 'Blocked', 'alt') : i.photos.length < 4 ? btn('photos', 'Send 4 photos') : btn('cert', 'Send certificate');
  const type = `<form class="say" id="say"><input id="msg" maxlength="500" autocomplete="off" aria-label="Your reply" placeholder="Or type, like 1 week delay"><button class="alt">Send</button></form>`;
  return `<div class="chat">${talk}</div><div class="replies">${quick}</div>${type}${others.length ? `<section class="list"><h2>Also waiting</h2>${others.map((x) => `<button type="button" class="row" data-a="open" data-v="${x.id}"><i></i><b>${esc(x.m)}</b><span>${cr(x.amt)}</span></button>`).join('')}</section>` : ''}`;
};
const pickFile = (c) => `<label class="${c}" for="file">Upload Excel<input id="file" type="file" accept=".xlsx,.csv"></label>`;
const adder = () => `<form class="fields" id="new"><h1>Add a stage</h1><div class="pair"><label for="nt">Tower<input id="nt" maxlength="40" required></label><label for="nd">Planned finish<input id="nd" type="date" required></label></div><label for="ns">Stage<input id="ns" maxlength="80" placeholder="7th floor slab" required></label><div class="pair"><label for="na">Amount in crore<input id="na" type="number" step="0.01" min="0" max="10000"></label><label for="nf">Flats<input id="nf" type="number" min="0" max="5000"></label></div><div class="act"><button class="main">Add stage</button>${btn('cancel', 'Cancel', 'alt')}</div></form>`;
const draw = () => {
  const web = role === 'crm' || role === 'sales', queue = items.filter((i) => i.st === role).sort((a, b) => a.due < b.due ? -1 : 1);
  const told = !web && moved && moved.st !== role;
  if (!web && !told && queue.length && !queue.some((i) => i.id === open)) open = queue[0].id;
  if (!cur() && asked) open = items.find((i) => i.id === asked)?.id ?? null; asked = null;
  if (!cur()) open = (urgent() || items[0])?.id ?? null;
  const i = cur(), n = items.filter(mine).length, sum = items.filter(mine).reduce((a, x) => a + x.amt, 0), typing = $('msg')?.value, notes = $('cw')?.value, was = drawn, logOpen = $('log')?.open;
  $('app').className = 'app ' + (busy ? 'busy ' : '') + (i && i.st === 'raised' && web ? 'done' : (web ? i && mine(i) : queue.length) ? 'need' : '');
  $('roles').hidden = !me.sample;
  $('roles').innerHTML = ROLES.map(([k, t]) => `<button type="button" data-a="role" data-v="${k}" ${k === role ? 'aria-current="page"' : ''}>${t}${k !== role && k !== 'sales' && items.some((x) => k === 'crm' ? forCrm(x) : x.st === k) ? '<i title="Something is waiting"></i>' : ''}</button>`).join('');
  const note = bad ? `<p class="err" role="alert">${esc(bad)}</p>` : (said ? `<div class="undo" role="status"><span>${esc(said)}</span>${undo ? btn('undo', 'Undo', 'link') : ''}</div>` : '') + (skips.length ? `<ul class="skip"><li><b>Not added</b></li>${skips.slice(0, 6).map((x) => `<li>${esc(x)}</li>`).join('')}${skips.length > 6 ? `<li>and ${skips.length - 6} more</li>` : ''}</ul>` : '');
  const go = !web && moved && moved.st !== role && moved.st !== 'raised' ? `<div class="act"><button type="button" class="alt" data-a="role" data-v="crm">See it as the CRM team</button></div>` : !web && !queue.length ? `<div class="act"><button type="button" class="alt" data-a="role" data-v="crm">Back to the CRM team</button></div>` : '';
  const help = role === 'crm' && !form ? `<p class="help">Your Excel needs a column each for tower, stage and planned date. Amount and flats are optional. ${me.sample ? btn('try', 'Try a sample file', 'link') : ''}</p>` : '';
  const LIST = () => `<section class="list"><div class="lh"><h2>All stages</h2>${role === 'crm' && !form ? `<span class="two">${btn('add', 'Add a stage', 'link')}${pickFile('up')}</span>` : ''}</div>${[...items].sort(byNeed).map((x) => `<button type="button" class="row" data-a="open" data-v="${x.id}" ${x.id === open ? 'aria-current="true"' : ''}><i class="${mark(x)}"></i><b>${esc(x.m)}</b><span>${cr(x.amt)}</span><small ${x.alert || x.st === 'blocked' ? 'class="late"' : ''}>${status(x)}</small></button>`).join('')}${why}${help}</section>`;
  const todo = me.todo || [], people = todo.length && web ? `<div class="note"><b>Finish setting up</b><ul>${todo.map(([t, u]) => `<li><a href="${esc(u)}">${esc(t)}</a></li>`).join('')}</ul></div>` : '';
  const why = (me.why || []).length && web ? `<p class="why"><b>Why stages are late</b> ${me.why.map((x) => `${REASON[x.kind]} ${x.n}`).join(', ')}</p>` : '';
  $('panel').innerHTML = `<div class="top"><div class="logo">SiteYes</div>${web ? n ? `<button type="button" class="total" data-a="all">${sum ? `<b>${cr(sum)}</b> waiting, ` : ''}${n} stage${n > 1 ? 's' : ''}</button>` : '<span>Nothing is waiting</span>' : '<span>Telegram preview</span>'}</div>${people}${note}<div class="card">${form ? adder() : web ? i ? card(i) : `<h1>No stages yet</h1><p>Add the first floor you want ready for payment.</p>${role === 'crm' ? `<div class="act">${btn('add', 'Add a stage')}${pickFile('alt up')}</div>${help}` : ''}` : chat(queue.length && !told ? i : null)}</div>${go}${told && queue.length ? `<div class="act">${btn('more', 'Next one waiting', 'alt')}</div>` : ''}${web && items.length ? LIST() : ''}<p class="small" id="foot">${me.sample ? 'Sample project, names, amounts and photos. Nothing is sent to anyone.' : esc(me.workspace || '')}</p><p class="ends">${me.sample ? '<a href="/signup">Use SiteYes on your project</a><a href="/login">Log in</a>' : `${me.role === 'crm' ? '<a href="/people">People</a>' : ''}<a href="/account">Account</a>`}</p>`;
  if (typing && $('msg')) $('msg').value = typing; if (notes && $('cw') && was === open) $('cw').value = notes; drawn = open; if (logOpen && $('log')) $('log').open = true;
  if (i) tower(); else $('tower').innerHTML = ''; fresh = false;
};
// ---- server ----
const api = async (path, body) => {
  const file = body instanceof FormData, r = await fetch('/api/' + path, body === undefined ? {} : file ? { method: 'POST', headers: { 'X-SiteYes': '1' }, body } : { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-SiteYes': '1' }, body: JSON.stringify(body) });
  const d = await r.json().catch(() => ({})); if (!r.ok) throw Object.assign(new Error(d.error || 'That did not work. Please try again.'), { code: r.status, login: d.login }); return d;
};
const take = (d) => { ({ today: TODAY, items, chats, me } = d); if (!me.sample) role = me.role; };
const send = async (path, body, ok) => {
  if (busy) return false; busy = true; bad = ''; clearTimeout(timer); $('app').classList.add('busy');
  try { const before = body.stage || open; if (body instanceof FormData) body.append('as', role); const d = await api(path, body instanceof FormData ? body : { as: role, ...body }); take(d); busy = false; moved = items.find((x) => x.id === before) || null; undo = null; said = ''; skips = []; fresh = true; ask = ''; if (ok) ok(d); draw(); return true; }
  catch (e) { busy = false; if (e.code === 401) { location.reload(); return false; } bad = e.message; try { take(await api('state')); } catch {} draw(); return false; }
};
const still = matchMedia('(prefers-reduced-motion:reduce)');
const count = (v) => { cancelAnimationFrame(spin); if (still.matches || !v) return; const t0 = performance.now(), f = (t) => { const k = Math.min(1, (t - t0) / 800), e = $('sum'); if (!e) return; e.textContent = k < 1 ? cr(v * (.05 + .95 * (1 - (1 - k) ** 3))) : cr(v); if (k < 1) spin = requestAnimationFrame(f); }; spin = requestAnimationFrame(f); };
const next = (wait) => { clearTimeout(timer); const x = urgent(open); if (role !== 'crm' || !x) return; timer = setTimeout(() => { cancelAnimationFrame(spin); open = x.id; draw(); }, wait); };
const act = (action, data, text, back) => send('act', { stage: open, action, ...data }, () => { said = text; undo = back || null; });
const logged = (body, was = cur().plan) => send('call', body, () => { if ($('cw')) $('cw').value = ''; const c = cur(); undo = c.undo ? { call: true } : null; said = c.st === 'planned' && c.plan !== was ? `Call logged. Was ${fmt(was)}, now ${fmt(c.plan)}` : c.st === 'blocked' ? 'Call logged. Marked as blocked' : c.st === 'manager' ? 'Call logged. SiteYes waits 1 more day for a reply' : 'Call logged'; }).then(() => { scrollTo(0, 0); $('panel').scrollTop = 0; });
const undoCall = () => { const id = open; return send('call/undo', { stage: id }, () => { open = id; said = `Call note removed. Back to ${fmt(cur().plan)}`; }); };
const upload = (file) => { const b = new FormData(); if (file) b.append('file', file); else b.append('sample', '1');
  return send('upload', b, ({ upload: u }) => { const n = u.added, m = u.moved; said = [n && `${n} stage${n > 1 ? 's' : ''} added`, m && `${m} date${m > 1 ? 's' : ''} updated`].filter(Boolean).join(', ') || 'Nothing new in this file'; skips = u.skipped; undo = n || m ? { upload: true } : null; }).then(() => { scrollTo(0, 0); $('panel').scrollTop = 0; }); };
const DO = {
  raise: async () => { const id = open; if (await act('raise', {}, 'Marked as raised', { stage: id, action: 'unraise' })) { if (!me.told && !fbSkip) { fbOpen = id; draw(); } count(cur().amt); if (fbOpen !== id) next(2600); } },
  later: () => { skips = []; said = 'Kept on your list'; undo = null; draw(); next(0); },
  ask: async () => { if (await act('ask', {}, 'Project manager asked')) next(1600); },
  week: async () => { const i = cur(); if (await act('plan', { plan: add(i.plan < TODAY ? TODAY : i.plan, 7) }, 'Moved to next week', { stage: i.id, action: 'plan', plan: i.plan })) next(1600); },
  as: () => { role = cur().st; said = ''; moved = null; draw(); },
  photos: () => send('reply', { stage: open, text: $('msg')?.value.trim() || '', photos: 4 }),
  cert: () => send('reply', { stage: open, text: 'AC-0' + (40 + open % 50), cert: true }),
  call: () => { ask = 'call'; said = ''; draw(); $('cw').focus({ preventScroll: true }); }, back: () => { ask = 'back'; draw(); $('bw').focus({ preventScroll: true }); }, nocall: () => { ask = ''; if ($('cw')) $('cw').value = ''; draw(); },
  undo: () => { const u = undo; if (u.call) { undoCall(); return; } clearTimeout(timer); cancelAnimationFrame(spin); if (u.upload) { send('upload/undo', {}, (d) => { said = d.kept ? `Undone, except ${d.kept} already sent to the project manager` : 'Undone'; }); return; } open = u.stage; send('act', u, () => { said = 'Undone'; }); },
  try: () => upload(null),
  skipfb: () => { fbSkip = true; fbOpen = null; draw(); next(0); }, all: () => document.querySelector('.list')?.scrollIntoView({ behavior: still.matches ? 'auto' : 'smooth' }),
  shut: () => $('look').close(), prev: () => look(spot - 1), onward: () => look(spot + 1),
  more: () => { moved = null; draw(); },
  add: () => { form = true; said = ''; bad = ''; clearTimeout(timer); draw(); $('nt').focus({ preventScroll: true }); scrollTo(0, 0); $('panel').scrollTop = 0; }, cancel: () => { form = false; bad = ''; draw(); }
};
document.addEventListener('click', (e) => { const b = e.target.closest('[data-a]'); if (!b || busy) return; const { a, v } = b.dataset;
  if (a === 'open') { clearTimeout(timer); open = +v; said = bad = ask = ''; skips = []; undo = null; form = false; moved = null; draw(); if (innerWidth <= 860) scrollTo({ top: 0, behavior: 'smooth' }); else $('panel').scrollTop = 0; }
  else if (a === 'role') { clearTimeout(timer); role = v; said = bad = ask = ''; skips = []; undo = null; form = false; const w = moved && mine(moved) ? moved : urgent(); if (w) open = w.id; moved = null; draw(); scrollTo(0, 0); $('panel').scrollTop = 0; }
  else if (a === 'look') look(+v);
  else if (a.startsWith('tap-')) send('tap', { stage: open, what: a.slice(4) }).then(() => $('msg')?.focus({ preventScroll: true }));
  else { DO[a](); if (innerWidth <= 860 && ['raise', 'ask', 'week', 'later'].includes(a)) scrollTo({ top: 0, behavior: 'smooth' }); } });
document.addEventListener('change', (e) => { const id = e.target.id;
  if (id === 'file') { const f = e.target.files[0]; if (f && f.size > 5e6) { bad = 'This file is over 5 MB. Keep only the plan sheet and try again.'; draw(); } else if (f) upload(f); return; }
  if (id === 'pd' && e.target.value) { const i = cur(); act('plan', { plan: e.target.value }, 'Date changed', { stage: i.id, action: 'plan', plan: i.plan }); }
  else if (id === 'lk') act('lock', { locked: e.target.checked }, e.target.checked ? 'Date fixed' : 'Date not fixed');
  else if (id === 'cf') { const f = e.target.files[0]; if (f && f.size > 2e7) { bad = 'This recording is over 20 MB. Send the important part, or type it.'; draw(); } else if (f) { const b = new FormData(); b.append('file', f); b.append('stage', open); logged(b); } } });
document.addEventListener('submit', (e) => { e.preventDefault();
  if (e.target.id === 'say') { const t = $('msg').value.trim(); if (t) { $('msg').value = ''; send('reply', { stage: open, text: t }); } }
  if (e.target.id === 'call') { const t = $('cw').value.trim(); if (t) logged({ stage: open, text: t }); }
  if (e.target.id === 'fb') send('feedback', { text: $('ft').value.trim() }, () => { fbOpen = null; said = 'Thank you. That helps us'; }).then((ok) => ok && next(1600));
  if (e.target.id === 'back') act('send_back', { why: $('bw').value.trim() }, 'Sent back to the project manager');
  if (e.target.id === 'new') { const val = { tower: $('nt').value, name: $('ns').value, plan: $('nd').value, amount: +$('na').value || 0, flats: +$('nf').value || 0 }; send('stage', val, () => { form = false; said = 'Stage added'; open = Math.max(...items.map((i) => i.id)); scrollTo(0, 0); $('panel').scrollTop = 0; }).then((ok) => { if (!ok && $('nt')) { $('nt').value = val.tower; $('ns').value = val.name; $('nd').value = val.plan; $('na').value = val.amount || ''; $('nf').value = val.flats || ''; } }); } });
addEventListener('resize', () => cur() && tower());
document.addEventListener('keydown', (e) => { if (!$('look').open) return; if (e.key === 'ArrowRight') look(spot + 1); if (e.key === 'ArrowLeft') look(spot - 1); });
$('look').addEventListener('click', (e) => { if (e.target === $('look')) $('look').close(); });
const refresh = async () => { if (busy || document.hidden || form || ask || fbOpen || $('look').open || $('cw')?.value || ['INPUT', 'TEXTAREA'].includes(document.activeElement?.tagName) || timer && said) return; try { const d = await api('state'); if (JSON.stringify(d.items) !== JSON.stringify(items)) { take(d); draw(); } } catch {} };
(async () => { try { take(await api('state')); } catch (e) { try { if (e.login) { location.href = '/login'; return; } if (e.code !== 401) throw e; take(await api('sample', {})); } catch (x) { $('panel').innerHTML = `<div class="top"><div class="logo">SiteYes</div></div><p class="err" role="alert">${esc(x.message)}</p>`; return; } } draw(); setInterval(refresh, 20000); })();
