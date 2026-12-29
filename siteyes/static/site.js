{
const $ = (id) => document.getElementById(id);

// ---- isometric drawing ----
const S = 54, W = 6, D = 4, H = 1.9, T = .27, BASE = 545, START = 3, ADD = 4;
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
  return s + `<g transform="translate(${x} ${y})"><path d="M-46 6L-4 -5L10 3L-30 16Z" fill="#0b1f17" opacity=".2"/><path d="M-9 0V-24H-1V0ZM2 0V-24H10V0Z" fill="#0a2a1e"/><path d="M-13 -22V-46Q-13 -54 -4 -54H6Q14 -54 14 -46V-22Z" fill="#ff6b2c"/><path d="M-13 -38H14M-5 -54V-22M7 -54V-22" stroke="#fff4c9" stroke-width="3.4"/><circle cx="1" cy="-62" r="8" fill="#9a6240"/><path d="M-11 -65A12 11 0 0 1 12 -65H16V-61H-11Z" fill="#fff"/><path d="M14 -46L25 -36L20 -30L12 -36Z" fill="#e4571b"/><rect x="21" y="-43" width="8" height="13" rx="1.500" fill="#0a2a1e"/></g>`; };
const lattice = (x, y0, y1, w, n) => { const h = (y1 - y0) / n; let d = `M${x} ${y0}V${y1}M${x + w} ${y0}V${y1}`; for (let i = 0; i < n; i++) { const y = y0 + i * h; d += `M${x} ${y}H${x + w}M${i % 2 ? x : x + w} ${y}L${i % 2 ? x + w : x} ${y + h}`; } return d; };
let jib = 'M-70 34H745M-30 10H640'; for (let i = 0; i < 17; i++) jib += `M${-70 + i * 40} ${34}L${-50 + i * 40} 10L${-30 + i * 40} 34`;
const ground = poly('gd', [-3.2, -3, 0], [9.5, -3, 0], [9.5, 7, 0], [-3.2, 7, 0]) + poly('sh', [0, D, 0], [W, D, 0], [W - 2, 6.900, 0], [-3, 6.900, 0], [-3, 3, 0], [0, 0, 0]) + box(7.600, -1.500, 0, 1.300, 2.200, 1, 'hL', 'hR', 'slT') + [0, 1, 2].map((k) => box(6.900, 5.100 - k * .1, k * .22, 1.300, .9, .2, 'kL', 'kR', 'kR')).join('');
$('tower').innerHTML = `<style>.gd{fill:#d3d1c8}.yes .gd{fill:#1d5f46}.gd{transition:fill .7s}.hL{fill:#0f4a34}.hR{fill:#17694a}.kL{fill:#8e4526}.kR{fill:#b7603a}</style>
<path class="steel" d="${jib}M640 10L668 -40L745 34M668 -40L200 10"/><rect x="700" y="34" width="42" height="40" fill="#b9b7ae"/>
<g id="cam"><path class="steel" d="${lattice(650, -900, 560, 34, 40)}"/>${ground}${Array.from({ length: START + ADD }, (_, i) => `<g class="fl" id="f${i}">${floor(i)}<g id="d${i}">${i >= START - 1 ? deck(i + 1) : ''}</g></g>`).join('')}</g><path class="hook" id="hook"/>`;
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

// ---- each scroll adds a floor ----
const steps = [...document.querySelectorAll('.step')], still = matchMedia('(prefers-reduced-motion:reduce)');
let cur = -1, raf = 0;
const goal = () => { const h = steps[0].offsetHeight, y = -$('story').getBoundingClientRect().top; return Math.max(0, Math.min(ADD, y / h)); };
const ease = (t) => 1 - Math.pow(1 - t, 3);
const paint = (p) => {
  let hook = 'M385 34V96';
  for (let i = 0; i < ADD; i++) { const t = Math.max(0, Math.min(1, (p - i - .12) / .7)), e = ease(t), up = (1 - e) * -170, n = START + i, g = $('f' + n);
    g.setAttribute('transform', `translate(0 ${up.toFixed(1)})`); g.style.opacity = Math.min(1, t * 5); g.style.visibility = t ? 'visible' : 'hidden';
    $('d' + (n - 1)).style.opacity = 1 - Math.min(1, t * 6); }
  const lift = Math.max(0, p - .1) * H * S * .97; $('cam').setAttribute('transform', `translate(0 ${lift.toFixed(1)})`);
  const i = Math.floor(p - .12), t = p - .12 - i;
  if (i >= 0 && i < ADD && t < .72) { const e = ease(Math.min(1, t / .7)), dy = (1 - e) * -170 + lift, z = (START + i + 1) * H, q = [[0, 0], [W, 0], [W, D], [0, D]].map(([x, y]) => P(x, y, z).split(',').map(Number)), hy = Math.max(44, q[0][1] + dy - 40); hook = `M385 34V${hy}` + q.map(([x, y]) => `M385 ${hy}L${x} ${(y + dy).toFixed(1)}`).join(''); }
  $('hook').setAttribute('d', hook);
};
const tick = () => { raf = 0; const g = still.matches ? Math.round(goal()) : goal(); if (cur < 0 || still.matches) cur = g; else cur += (g - cur) * .16; if (Math.abs(g - cur) < .002) cur = g; paint(cur); if (cur !== g) raf = requestAnimationFrame(tick); };
const wake = () => { if (!raf) raf = requestAnimationFrame(tick); };
addEventListener('scroll', wake, { passive: true }); addEventListener('resize', wake); tick();

// ---- the yes ----
let timer = 0;
const count = (to, end) => { cancelAnimationFrame(timer); if (still.matches) { $('sum').textContent = end; return; } const t0 = performance.now(); const f = (t) => { const k = Math.min(1, (t - t0) / 900); $('sum').textContent = k < 1 ? `₹${(to * ease(k)).toFixed(1)} cr` : end; if (k < 1) timer = requestAnimationFrame(f); }; timer = requestAnimationFrame(f); };
const top = $('f' + (START + ADD - 1)), edge = $('edge').firstElementChild;
const set = (on) => {
  $('story').classList.toggle('yes', on); top.classList.toggle('wait', !on); top.classList.toggle('go', on); edge.style.transition = 'fill .7s'; edge.setAttribute('fill', on ? '#0f4a34' : 'var(--orange)');
  $('ask').textContent = on ? 'Raised for 18 flats' : 'Is the demand raised in your CRM?';
  $('say').textContent = on ? 'This stage is off your list. SiteYes moves on to the next one.' : 'Tower B, 7th floor slab. 18 flats are waiting on your yes.';
  $('go').hidden = on; $('more').hidden = !on; $('undo').hidden = !on; (on ? $('undo') : $('go')).focus({ preventScroll: true });
  if (on) count(1.9, '₹1.9 cr'); else { cancelAnimationFrame(timer); $('sum').textContent = '₹1.9 cr'; }
};
$('go').addEventListener('click', () => set(true)); $('undo').addEventListener('click', () => set(false));

// ---- the name, as wide as the page ----
const big = $('big'), word = [...'SiteYes'];
const lay = () => { big.innerHTML = '<text id="m" x="0" y="0" visibility="hidden"></text>'; const m = $('m'), w = word.map((c) => { m.textContent = c; return m.getComputedTextLength(); }), sum = w.reduce((a, b) => a + b, 0) - 12 * 6, k = 1400 / sum; let x = 20;
  big.setAttribute('viewBox', `0 0 1440 ${Math.round(222 * k)}`);
  big.innerHTML = word.map((c, i) => { const s = `<g transform="translate(${x.toFixed(1)} ${(218 * k).toFixed(1)}) scale(${k.toFixed(4)})"><text class="${i > 3 ? 'yes3' : ''}" style="animation-delay:${i * 70}ms">${c}</text></g>`; x += (w[i] - 12) * k; return s; }).join(''); };
lay(); document.fonts?.ready.then(lay);
const seen = new IntersectionObserver((e) => { if (e[0].isIntersecting) { big.classList.add('drop'); seen.disconnect(); } }, { threshold: .3 }); seen.observe(big);
}
