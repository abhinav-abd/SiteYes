'use strict';
const $ = (id) => document.getElementById(id), esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const ROLES = [['crm', 'CRM team'], ['engineer', 'Engineer'], ['architect', 'Architect'], ['vp', 'VP'], ['sales', 'Sales']], WHO = { engineer: 'engineer', architect: 'architect', vp: 'VP', crm: 'CRM team' };
let TODAY = '2026-01-01', items = [], chats = {}, me = {}, role = 'crm', open = null, undo = null, said = '', bad = '', ask = '', form = false, moved = null, timer = 0, spin = 0, fresh = false, busy = false, skips = [];
const add = (d, n) => { const x = new Date(d + 'T00:00Z'); x.setUTCDate(x.getUTCDate() + n); return x.toISOString().slice(0, 10); };
const fmt = (d) => d ? new Date(d.slice(0, 10) + 'T00:00Z').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' }) : '';
const days = (a, b) => { const n = Math.round((new Date(b.slice(0, 10)) - new Date(a.slice(0, 10))) / 864e5); return n + (n === 1 ? ' day' : ' days'); };
const cur = () => items.find((i) => i.id === open), late = (i) => i.due && i.due < TODAY && i.st !== 'raised', mine = (i) => role === 'crm' ? ['crm', 'draft', 'blocked'].includes(i.st) : i.st === role;
const cr = (n) => n ? (n >= .1 ? `₹${+n.toFixed(2)}${Number.isInteger(+n.toFixed(2)) ? '.0' : ''} cr` : `₹${+(n * 100).toFixed(1)} lakh`) : 'No amount';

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
const status = (i) => ({ crm: role === 'crm' ? 'Is the demand raised?' : 'With the CRM team', draft: role === 'crm' ? 'Ask the engineer?' : 'Not asked yet', planned: 'Asks on ' + fmt(i.askon), blocked: 'Blocked: ' + esc(i.why), raised: 'Raised ' + fmt(i.raised) }[i.st] || `With the ${WHO[i.st]}, ${late(i) ? days(i.due, TODAY) + ' late' : 'due ' + fmt(i.due)}`);
const mark = (i) => late(i) || i.st === 'blocked' ? 'l' : role === 'crm' && mine(i) ? 'n' : i.st === 'raised' ? 'd' : i.st === 'planned' ? 'p' : '';
const rows = (i) => { const at = ['engineer', 'architect', 'vp', 'crm', 'raised'].indexOf(i.st), w = (n, v, k) => `<div><dt>${n}</dt><dd ${at === k && late(i) ? 'class="late"' : ''}>${at > k ? v : at === k ? (late(i) ? days(i.due, TODAY) + ' late' : 'Due ' + fmt(i.due)) : 'Next'}</dd></div>`; return `<dl class="who">${w('Engineer', 'Finished ' + fmt(i.fin), 0)}${w('Architect', `Certified, ${i.certurl ? `<a href="${esc(i.certurl)}" target="_blank" rel="noopener">${esc(i.cert)}</a>` : esc(i.cert)}`, 1)}${w('VP', 'Approved ' + (i.ok && i.ok.slice(0, 10) === TODAY ? 'today' : fmt(i.ok)), 2)}</dl>`; };
const pics = (list, n = list.length) => n ? `<div class="pics">${list.slice(0, 8).map((u, k) => `<a href="${esc(u)}" target="_blank" rel="noopener"><img src="${esc(u)}" alt="Site photo ${k + 1}" loading="lazy"></a>`).join('')}</div>` : '';
const head = (i, t) => `<div><h1>${t || esc(i.m)}</h1></div><div><div class="sum" id="sum">${cr(i.amt)}</div><p class="flats">${t ? esc(i.m) + (i.flats ? ', ' + i.flats + ' flats' : '') : i.flats ? 'from ' + i.flats + ' flats' : 'Number of flats not given'}</p></div>`;
const NAMES = { ask: 'asked the engineer', finish: 'recorded the work as finished', certify: 'certified', approve: 'approved', send_back: 'sent it back', raise: 'raised the demand', unraise: 'undid the raise', delay: 'moved the date', block: 'marked it blocked', remind_me: 'brought it to the CRM team', plan: 'changed the planned date', lock: 'changed the date setting' };
const story = (i) => i.log.length ? `<details id="log"><summary>What happened so far</summary><ul class="log">${i.log.map((h) => `<li><b>${esc(h.who)}</b> ${esc(NAMES[h.action] || h.action)}${h.detail ? '. ' + esc(h.detail) : ''}<br><span>${fmt(h.at)}, ${esc(h.at.slice(11))}</span></li>`).join('')}</ul></details>` : '';
const card = (i) => {
  const crm = role === 'crm', warn = i.q ? `<p class="note"><b>Please check</b>${esc(i.q)}</p>` : '';
  if (i.st === 'raised') return head(i, i.flats ? `Raised for ${i.flats} flats` : 'Raised') + rows(i) + `<p>Finished to raised in ${days(i.fin, i.raised)}.</p>` + story(i);
  if (i.st === 'crm') return head(i) + warn + rows(i) + pics(i.photos) + (crm ? `<p class="q">Is the demand raised in your CRM?</p><div class="act">${btn('raise', 'Yes, it’s raised')}${btn('later', 'Not yet', 'alt')}</div>` : '') + story(i);
  if (i.st === 'draft') return head(i) + `<dl class="who"><div><dt>Planned finish</dt><dd>${fmt(i.plan)}</dd></div><div><dt>Engineer replies by</dt><dd>${fmt(add(TODAY, 2))}</dd></div></dl>` + (crm ? `<p class="q">Ask the engineer if it’s finished?</p><div class="act">${btn('ask', 'Yes, ask')}${btn('week', 'Next week', 'alt')}</div>` : '') + story(i);
  if (i.st === 'planned') return head(i) + (crm ? `<label class="date" for="pd">Planned finish<input id="pd" type="date" value="${i.plan}"></label><label class="lock"><input id="lk" type="checkbox" ${i.lock ? 'checked' : ''}>This date is fixed</label><p>${i.lock ? 'SiteYes will ask the engineer by itself on ' : 'SiteYes will check with you on '}${fmt(i.askon)}.</p><div class="act">${btn('ask', 'Ask now', 'alt')}</div>` : `<dl class="who"><div><dt>Planned finish</dt><dd>${fmt(i.plan)}</dd></div></dl>`) + story(i);
  if (i.st === 'blocked') return head(i) + `<p class="q late">Blocked: ${esc(i.why)}</p>` + (crm ? `<div class="act">${btn('ask', 'Ask the engineer again')}</div>` : '') + story(i);
  return head(i) + warn + rows(i) + pics(i.photos) + (crm && me.sample ? `<div class="act">${btn('as', `Open the ${WHO[i.st]}’s chat`, 'alt')}</div>` : '') + `<label class="lock"><input id="called" type="checkbox" ${i.called ? 'checked' : ''}>Someone had to call about this</label>` + story(i);
};
// ---- the sample chat, in place of Telegram ----
const chat = (i) => {
  const about = i || (moved && moved.st !== role ? moved : null), list = (chats[role] || []).filter((m) => about && m.stage === about.id).slice(-4), others = items.filter((x) => x.st === role && x !== i), talk = list.map((m) => m.mine ? `<div class="b me">${m.photos ? pics(me.pics) : ''}${m.text ? `<span>${esc(m.text)}</span>` : ''}</div>` : `<div class="b">${m.photos ? pics(me.pics) : ''}<span>${esc(m.text)}</span></div>`).join('');
  if (!i) return `<div class="chat">${talk || '<p>Nothing is waiting for you.</p>'}</div>`;
  const why = ask === 'back' || (chats[role + '_step'] === 'back');
  const quick = { engineer: btn('photos', 'Send 4 photos') + btn('tap-when', 'Not finished', 'alt') + btn('tap-why', 'Blocked', 'alt'), architect: why ? btn('say-Photos not clear', 'Photos not clear', 'alt') + btn('say-Work not complete', 'Work not complete', 'alt') : btn('cert', 'Send certificate') + btn('tap-back', 'Send back', 'alt'), vp: why ? btn('say-Photos not clear', 'Photos not clear', 'alt') + btn('say-Work not complete', 'Work not complete', 'alt') : btn('tap-yes', 'Yes, approve') + btn('tap-back', 'Send back', 'alt') }[role];
  const type = role === 'engineer' || why ? `<form class="say" id="say"><input id="msg" maxlength="500" autocomplete="off" aria-label="Your reply" placeholder="${role === 'engineer' ? 'Or type, like kal tak ho jayega' : 'Or type the reason'}"><button class="alt">Send</button></form>` : '';
  return `<div class="chat">${talk}</div><div class="replies">${quick}</div>${type}${others.length ? `<section class="list"><h2>Also waiting</h2>${others.map((x) => `<button type="button" class="row" data-a="open" data-v="${x.id}"><i></i><b>${esc(x.m)}</b><span>${cr(x.amt)}</span></button>`).join('')}</section>` : ''}`;
};
const pickFile = (c) => `<label class="${c}" for="file">Upload Excel<input id="file" type="file" accept=".xlsx,.csv"></label>`;
const adder = () => `<form class="fields" id="new"><h1>Add a stage</h1><div class="pair"><label for="nt">Tower<input id="nt" maxlength="40" required></label><label for="nd">Planned finish<input id="nd" type="date" required></label></div><label for="ns">Stage<input id="ns" maxlength="80" placeholder="7th floor slab" required></label><div class="pair"><label for="na">Amount in crore<input id="na" type="number" step="0.01" min="0" max="10000"></label><label for="nf">Flats<input id="nf" type="number" min="0" max="5000"></label></div><div class="act"><button class="main">Add stage</button>${btn('cancel', 'Cancel', 'alt')}</div></form>`;
const draw = () => {
  const web = role === 'crm' || role === 'sales', queue = items.filter((i) => i.st === role).sort((a, b) => a.due < b.due ? -1 : 1);
  const told = !web && moved && moved.st !== role;
  if (!web && !told && queue.length && !queue.some((i) => i.id === open)) open = queue[0].id;
  if (!cur()) open = (items.find(mine) || items[0])?.id ?? null;
  const i = cur(), n = items.filter(mine).length, typing = $('msg')?.value, logOpen = $('log')?.open;
  $('app').className = 'app ' + (busy ? 'busy ' : '') + (i && i.st === 'raised' && web ? 'done' : (web ? role === 'crm' && i && mine(i) : queue.length) ? 'need' : '');
  $('roles').hidden = !me.sample;
  $('roles').innerHTML = ROLES.map(([k, t]) => `<button type="button" data-a="role" data-v="${k}" ${k === role ? 'aria-current="page"' : ''}>${t}${k !== role && k !== 'sales' && items.some((x) => k === 'crm' ? ['crm', 'draft', 'blocked'].includes(x.st) : x.st === k) ? '<i title="Something is waiting"></i>' : ''}</button>`).join('');
  const note = bad ? `<p class="err" role="alert">${esc(bad)}</p>` : (said ? `<div class="undo" role="status"><span>${esc(said)}</span>${undo ? btn('undo', 'Undo', 'link') : ''}</div>` : '') + (skips.length ? `<ul class="skip"><li><b>Not added</b></li>${skips.slice(0, 6).map((x) => `<li>${esc(x)}</li>`).join('')}${skips.length > 6 ? `<li>and ${skips.length - 6} more</li>` : ''}</ul>` : '');
  const go = !web && moved && moved.st !== role && ['engineer', 'architect', 'vp', 'crm'].includes(moved.st) ? `<div class="act"><button type="button" class="alt" data-a="role" data-v="${moved.st}">See it as the ${WHO[moved.st]}</button></div>` : !web && !queue.length ? `<div class="act"><button type="button" class="alt" data-a="role" data-v="crm">Back to the CRM team</button></div>` : '';
  const order = ['crm', 'draft', 'blocked', 'vp', 'architect', 'engineer', 'planned', 'raised'];
  const help = role === 'crm' && !form ? `<p class="help">Your Excel needs a column each for tower, stage and planned date. Amount and flats are optional. ${me.sample ? btn('try', 'Try a sample file', 'link') : ''}</p>` : '';
  const list = `<section class="list"><div class="lh"><h2>All stages</h2>${role === 'crm' && !form ? `<span class="two">${btn('add', 'Add a stage', 'link')}${pickFile('up')}</span>` : ''}</div>${[...items].sort((a, b) => order.indexOf(a.st) - order.indexOf(b.st) || (a.plan < b.plan ? -1 : 1)).map((x) => `<button type="button" class="row" data-a="open" data-v="${x.id}" ${x.id === open ? 'aria-current="true"' : ''}><i class="${mark(x)}"></i><b>${esc(x.m)}</b><span>${cr(x.amt)}</span><small ${late(x) || x.st === 'blocked' ? 'class="late"' : ''}>${status(x)}</small></button>`).join('')}${help}</section>`;
  const names = { engineer: 'site engineer', architect: 'architect', vp: 'VP' }, gap = (me.missing || []).map((x) => names[x]);
  const people = role === 'crm' && gap.length ? `<p class="note"><b>Not on Telegram yet: ${gap.join(', ')}</b><a href="/people">Add them and send their links</a> so SiteYes can reach them.</p>` : '';
  $('panel').innerHTML = `<div class="top"><div class="logo">SiteYes</div><span>${role === 'crm' ? (n ? n + ' waiting for you' : 'Nothing is waiting') : role === 'sales' ? 'View only' : 'Telegram preview'}</span></div>${people}${note}<div class="card">${form ? adder() : web ? i ? card(i) : `<h1>No stages yet</h1><p>Add the first floor you want ready for payment.</p>${role === 'crm' ? `<div class="act">${btn('add', 'Add a stage')}${pickFile('alt up')}</div>${help}` : ''}` : chat(queue.length && !told ? i : null)}</div>${go}${told && queue.length ? `<div class="act">${btn('more', 'Next one waiting', 'alt')}</div>` : ''}${web && items.length ? list : ''}<p class="small" id="foot">${me.sample ? 'Sample project, names, amounts and photos. Nothing is sent to anyone.' : esc(me.workspace || '')}</p><p class="ends">${me.sample ? '<a href="/signup">Use SiteYes on your project</a><a href="/login">Log in</a>' : `${me.role === 'crm' ? '<a href="/people">People</a>' : ''}<a href="/account">Account</a>`}</p>`;
  if (typing && $('msg')) $('msg').value = typing; if (logOpen && $('log')) $('log').open = true;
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
const next = (wait) => { clearTimeout(timer); const x = items.find((i) => ['crm', 'draft'].includes(i.st) && i.id !== open); if (role !== 'crm' || !x) return; timer = setTimeout(() => { cancelAnimationFrame(spin); open = x.id; draw(); }, wait); };
const act = (action, data, text, back) => send('act', { stage: open, action, ...data }, () => { said = text; undo = back || null; });
const upload = (file) => { const b = new FormData(); if (file) b.append('file', file); else b.append('sample', '1');
  return send('upload', b, ({ upload: u }) => { const n = u.added, m = u.moved; said = [n && `${n} stage${n > 1 ? 's' : ''} added`, m && `${m} date${m > 1 ? 's' : ''} updated`].filter(Boolean).join(', ') || 'Nothing new in this file'; skips = u.skipped; undo = n || m ? { upload: true } : null; }).then(() => { scrollTo(0, 0); $('panel').scrollTop = 0; }); };
const DO = {
  raise: async () => { const id = open; if (await act('raise', {}, 'Marked as raised', { stage: id, action: 'unraise' })) { count(cur().amt); next(2600); } },
  later: () => { skips = []; said = 'Kept on your list'; undo = null; draw(); next(0); },
  ask: async () => { if (await act('ask', {}, 'Engineer asked')) next(1600); },
  week: async () => { const i = cur(); if (await act('plan', { plan: add(i.plan < TODAY ? TODAY : i.plan, 7) }, 'Moved to next week', { stage: i.id, action: 'plan', plan: i.plan })) next(1600); },
  as: () => { role = cur().st; said = ''; moved = null; draw(); },
  photos: () => send('reply', { stage: open, text: $('msg')?.value.trim() || 'ho gaya, kal cast hua', photos: 4 }),
  cert: () => send('reply', { stage: open, text: 'AC-0' + (40 + open % 50), cert: true }),
  undo: () => { const u = undo; clearTimeout(timer); cancelAnimationFrame(spin); if (u.upload) { send('upload/undo', {}, (d) => { said = d.kept ? `Undone, except ${d.kept} already sent to an engineer` : 'Undone'; }); return; } open = u.stage; send('act', u, () => { said = 'Undone'; }); },
  try: () => upload(null),
  more: () => { moved = null; draw(); },
  add: () => { form = true; said = ''; bad = ''; clearTimeout(timer); draw(); $('nt').focus({ preventScroll: true }); scrollTo(0, 0); $('panel').scrollTop = 0; }, cancel: () => { form = false; bad = ''; draw(); }
};
document.addEventListener('click', (e) => { const b = e.target.closest('[data-a]'); if (!b || busy) return; const { a, v } = b.dataset;
  if (a === 'open') { clearTimeout(timer); open = +v; said = bad = ''; skips = []; undo = null; form = false; moved = null; draw(); if (innerWidth <= 860) scrollTo({ top: 0, behavior: 'smooth' }); else $('panel').scrollTop = 0; }
  else if (a === 'role') { clearTimeout(timer); role = v; said = bad = ask = ''; skips = []; undo = null; form = false; const w = moved && mine(moved) ? moved : items.find(mine); if (w) open = w.id; moved = null; draw(); scrollTo(0, 0); $('panel').scrollTop = 0; }
  else if (a.startsWith('tap-')) send('tap', { stage: open, what: a.slice(4) }).then(() => $('msg')?.focus({ preventScroll: true }));
  else if (a.startsWith('say-')) send('reply', { stage: open, text: a.slice(4) });
  else { DO[a](); if (innerWidth <= 860 && ['raise', 'ask', 'week', 'later'].includes(a)) scrollTo({ top: 0, behavior: 'smooth' }); } });
document.addEventListener('change', (e) => { const id = e.target.id;
  if (id === 'file') { const f = e.target.files[0]; if (f && f.size > 5e6) { bad = 'This file is over 5 MB. Keep only the plan sheet and try again.'; draw(); } else if (f) upload(f); return; }
  if (id === 'pd' && e.target.value) { const i = cur(); act('plan', { plan: e.target.value }, 'Date changed', { stage: i.id, action: 'plan', plan: i.plan }); }
  else if (id === 'lk') act('lock', { locked: e.target.checked }, e.target.checked ? 'Date fixed' : 'Date not fixed');
  else if (id === 'called') send('called', { stage: open, called: e.target.checked }); });
document.addEventListener('submit', (e) => { e.preventDefault();
  if (e.target.id === 'say') { const t = $('msg').value.trim(); if (t) { $('msg').value = ''; send('reply', { stage: open, text: t }); } }
  if (e.target.id === 'new') { const val = { tower: $('nt').value, name: $('ns').value, plan: $('nd').value, amount: +$('na').value || 0, flats: +$('nf').value || 0 }; send('stage', val, () => { form = false; said = 'Stage added'; open = Math.max(...items.map((i) => i.id)); scrollTo(0, 0); $('panel').scrollTop = 0; }).then((ok) => { if (!ok && $('nt')) { $('nt').value = val.tower; $('ns').value = val.name; $('nd').value = val.plan; $('na').value = val.amount || ''; $('nf').value = val.flats || ''; } }); } });
addEventListener('resize', () => cur() && tower());
const refresh = async () => { if (busy || document.hidden || form || document.activeElement?.tagName === 'INPUT' || timer && said) return; try { const d = await api('state'); if (JSON.stringify(d.items) !== JSON.stringify(items)) { take(d); draw(); } } catch {} };
(async () => { try { take(await api('state')); } catch (e) { try { if (e.login) { location.href = '/login'; return; } if (e.code !== 401) throw e; take(await api('sample', {})); } catch (x) { $('panel').innerHTML = `<div class="top"><div class="logo">SiteYes</div></div><p class="err" role="alert">${esc(x.message)}</p>`; return; } } draw(); setInterval(refresh, 20000); })();
