'use strict';
// The phone box takes digits only, and for +91 never more than 10. The server checks everything again.
document.querySelectorAll('.tel').forEach((box) => {
  const [code, num] = box.querySelectorAll('input');
  const say = (t) => num.setCustomValidity(t);
  const fix = () => {
    const c = code.value.replace(/\D/g, '').replace(/^0+/, '').slice(0, 4), raw = num.value.trim();
    code.value = c || code.value.includes('+') ? '+' + c : '';
    let d = raw.replace(/\D/g, '');
    if (raw.startsWith('+') && d.length < (c || '91').length && (c || '91').startsWith(d)) { num.value = '+' + d; return say('Type the number.'); }      // still typing the code here
    if (raw.startsWith('+') && !d.startsWith(c || '91')) { num.value = ''; return say('Put the country code in the first box, then the number here.'); }     // a number pasted from another country
    if (raw.startsWith('+')) d = d.slice((c || '91').length);
    if (c === '91') {
      if (d.length > 11 && d.startsWith('91')) d = d.slice(2);      // pasted with its country code
      d = d.replace(/^0+/, '').slice(0, 10);
      say(!d ? '' : d.length < 10 ? `This number has ${d.length} digits. It needs 10.` : /^[6-9]/.test(d) ? '' : 'An Indian mobile number starts with 6, 7, 8 or 9.');
    } else {
      d = d.slice(0, 15 - c.length);
      say(!c ? 'Type the country code, like +971.' : d && d.length < 6 ? 'This number is too short.' : '');
    }
    if (num.value !== d) num.value = d;
  };
  num.removeAttribute('maxlength');
  code.addEventListener('input', fix); num.addEventListener('input', fix);
  code.addEventListener('blur', () => { if (!code.value.replace(/\D/g, '')) code.value = '+91'; fix(); });
  if (num.value) fix();
});
// only a project manager has a tower and a phone here
const role = document.getElementById('role');
if (role) {
  const show = () => document.querySelectorAll('[data-pm]').forEach((x) => { x.hidden = role.value !== 'manager'; if (x.hidden) x.querySelectorAll('#tower,#phone').forEach((i) => { i.value = ''; i.setCustomValidity(''); }); });
  role.addEventListener('change', show); show();
}
