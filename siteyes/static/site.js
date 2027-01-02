{
const $ = (id) => document.getElementById(id);

// ---- isometric drawing ----
const S = 54, W = 6, D = 4, H = 1.9, T = .27, BASE = 545, START = 3, ADD = 1;
const P = (x, y, z) => [(385 + (x - y) * .866 * S).toFixed(1), (BASE + (x + y) * .5 * S - z * S).toFixed(1)].join();
const poly = (c, ...p) => `<polygon class="${c}" points="${p.map((q) => P(...q)).join(' ')}"/>`;
const L = (c, x0, x1, z0, z1, y = D) => poly(c, [x0, y, z0], [x1, y, z0], [x1, y, z1], [x0, y, z1]);
const R = (c, y0, y1, z0, z1, x = W) => poly(c, [x, y0, z0], [x, y1, z0], [x, y1, z1], [x, y0, z1]);
const box = (x, y, z, a, b, h, l, r, t) => L(l, x, x + a, z, z + h, y + b) + R(r, y, y + b, z, z + h, x + a) + poly(t, [x, y, z + h], [x + a, y, z + h], [x + a, y + b, z + h], [x, y + b, z + h]);
const line = (c, a, b) => `<path class="${c}" d="M${P(...a)}L${P(...b)}"/>`;
const floor = (i) => {
  const z = i * H, h = H - T, done = i < START + 1; let s = L('inL', 0, W, z, z + h) + R('inR', 0, D, z, z + h);
  for (let k = 0; k < 4; k++) { const a = k * 1.5 + .2, b = a + 1.2;
    if (done) s += L('bL', a, b, z, z + h) + L('inL', a + .24, b - .24, z + .5, z + 1.3) + L('gl', a + .29, b - .29, z + .5, z + 1.24) + L('slL', a + .16, b - .16, z + .42, z + .5);
    else s += L('bL', a, b, z, z + (k % 2 ? .5 : .28)) + line('rail', [a + .4, D, z + .3], [a + .4, D, z + h]) + line('rail', [a + .8, D, z + .3], [a + .8, D, z + h]); }
  for (let k = 0; k < 3; k++) { const a = k * 1.333 + .2, b = a + 1.03;
    if (done) s += R('bR', a, b, z, z + h) + R('inR', a + .2, b - .2, z + (k === 1 ? 0 : .5), z + 1.3) + R('gr', a + .25, b - .25, z + (k === 1 ? .04 : .5), z + 1.24);
    else s += R('bR', a, b, z, z + (k % 2 ? .28 : .5)) + line('rail', [W, a + .5, z + .3], [W, a + .5, z + h]); }
  for (let k = 0; k < 5; k++) { const a = Math.min(k * 1.5, W - .26); s += L('wL', a, a + .26, z, z + h); }
  for (let k = 0; k < 4; k++) { const a = Math.min(k * 1.333, D - .26); s += R('wR', a, a + .26, z, z + h); }
  s += L('sh', 0, W, z + h - .26, z + h) + R('sh', 0, D, z + h - .14, z + h);
  if (done) s += box(W, 1.42, z, .75, 1.2, .12, 'slL', 'slR', 'slT') + R('sh', 1.42, 2.62, z - .3, z, W) + [0, 1, 2, 3, 4].map((n) => line('rail', [W + .72, 1.45 + n * .28, z + .12], [W + .72, 1.45 + n * .28, z + .7])).join('') + line('rail', [W + .72, 1.42, z + .7], [W + .72, 2.62, z + .7]) + line('rail', [W, 2.6, z + .7], [W + .72, 2.6, z + .7]);
  return s + box(-.14, -.14, z + h, W + .28, D + .28, T, 'slL', 'slR', 'slT');
};
const deck = (n) => { const z = n * H; let s = poly('sh', [.9, 1, z], [2.7, 1, z], [2.7, 1.9, z], [.9, 1.9, z]) + box(1.1, .8, z, 1.6, .8, .22, 'bL', 'bR', 'slL');
  for (const [x, y] of [[.3, .3], [2.9, .3], [5.6, .3], [.3, 3.6], [2.9, 3.6], [5.6, 3.6], [5.6, 2]]) for (const [a, b] of [[0, 0], [.17, 0], [0, .17], [.17, .17]]) s += line('bar', [x + a, y + b, z], [x + a, y + b, z + .72]);
  const [x, y] = P(4.1, 2.1, z).split(',').map(Number); // engineer
  return s + `<g transform="translate(${x} ${y})"><path d="M-46 6L-4 -5L10 3L-30 16Z" fill="#0b1f17" opacity=".2"/><path d="M-9 0V-24H-1V0ZM2 0V-24H10V0Z" fill="#0a2a1e"/><path d="M-13 -22V-46Q-13 -54 -4 -54H6Q14 -54 14 -46V-22Z" fill="#ff6b2c"/><path d="M-13 -38H14M-5 -54V-22M7 -54V-22" stroke="#fff4c9" stroke-width="3.4"/><circle cx="1" cy="-62" r="8" fill="#9a6240"/><path d="M-12 -65A13 13 0 0 1 13 -65H18V-60H-12Z" fill="#ffc52e" stroke="#0a2a1e" stroke-width="1.500"/><path d="M14 -46L25 -36L20 -30L12 -36Z" fill="#e4571b"/><rect x="21" y="-43" width="8" height="13" rx="1.500" fill="#0a2a1e"/></g>`; };
const lattice = (x, y0, y1, w, n) => { const h = (y1 - y0) / n; let d = `M${x} ${y0}V${y1}M${x + w} ${y0}V${y1}`; for (let i = 0; i < n; i++) { const y = y0 + i * h; d += `M${x} ${y}H${x + w}M${i % 2 ? x : x + w} ${y}L${i % 2 ? x + w : x} ${y + h}`; } return d; };
let jib = 'M-70 34H745M-30 10H640'; for (let i = 0; i < 17; i++) jib += `M${-70 + i * 40} ${34}L${-50 + i * 40} 10L${-30 + i * 40} 34`;
const ground = poly('gd', [-4.6, -3, 0], [9.5, -3, 0], [9.5, 7, 0], [-4.6, 7, 0]) + poly('sh', [0, D, 0], [W, D, 0], [W - 2, 6.900, 0], [-3, 6.900, 0], [-3, 3, 0], [0, 0, 0]) + box(7.600, -1.500, 0, 1.300, 2.200, 1, 'hL', 'hR', 'slT') + [0, 1, 2].map((k) => box(6.900, 5.100 - k * .1, k * .22, 1.300, .9, .2, 'kL', 'kR', 'kR')).join('');
// the CRM team's small office at the foot of the tower. Its front is open, so she can be seen at her desk
const office = () => {
  const a = -3.9, b = -.5, y = 1.7, d = 1.9, h = 2.5, at = (x, z) => P(x, y + d, z).split(',').map(Number), [sx, sy] = at(a + .42, 1.98), [px, py] = at(a + 1.9, .22);
  return poly('sh', [a - .5, y + d, 0], [b, y + d, 0], [b - .4, y + d + .7, 0], [a - .9, y + d + .7, 0]) + L('oL', a, b, 0, h, y + d) + R('oR', y, y + d, 0, h, b) + L('oI', a + .2, b - .2, .1, 1.85, y + d) + L('oW', a + .38, a + .95, 1, 1.6, y + d)
    + ''
    + `<g transform="translate(${px} ${py}) scale(1.150)"><path d="M-21 -2V-31Q-20 -43 -8 -44H8Q20 -43 21 -31V-2Z" fill="#2f7fb8"/><path d="M-5 -49H5V-41L0 -36L-5 -41Z" fill="#8a5636"/><circle cy="-57" r="11.500" fill="#9a6240"/><path d="M-12.500 -50Q-16 -71 0 -71.500Q16 -71 12.500 -50Q11 -61 3 -64Q-8 -62 -12.500 -50Z" fill="#1d1512"/><circle cx="-3" cy="-73" r="5.500" fill="#1d1512"/></g>`
    + L('oD', a + .6, b - .35, .1, .62, y + d) + poly('oT', [a + .6, y + d - .3, .62], [b - .35, y + d - .3, .62], [b - .35, y + d, .62], [a + .6, y + d, .62])
    + `<path d="M${px + 16} ${py - 8}l24 14v-19l-24 -14z" fill="#dfe6e2" stroke="#0a2a1e" stroke-width="2"/>`
    + `<text transform="matrix(.866 .5 0 1 ${sx} ${sy})" class="oN">CRM team</text>`
    + box(a - .12, y - .12, h, b - a + .24, d + .24, .14, 'slL', 'slR', 'slT') + line('bar2', [-2.2, 2.65, h + .14], [-2.2, 2.65, h + .75]);
};
const from = P(-2.2, 2.65, 3.25).split(',').map(Number), [mx, my] = P(4.1, 2.1, (START + ADD) * H).split(',').map(Number);      // her antenna, and where he stands
$('tower').innerHTML = `<style>.oL{fill:#0f4a34}.oR{fill:#17694a}.oI{fill:#fff0c9}.oW{fill:#ffd98a}.oG{fill:#8fb0b5}.oD{fill:#b7603a}.oT{fill:#d9825a}.oN{font:800 27px Archivo,sans-serif;fill:#fff}.bar2{stroke:#0a2a1e;stroke-width:4}.link{fill:none;stroke:#0a2a1e;stroke-width:4;stroke-dasharray:3 11;stroke-linecap:round}.rs{font:800 22px Archivo,sans-serif;text-anchor:middle;fill:#0f4a34}.say text{font:750 31px Archivo,sans-serif;text-anchor:middle}.gd{fill:#d3d1c8}.yes .gd{fill:#1d5f46}.gd{transition:fill .7s}.hL{fill:#0f4a34}.hR{fill:#17694a}.kL{fill:#8e4526}.kR{fill:#b7603a}</style>
<path class="steel" d="${jib}M640 10L668 -40L745 34M668 -40L200 10"/><rect x="700" y="34" width="42" height="40" fill="#b9b7ae"/>
<g id="cam"><path class="steel" d="${lattice(650, -900, 560, 34, 40)}"/>${ground}${office()}${Array.from({ length: START + ADD }, (_, i) => `<g class="fl" id="f${i}">${floor(i)}<g id="d${i}">${i >= START - 1 ? deck(i + 1) : ''}</g></g>`).join('')}</g><path class="hook" id="hook"/>
<path class="link" id="link"/><circle id="dot" r="8" fill="#0a2a1e"/>
<g class="say" id="up" opacity="0"><rect x="-84" y="-29" width="168" height="54" rx="27" fill="#fff" stroke="#0a2a1e" stroke-width="3"/><text y="9" fill="#0b1f17">Finished?</text></g>
<g class="say" id="down" opacity="0"><rect x="-62" y="-29" width="124" height="54" rx="27" fill="#0f4a34"/><path d="M-42 -3l9 9 16 -17" fill="none" stroke="#8ff0b8" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/><text x="19" y="9" fill="#fff">Yes</text></g>
${[0, 1, 2, 3, 4, 5, 6].map((k) => `<g id="n${k}" opacity="0">${k === 2 || k === 5 ? '<rect x="-40" y="-20" width="80" height="40" rx="3" fill="#fff" stroke="#0a2a1e" stroke-width="2.500"/><path d="M-32 -8H8M-32 3H-4M8 11q6 -9 11 -1t12 -3" fill="none" stroke="#2f7fb8" stroke-width="3" stroke-linecap="round"/>' : '<rect x="-36" y="-19" width="72" height="38" rx="3" fill="#8fdcae" stroke="#0a2a1e" stroke-width="2.500"/><circle r="13" fill="#d8f7e3"/><text y="8" class="rs">₹</text>'}</g>`).join('')}
<g class="say" id="raised" opacity="0"><rect x="-122" y="-29" width="244" height="54" rx="27" fill="#fff" stroke="#0a2a1e" stroke-width="3"/><text y="9" fill="#0b1f17">Demand raised</text></g>
<g class="say" id="paid" opacity="0"><rect x="-134" y="-29" width="268" height="54" rx="27" fill="#0f4a34" stroke="#fff" stroke-width="3"/><text y="9" fill="#fff">₹1.9 cr credited</text></g>`;
$('f' + (START + ADD - 1)).classList.add('wait');

// ---- far city ----
const bars = (seed, y, lo, hi) => { let x = -20, r = seed, s = ''; const n = () => (r = (r * 16807) % 2147483647) / 2147483647; while (x < 1460) { const w = 50 + n() * 80, h = lo + n() * (hi - lo); s += `M${x | 0} 900V${(y - h) | 0}h${w | 0}V900Z`; x += w + n() * 22; } return `<path d="${s}"/>`; };
$('c1').innerHTML = bars(71, 760, 60, 330); $('c2').innerHTML = bars(19, 900, 40, 190);

// ---- small site photos ----
const sky = '<rect width="60" height="50" fill="#bcd3d4"/>';
$('pics').innerHTML = [
  sky + '<path d="M0 32L30 20 60 32V50H0Z" fill="#c4c2b8"/><path d="M12 32V20M15 33V21M44 32V20M47 33V21M29 27V15M32 27V15" stroke="#7c3a1f" stroke-width="1.6"/>',
  '<rect width="60" height="50" fill="#c4c2b8"/><path d="M18 46V6M25 48V8M32 48V8M39 46V6M16 16H41M16 25H41M16 34H41" stroke="#7c3a1f" stroke-width="2.4"/>',
  '<rect width="60" height="50" fill="#5d5a50"/><path d="M0 0H60L48 14H12Z" fill="#a8703c"/><path d="M0 50L16 34H44L60 50Z" fill="#a9a79f"/><path d="M10 46V6M22 38V13M38 38V13M50 46V6" stroke="#ffb03a" stroke-width="2.6"/>',
  sky + '<path d="M14 14L32 8V50H14Z" fill="#8d8b83"/><path d="M32 8L48 15V50H32Z" fill="#d3d1c8"/><path d="M14 22L32 17 48 23M14 31L32 27 48 32M14 40L32 38 48 41" stroke="#43534b" stroke-width="2.4" fill="none"/>'
].map((x, i) => `<svg viewBox="0 0 60 50" role="img" aria-label="${['Slab from above', 'Column steel', 'Supports below', 'Tower from outside'][i]}">${x}</svg>`).join('');

// ---- "How it works" and "Questions" open on top of the page, so the page itself never scrolls ----
// The story plays like a real chat on two screens: what the CRM team sees, and the project manager's phone.
// Without this script, or with reduced motion, it is all there at once.
const calm = matchMedia('(prefers-reduced-motion:reduce)').matches, how = $('how'), dots = document.createElement('p'); let timer = 0;
const lines = [...how.querySelectorAll('[data-n]')].sort((a, b) => a.dataset.n - b.dataset.n), pane = (x) => x.closest('.pane').id.slice(1);
dots.innerHTML = '<i></i><i></i><i></i>'; dots.className = 'dots'; dots.setAttribute('aria-hidden', 'true');
const look = (who) => { for (const w of ['crm', 'pm']) { $('p' + w).hidden = w !== who; $('w' + w).classList.toggle('on', w === who); $('w' + w).setAttribute('aria-pressed', w === who); } };
const end = (x) => { x.scrollTop = x.scrollHeight; };
const field = (text) => { $('box').textContent = text || 'Message'; $('box').classList.toggle('on', !!text); };
const say = (x) => { x.hidden = false; if (x.dataset.now) $('now').textContent = x.dataset.now; end(x.parentElement); };
const stop = () => { clearTimeout(timer); dots.remove(); field(''); $('doing').textContent = 'bot'; $('doing').className = ''; };
const finish = () => { stop(); for (const x of lines) say(x); $('again').textContent = 'Play again'; };
const play = () => {
  if (calm) { finish(); look('pm'); return; }
  stop(); lines.forEach((x) => { x.hidden = true; }); how.classList.add('play'); $('again').textContent = 'Show all'; $('now').textContent = lines[0].dataset.now; look('crm');
  const wait = (ms, go) => { timer = setTimeout(go, ms); };
  const next = (n) => {
    if (n === lines.length) return wait(1500, finish);
    const x = lines[n], who = pane(x), moved = n && pane(lines[n - 1]) !== who, show = () => { stop(); say(x); next(n + 1); };
    if (moved) return wait(1900, () => { look(who); end(x.parentElement); if (x.dataset.now) $('now').textContent = x.dataset.now; wait(500, () => turn(x, show)); });      // time to read, then the other screen
    wait(n ? 700 : 300, () => turn(x, show));
  };
  const turn = (x, show) => {
    if (x.matches('.card,time')) return wait(x.matches('.card') ? 300 : 900, show);
    if (!x.matches('.me')) { x.before(dots); $('doing').textContent = 'typing…'; $('doing').className = 'busy'; end(x.parentElement); return wait(900, show); }
    const text = x.dataset.box || x.firstChild.textContent; let k = 0;      // he types it in the message box, then sends it
    const key = () => { field(text.slice(0, ++k)); wait(k < text.length ? 45 : 450, k < text.length ? key : show); }; key();
  };
  next(0);
};
$('wcrm').onclick = () => { finish(); look('crm'); $('now').textContent = 'What your CRM team sees'; };
$('wpm').onclick = () => { finish(); look('pm'); $('now').textContent = 'What your project manager sees'; };
look('crm');
$('again').onclick = () => $('again').textContent === 'Show all' ? finish() : play();
document.querySelectorAll('.more a[href^="#"]').forEach((a) => a.addEventListener('click', (e) => { e.preventDefault(); $(a.hash.slice(1)).showModal(); if (a.hash === '#how') play(); }));
document.querySelectorAll('dialog').forEach((d) => d.addEventListener('click', (e) => { if (e.target === d || e.target.closest('.x')) { e.preventDefault(); d.close(); } }));
$('how').addEventListener('close', stop);

// ---- a floor hangs from the crane, and is lowered into place once ----
const HANG = 92, ease = (t) => t * t * (3 - 2 * t);
const corners = [[0, 0], [W, 0], [W, D], [0, D]].map(([a, b]) => P(a, b, (START + 1) * H).split(',').map(Number)), lift = H * S * .97, under = $('d' + (START - 1));
$('cam').setAttribute('transform', `translate(0 ${lift.toFixed(1)})`);
const paint = (t) => {
  const up = (1 - ease(t)) * -HANG, dy = up + lift, y = Math.max(44, corners[0][1] + dy - 40);
  $('f' + START).setAttribute('transform', `translate(0 ${up.toFixed(1)})`); under.style.opacity = 1 - Math.max(0, Math.min(1, t * 2.5 - 1));
  $('hook').setAttribute('d', `M385 34V${y.toFixed(1)}` + (t < 1 ? corners.map(([a, b]) => `M385 ${y.toFixed(1)}L${a} ${(b + dy).toFixed(1)}`).join('') : ''));
};
// the line from her office to him, and a message on its way. It follows him while his floor moves
const wire = $('link'), still = matchMedia('(prefers-reduced-motion:reduce)').matches, smooth = (a, b, t) => ease(Math.max(0, Math.min(1, (t - a) / (b - a))));
const string = (t) => { const y = my + lift - 66 + (1 - ease(t)) * -HANG; wire.setAttribute('d', `M${from[0]} ${from[1] + lift}C${from[0] - 90} ${from[1] + lift - 170} ${from[0]} ${y - 190} ${mx - 20} ${y}`); $('dot').setAttribute('cx', from[0]); $('dot').setAttribute('cy', from[1] + lift); };
const fly = (id, k, show) => { const p = wire.getPointAtLength(wire.getTotalLength() * k); $(id).setAttribute('transform', `translate(${p.x.toFixed(1)} ${p.y.toFixed(1)})`); $(id).setAttribute('opacity', show); };
// one round, in seconds: the floor comes down, she asks, he says yes, she raises the demand, the buyers' money arrives, and the crane lifts the next floor
const ROUND = 15.5, desk = [from[0] - 30, from[1] + lift - 44];
const pop = (id, a, b, t) => { const k = smooth(a, a + .35, t); $(id).setAttribute('transform', `translate(${desk[0]} ${desk[1] + (1 - k) * 26}) scale(${(.8 + .2 * k).toFixed(3)})`); $(id).setAttribute('opacity', k - smooth(b - .3, b, t)); };
const note = (k, t) => { const g = smooth(0, 1.6, t - 9.9 - k * .2), side = [-70, 44, -14, 84, -52, 20, -30][k]; $('n' + k).setAttribute('transform', `translate(${(desk[0] + side * (1 - g * .6) + Math.sin(g * 7 + k) * 10).toFixed(1)} ${(desk[1] - 250 + g * 300).toFixed(1)}) rotate(${(Math.sin(g * 5 + k * 2) * 24).toFixed(1)}) scale(1.25)`); $('n' + k).setAttribute('opacity', g <= 0 ? 0 : Math.min(1, g * 6) * (1 - smooth(.86, 1, g))); };
const frame = (t) => {
  const down = t < 13.3 ? smooth(.4, 2.8, t) : 1 - smooth(13.3, 15.3, t); paint(down); string(down);
  fly('up', .12 + .55 * smooth(3.1, 4.7, t), smooth(2.9, 3.2, t) - smooth(5.6, 5.9, t));
  fly('down', .67 - .55 * smooth(6.3, 7.9, t), smooth(6, 6.3, t) - smooth(8, 8.3, t));
  pop('raised', 8.2, 10.4, t); for (let k = 0; k < 7; k++) note(k, t); pop('paid', 11.3, 13.3, t);
};
if (still) { paint(1); string(1); fly('down', .5, 1); }
else {
  let t = 0, last = 0, held = false; frame(0);
  const go = (now) => { const open = document.querySelector('dialog[open]'); if (last && !open && !held) { t = (t + Math.min(.1, (now - last) / 1000)) % ROUND; frame(t); } last = now; requestAnimationFrame(go); };
  $('tower').addEventListener('click', () => { held = !held; });      // tap the picture to stop or start it
  requestAnimationFrame(go);
}
}
