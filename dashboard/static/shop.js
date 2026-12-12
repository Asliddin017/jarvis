'use strict';
// The shop's phone page. The channel is described in dashboard/shop_phone.py:
// the pairing code and the keys stay in this phone, every message is sealed.
// Text from outside is only ever put on the page with textContent.

const $ = id => document.getElementById(id);
const C = CryptoJS;
const sleep = ms => new Promise(r => setTimeout(r, ms));
const money = n => String(n).replace(/\B(?=(\d{3})+$)/g, ' ');

// ── The sealed channel ──────────────────────────────────────────────────────

const mac = (key, text) => C.HmacSHA256(text, key);

function makeKeys(root) {
  const k = {};
  for (const d of ['req', 'res']) for (const u of ['enc', 'mac']) k[d + u] = mac(root, `${d}-${u}`);
  const ctr = iv => ({ iv, mode: C.mode.CTR, padding: C.pad.NoPadding });
  return {
    seal(who, n, obj) {
      const iv = C.lib.WordArray.random(16);
      const ct = C.AES.encrypt(C.enc.Utf8.parse(JSON.stringify(obj)), k.reqenc, ctr(iv)).ciphertext;
      const body = C.enc.Base64.stringify(iv) + '.' + C.enc.Base64.stringify(ct);
      return body + '.' + C.enc.Base64.stringify(mac(k.reqmac, `req|${who}|${n}|${body}`));
    },
    open(who, n, box) {
      const cut = box.lastIndexOf('.'), body = box.slice(0, cut);
      if (C.enc.Base64.stringify(mac(k.resmac, `res|${who}|${n}|${body}`)) !== box.slice(cut + 1))
        throw new Error('seal');
      const [iv, ct] = body.split('.').map(x => C.enc.Base64.parse(x));
      return JSON.parse(C.AES.decrypt({ ciphertext: ct }, k.resenc, ctr(iv)).toString(C.enc.Utf8));
    },
  };
}

class Unpaired extends Error {}
let session = null, keys = null, lastN = 0;

// Every number is used once, also when two tabs share the session.
function nextN() {
  lastN = Math.max(lastN + 1, Date.now() * 1000 + Math.floor(Math.random() * 1000));
  return lastN;
}

async function post(url, who, k, obj) {
  const n = nextN();
  const ctl = new AbortController(), t = setTimeout(() => ctl.abort(), 30000);
  try {
    const r = await fetch(url, { method: 'POST', signal: ctl.signal, cache: 'no-store',
                                 body: JSON.stringify({ id: who, n, box: k.seal(who, n, obj) }) });
    if (r.status === 401) throw new Unpaired();
    if (!r.ok) throw new Error('http ' + r.status);
    return k.open(who, n, (await r.json()).box);
  } finally { clearTimeout(t); }
}

async function call(what, more = {}) {
  if (!session) throw new Unpaired();
  return post('/call', session.sid, keys, { do: what, ...more });
}

async function pair(typed) {
  const code = typed.toUpperCase().replace(/[^A-HJKMNP-Z2-9]/g, '');
  const root = mac(C.enc.Utf8.parse('jarvis-shop-phone-1'), code);
  const who = mac(root, 'id').toString().slice(0, 32);
  const rnd = C.lib.WordArray.random(32).toString();
  const a = await post('/pair', who, makeKeys(root), { rnd });
  use({ sid: a.sid, root: mac(root, `session|${rnd}|${a.rnd}`).toString() });
  try { localStorage.setItem('jarvis_shop', JSON.stringify(session)); } catch (_) {}
}

function use(s) { session = s; keys = makeKeys(C.enc.Hex.parse(s.root)); }

// ── Small helpers for drawing ───────────────────────────────────────────────

function el(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === 'class') e.className = v; else e[k] = v;
  }
  e.append(...kids.filter(x => x !== null && x !== undefined));
  return e;
}
const btn = (text, onclick, cls = '') => el('button', { type: 'button', class: cls, textContent: text, onclick });

// A tap aimed at something else must not land on what has just appeared.
function guard(box) {
  const all = [...box.querySelectorAll('button, select')].filter(b => !b.disabled);
  all.forEach(b => { b.disabled = true; });
  setTimeout(() => all.forEach(b => { b.disabled = false; }), 800);
}

const typingIn = box => box.contains(document.activeElement)
  && /^(INPUT|SELECT)$/.test(document.activeElement.tagName);

// An iPhone leaves a box focused when a button is tapped. Leaving it here makes
// what was typed count before the button does its work.
document.addEventListener('click', e => {
  const box = document.activeElement;
  if (!e.target.closest('button') || !typingIn($('chek'))) return;
  if (box.commit) box.commit();
  box.blur();
}, true);

// Changes go one after another, in the order they were made. Gives {ok, text}.
let queue = Promise.resolve();
function act(what, more) {
  const run = queue.then(() => call(what, more)).catch(e => {
    if (e instanceof Unpaired) { unpaired(); return { ok: false, text: 'Ulanish tugadi.' }; }
    return { ok: false, text: 'Aloqa uzildi. Amal bajarilganini tekshiring.' };
  });
  queue = run.then(() => refresh());
  return run;
}

// ── The receipt ─────────────────────────────────────────────────────────────

let chekSeen = '', chekNote = null, chekPending = 0, chekLines = 0;
let lastEdit = Promise.resolve(true);

function chekEdit(op, row, value) {
  chekPending++;
  const run = act('chek', { op, row, value }).then(r => {
    chekPending--;
    chekNote = r.ok ? null : r.text;
    chekSeen = '';                       // draw again: a refused box goes back
    return r.ok;
  });
  lastEdit = run;
  return run;
}

async function chekFinish(b) {
  b.disabled = true;
  // A price that was just typed counts; if it was refused, the old one must
  // not be charged.
  const ok = await lastEdit;
  lastEdit = Promise.resolve(true);
  if (ok) await chekEdit('finish');
  b.disabled = false;
}

async function chekPdf() {
  const r = await act('pdf');
  if (!r.ok) { alert(r.text); return; }
  const bytes = Uint8Array.from(atob(r.pdf), c => c.charCodeAt(0));
  const url = URL.createObjectURL(new Blob([bytes], { type: 'application/pdf' }));
  const a = el('a', { href: url, download: r.name });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

function chekBox(cls, value, hint, send) {
  const i = el('input', { class: cls, value, placeholder: hint, inputMode: 'decimal', autocomplete: 'off' });
  let sent = value;
  i.commit = () => {
    const v = i.value.trim();
    if (v === sent) return;
    sent = v;
    if (v) send(v); else chekSeen = '';  // emptied: the old value comes back
  };
  i.onchange = i.commit;
  i.onkeydown = e => { if (e.key === 'Enter') i.blur(); };
  return i;
}

function chekRow(r, open) {
  const red = r.total === null;
  const item = el('div', { class: 'item' }, el('div', { class: 'line' },
    el('span', { class: 'name' + (red ? ' red' : ''), textContent: `${r.n}. ${r.name}` }),
    el('span', { class: 'sum' + (red ? ' red' : ''), textContent: red ? '?' : money(r.total) }),
    open ? btn('✕', () => confirm(`${r.name} chekdan o'chirilsinmi?`) && chekEdit('remove', r.id), 'x') : null));
  if (!open) {
    item.append(el('div', { class: 'small', textContent: r.desc }));
    return item;
  }
  const line = el('div', { class: 'line' });
  if (r.amount !== null) {
    line.append(el('span', { class: 'small name', textContent: r.desc }));
    if (!r.listed && !r.price) line.append(chekBox('', '', 'kilosi', v => chekEdit('price', r.id, v)));
  } else {
    let qty = r.qty;                     // quick taps count from the last one
    const box = chekBox('qty', String(qty).replace('.', ','), '', v => chekEdit('qty', r.id, v));
    const step = d => () => {
      if (qty + d < 1) return;
      qty += d; box.value = String(qty).replace('.', ',');
      chekEdit('qty', r.id, qty);
    };
    const whole = r.unit === 'dona';
    if (whole) line.append(btn('−', step(-1), 'x'));
    line.append(box);
    if (whole) line.append(btn('+', step(1), 'x'));
    else line.append(el('span', { class: 'small', textContent: r.unit }));
    line.append(el('span', { class: 'small', textContent: 'x' }));
    line.append(r.listed ? el('span', { class: 'small', textContent: money(r.price) })
      : chekBox(red ? 'need' : '', r.price ? money(r.price) : '', 'narxi', v => chekEdit('price', r.id, v)));
  }
  item.append(line);
  if (r.choices.length) {
    const s = el('select', { class: 'wide' + (red ? ' need' : '') }, el('option', { textContent: 'Qaysi biri?', value: '' }),
      ...r.choices.map((c, i) => el('option', { value: String(i), textContent: `${c.name} — ${money(c.price)} [${c.where}]` })));
    s.onchange = () => { if (s.value !== '') { chekEdit('choose', r.id, Number(s.value)); s.blur(); } };
    item.append(el('div', { class: 'line' }, s));
  } else if (red && r.note) item.append(el('div', { class: 'small red', textContent: r.note }));
  return item;
}

function drawChek(c) {
  const box = $('chek'), key = JSON.stringify([c, chekNote]);
  // Never under someone's typing, nor while a change is still on its way.
  if (key === chekSeen || chekPending || typingIn(box)) return;
  const first = box.hidden, was = box.dataset.state;
  chekSeen = key;
  box.dataset.state = c.state;
  box.hidden = c.state === 'closed';
  if (box.hidden) { box.replaceChildren(); chekLines = 0; chekNote = null; return; }
  const open = c.state === 'open';
  let hint = ['', 'Tugagach «hisobla» deng yoki tugmani bosing.'];
  if (!open) hint = c.error ? ['bad', c.error] : ['good', 'Chek tayyor va saqlandi.'];
  else if (chekNote) hint = ['bad', chekNote];
  else if (!c.lines.length) hint = ['', 'Tovarlarni ayting yoki pastga yozing: «shakar 2 kilo, 10 minglik kartoshka».'];
  else if (c.unresolved.length) hint = ['bad', 'Qizil qatorlarning narxini ayting yoki yozing: ' + c.unresolved.join(', ')];
  const foot = el('div', { class: 'row' });
  if (open) {
    const fin = btn('HISOBLA', () => chekFinish(fin), 'go');
    fin.disabled = !c.lines.length;
    foot.append(btn('BEKOR', () => (!c.lines.length || confirm('Chek bekor qilinsinmi?')) && chekEdit('cancel')), fin);
  } else {
    foot.append(btn('YOPISH', () => chekEdit('cancel')), btn('TUZATISH', () => chekEdit('reopen')));
    if (c.pdf) foot.append(btn('PDF', chekPdf));
  }
  box.replaceChildren(
    el('h2', { textContent: open ? `HISOBLASH (${c.lines.length})` : `CHEK № ${c.no || '—'}` }),
    el('div', { class: 'hint ' + hint[0], textContent: hint[1] }),
    ...c.lines.map(r => chekRow(r, open)),
    el('div', { id: 'total', textContent: `JAMI ${money(c.total)} so'm` + (c.unresolved.length ? ' + ?' : '') }), foot);
  if (first) box.scrollIntoView({ block: 'start' });
  else if (c.lines.length > chekLines) foot.scrollIntoView({ block: 'nearest' });
  if (was !== c.state) guard(box);       // other buttons stand in the same place now
  chekLines = c.lines.length;
}

// ── Edit mode ───────────────────────────────────────────────────────────────

let page = 'none';                       // none | ask | main | change
let editNote = ['', ''], shown = [], pendingShown = '', saving = false;
let editDirty = false;                   // draw it all again with the next state
const HELP = "Narxni o'zgartirish uchun JARVIS'ga ayting yoki yozing: «Kola 1.5 narxini 17 ming qil». Keyin shu yerda tasdiqlang.";

const noteLine = () => el('div', { class: 'hint ' + editNote[0], textContent: editNote[1] });

function showMain(cls, text) { page = 'main'; editNote = [cls, text]; editDirty = true; return refresh(); }

function passwordForm(title, labels, go, send, back) {
  const boxes = labels.map(() => el('input', { type: 'password', autocomplete: 'off', maxLength: 64 }));
  const b = el('button', { class: 'go', textContent: go });
  const form = el('form', {}, ...labels.flatMap((t, i) => [el('label', { textContent: t }), boxes[i]]),
                  el('div', { class: 'row' }, btn('ORQAGA', back), b));
  form.onsubmit = async e => {
    e.preventDefault();
    b.disabled = true;
    const r = await send(boxes.map(x => x.value));
    b.disabled = false;
    if (r.ok || !form.isConnected) return;
    boxes[0].value = '';
    $('edit').querySelector('.hint').replaceWith(el('div', { class: 'hint bad', textContent: r.text }));
    boxes[0].focus();
  };
  $('edit').replaceChildren(el('h2', { textContent: title }), noteLine(), form);
  $('edit').hidden = false;
  $('edit').scrollIntoView({ block: 'start' });
  boxes[0].focus();
}

function editClose() {
  page = 'none'; shown = []; pendingShown = ''; editDirty = false;
  $('edit').hidden = true;
  $('edit').replaceChildren();
}

function editAsk() {
  page = 'ask'; editNote = ['', 'TAHRIR parolini yozing.'];
  passwordForm('TAHRIR', ['Parol'], 'KIRISH', async ([password]) => {
    const r = await act('unlock', { password });
    if (r.ok) await showMain('', HELP);
    return r;
  }, editClose);
}

function editChange() {
  page = 'change'; editNote = ['', 'Eski parolni, keyin yangisini ikki marta yozing.'];
  passwordForm("PAROLNI O'ZGARTIRISH", ['Eski parol', 'Yangi parol', 'Yangi parol, yana bir marta'], 'ALMASHTIRISH',
    async ([old, fresh, again]) => {
      const r = await act('password', { old, new: fresh, again });
      if (r.ok) await showMain('good', r.text);
      return r;
    }, () => showMain('', HELP));
}

async function editAct(what, more) {
  saving = true;
  $('edit').querySelectorAll('button, select').forEach(b => { b.disabled = true; });
  const r = await act(what, more);
  saving = false;
  editNote = [r.ok ? 'good' : 'bad', r.text || ''];
  editDirty = true;
  await refresh();
}

function drawEdit(e) {
  $('editBtn').classList.toggle('hot', e.open);
  $('editBtn').textContent = e.open ? `TAHRIR ${Math.floor(e.left / 60)}:${String(e.left % 60).padStart(2, '0')}` : 'TAHRIR';
  if (!e.open) {
    if (page === 'main' || page === 'change') editClose();
    return;
  }
  if (page === 'none') { page = 'main'; editNote = ['', HELP]; editDirty = true; }      // the page was reloaded
  if (page !== 'main' || saving) return;

  // New prices are offered, never slipped into the list under the owner's finger;
  // what is gone (saved or dropped in the window) does leave it.
  const box = $('edit'), ids = e.new.map(x => x.id), pid = e.pending ? e.pending.id : '';
  const gone = shown.some(id => !ids.includes(id)), more = ids.some(id => !shown.includes(id));
  if (!editDirty && !gone && pid === pendingShown) {
    if (!more) return;
    if (shown.length) {
      if (!$('more')) box.append(el('div', { class: 'row', id: 'more' },
        btn("YANA NARX QO'SHILDI — KO'RISH", () => { editDirty = true; refresh(); })));
      return;
    }
  }
  const items = editDirty || !shown.length ? e.new : e.new.filter(x => shown.includes(x.id));
  const jump = editDirty || (pid && pid !== pendingShown);
  const units = {};
  box.querySelectorAll('select').forEach(s => { units[s.dataset.id] = s.value; });
  editDirty = false; shown = items.map(x => x.id); pendingShown = pid;
  const rows = items.map(x => {
    const unit = el('select', {}, ...[['kg', '1 kg'], ['dona', '1 dona'], ['litr', '1 litr']]
      .map(([value, textContent]) => el('option', { value, textContent })));
    unit.value = units[x.id] || x.unit;
    unit.dataset.id = x.id;
    return { id: x.id, unit, node: el('div', { class: 'item line' }, el('span', { class: 'name', textContent: x.name }),
      el('span', { class: 'sum', textContent: money(x.price) }), unit,
      btn('✕', () => confirm(`${x.name} ro'yxatdan o'chirilsinmi?`) && editAct('forget', { id: x.id }), 'x')) };
  });
  const save = btn('SAQLASH', () => editAct('save', { items: rows.map(r => ({ id: r.id, unit: r.unit.value })) }), 'go');
  save.id = 'save';
  const pending = !e.pending ? [] : [el('div', { class: 'card ask', id: 'pending' },
    el('b', { textContent: e.pending.text }),
    el('div', { class: 'row' }, btn('BEKOR QILISH', () => editAct('confirm', { id: pid, yes: false })),
      btn('TASDIQLASH', () => editAct('confirm', { id: pid, yes: true }), 'go')))];
  box.replaceChildren(el('h2', { textContent: 'TAHRIR' }), noteLine(), ...pending,
    el('div', { textContent: items.length ? `Excel'da yo'q tovarlar (${items.length})` : "Excel'ga yoziladigan yangi narx yo'q." }),
    ...rows.map(r => r.node),
    el('div', { class: 'row' }, btn('YOPISH', () => act('lock')), btn('PAROL', editChange), items.length ? save : null));
  box.hidden = false;
  guard(box);
  if (jump) box.scrollIntoView({ block: 'start' });
}

// ── The conversation ────────────────────────────────────────────────────────

let logNo = 0, free = false;

function addMsg(cls, text) {
  const box = $('log');
  box.append(el('div', { class: 'msg ' + cls, textContent: text }));
  while (box.children.length > 100) box.firstChild.remove();
}

function drawLog(s) {
  const main = $('main');
  const low = main.scrollHeight - main.scrollTop - main.clientHeight < 80;
  for (const m of s.log) addMsg(m.who === 'user' ? 'user' : '', m.text);
  logNo = s.log_no;
  if (s.log.length && low) main.scrollTop = main.scrollHeight;
}

async function say() {
  const text = $('text').value.trim();
  if (!text) return;
  $('text').value = '';
  addMsg('user', text);
  $('log').lastChild.scrollIntoView({ block: 'nearest' });
  const r = await act('say', { text });
  if (!r.ok) { if (!$('text').value) $('text').value = text; addMsg('red', r.text); }
}

// ── The microphone ──────────────────────────────────────────────────────────
// Without a secure page the keyboard's own dictation does the job.

let mic = null, resumed = 0;

// The microphone is on by default (the owner's wish); 🎤 turns it off, and
// that choice is kept until 🎤 turns it on again.
function micWanted() {
  try { return localStorage.getItem('jarvis_mic') !== 'off'; } catch (_) { return true; }
}
function micPref(on) {
  try { localStorage.setItem('jarvis_mic', on ? 'on' : 'off'); } catch (_) {}
}
function hint(text) {
  $('text').placeholder = text || "JARVIS'ga yozing…";
  $('mic').classList.toggle('ask', !!text);
}

// Phones give a page the microphone only over https. The same page runs there
// too; the session goes along after '#', which is never sent.
// The link says where it came from (this page's origin only), so the secure
// page can tell this move from a link someone else sent.
function toSecure() {
  const a = document.createElement('a');
  a.href = `https://${location.hostname}:8001/#s=${session.sid}.${session.root}`;
  a.referrerPolicy = 'origin';
  document.body.appendChild(a);
  a.click();
}

function micStop() {
  if (!mic) return;
  const m = mic; mic = null;
  m.stream.getTracks().forEach(t => t.stop());
  m.ctx.close();
  $('mic').classList.remove('rec');
}

async function micToggle() {
  if (Date.now() - resumed < 1000) return;   // that tap was for starting the sound
  if (mic) { micStop(); micPref(false); hint(''); return; }
  micPref(true);
  if (!window.isSecureContext && location.protocol === 'http:') {
    if (confirm("Ovoz uchun telefon xavfsiz sahifaga o'tishi kerak.\n\n"
        + "Telefon ogohlantirish ko'rsatadi: «Дополнительно / Advanced», keyin "
        + "«Перейти на сайт / Proceed» ni bosing. Bu JARVIS'ning o'z sahifasi.\n\nO'tilsinmi?"))
      toSecure();
    return;
  }
  await micStart(true);
}

// Right after pairing: on the secure page the microphone starts by itself; on
// the plain page JARVIS moves to the secure one first. Coming back within a
// minute means it did not open, so the page stays and waits for 🎤.
function autoMic() {
  if (!micWanted() || mic) return;
  if (window.isSecureContext) { micStart(false); return; }
  if (location.protocol !== 'http:') return;
  let last = 0;
  try { last = +sessionStorage.getItem('jarvis_moved') || 0; } catch (_) {}
  if (Date.now() - last < 60000) { hint("Ovoz uchun 🎤 ni bosing"); return; }
  try { sessionStorage.setItem('jarvis_moved', String(Date.now())); } catch (_) {}
  hint("Ogohlantirish chiqsa: Advanced → Proceed");
  setTimeout(() => { if (session) toSecure(); }, 1500);
}

async function micStart(byHand) {
  if (!navigator.mediaDevices || !window.AudioWorkletNode) {
    if (byHand) {
      alert("Bu brauzer mikrofonga ruxsat bermaydi. Yozish maydonini bosing va klaviaturadagi mikrofon bilan ayting, keyin YUBOR'ni bosing.");
      $('text').focus();
    }
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
    if (mic) { stream.getTracks().forEach(t => t.stop()); return; }   // started twice
    const ctx = new AudioContext({ sampleRate: 16000 });
    mic = { stream, ctx };
    await ctx.audioWorklet.addModule('/shop-mic.js');
    const node = new AudioWorkletNode(ctx, 'mic');
    let part = [], size = 0, sending = Promise.resolve(), waiting = 0;
    node.port.onmessage = e => {
      part.push(e.data); size += e.data.length;
      if (size < ctx.sampleRate / 5 || !mic) return;   // a fifth of a second
      // Some browsers keep their own rate whatever is asked: bring it to 16 kHz.
      const all = new Float32Array(size); let at = 0;
      for (const p of part) { all.set(p, at); at += p.length; }
      part = []; size = 0;
      const step = ctx.sampleRate / 16000, pcm = new Int16Array(Math.floor(all.length / step));
      for (let i = 0; i < pcm.length; i++)
        pcm[i] = Math.max(-32768, Math.min(32767, Math.round(all[Math.floor(i * step)] * 32768)));
      if (waiting > 10) return;                    // the network is too slow: drop it
      let s = '';
      new Uint8Array(pcm.buffer).forEach(b => { s += String.fromCharCode(b); });
      waiting++;
      sending = sending.then(() => call('audio', { pcm: btoa(s) })).catch(() => {}).then(() => { waiting--; });
    };
    ctx.createMediaStreamSource(stream).connect(node);
    $('mic').classList.add('rec');
    if (ctx.state === 'suspended') { try { await ctx.resume(); } catch (_) {} }
    if (ctx.state !== 'suspended') { hint(''); return; }
    // Without a tap on the page some phones keep the sound stopped.
    hint("Mikrofon uchun ekranga bir marta teging");
    document.addEventListener('pointerdown', () => {
      resumed = Date.now();
      if (mic && mic.ctx === ctx) ctx.resume().then(() => hint(''), () => {});
    }, { once: true, capture: true });
  } catch (e) {
    micStop();
    if (byHand) alert('Mikrofon ochilmadi: ' + e.message);
    else hint("Ovoz uchun 🎤 ni bosing");
  }
}

// ── Keeping up ──────────────────────────────────────────────────────────────

let asking = null;

async function refresh() {
  while (asking) await asking;           // a newer state than anything under way
  if (!session) return;
  let done;
  asking = new Promise(r => { done = r; });
  try {
    const s = await call('state', { log: logNo });
    if (!s.ok) return;
    $('status').textContent = s.status === 'active' ? 'Tayyor' : 'JARVIS ulanmoqda…';
    $('status').className = 'on';
    free = s.free;
    $('freeBtn').textContent = free ? 'ERKIN SAVOL: YOQIQ' : 'ERKIN SAVOL';
    $('freeBtn').classList.toggle('hot', free);
    drawLog(s);
    drawChek(s.chek);
    drawEdit(s.edit);
  } catch (e) {
    if (e instanceof Unpaired) unpaired();
    else { $('status').textContent = "Aloqa yo'q"; $('status').className = 'off'; }
  } finally { asking = null; done(); }
}

let alive = 0;
async function loop() {
  const me = ++alive;
  while (me === alive && session) {
    if (!document.hidden) await refresh();
    await sleep(1000);
  }
}

function unpaired() {
  session = null; alive++;
  micStop();
  try { localStorage.removeItem('jarvis_shop'); } catch (_) {}
  editClose();
  $('app').hidden = true; $('pair').hidden = false;
}

function start() {
  $('pair').hidden = true; $('app').hidden = false;
  chekSeen = ''; logNo = 0;
  $('log').replaceChildren();
  loop();
  autoMic();
}

async function tryPair(code) {
  try { await pair(code); start(); } catch (e) {
    unpaired();
    $('pairHint').textContent = e instanceof Unpaired
      ? "Kod eskirgan yoki noto'g'ri. Kompyuterda ⚙, REMOTE CONTROL'ni qayta bosib, yangi QR kodni skanerlang."
      : "JARVIS bilan aloqa yo'q. Telefon do'kon Wi-Fi'siga ulanganini tekshiring.";
    $('pairHint').className = 'hint bad';
  }
}

$('pairForm').onsubmit = e => { e.preventDefault(); tryPair($('code').value); };
$('editBtn').onclick = () => { if (page === 'none') editAsk(); else if (page === 'ask') editClose(); else act('lock'); };
$('freeBtn').onclick = () => act('free', { on: !free }).then(r => { if (!r.ok) alert(r.text); });
$('send').onclick = say;
$('text').onkeydown = e => { if (e.key === 'Enter') say(); };
$('mic').onclick = micToggle;
$('hush').onclick = () => act('interrupt');
window.addEventListener('hashchange', () => location.reload());

(function begin() {
  const code = location.hash.slice(1);
  const moved = /^s=([0-9a-f]{32})\.([0-9a-f]{64})$/.exec(code);
  if (moved) {                           // came here for the microphone
    history.replaceState(null, '', '/');
    // Only JARVIS's own plain page sends a session here. A link from anywhere
    // else could carry a stranger's session (they would read what is typed,
    // the TAHRIR password too), so that one is asked about first.
    let from = '';
    try { from = new URL(document.referrer).origin; } catch (_) {}
    const ours = from.startsWith(`http://${location.hostname}:`);
    if (!ours && !confirm("Bu telefon JARVIS'ga ulansinmi?\n\nO'zingiz QR kodni skanerlamagan bo'lsangiz, «Отмена / Cancel» ni bosing.")) {
      try { const s = JSON.parse(localStorage.getItem('jarvis_shop')); if (s && s.sid && s.root) use(s); } catch (_) {}
      if (session) start(); else { $('pair').hidden = false; }
      return;
    }
    use({ sid: moved[1], root: moved[2] });
    try { localStorage.setItem('jarvis_shop', JSON.stringify(session)); } catch (_) {}
    start();
    return;
  }
  if (code) {                            // used once: do not leave it in the address
    history.replaceState(null, '', '/');
    tryPair(code);
    return;
  }
  try { const s = JSON.parse(localStorage.getItem('jarvis_shop')); if (s && s.sid && s.root) use(s); } catch (_) {}
  if (session) start(); else { $('pair').hidden = false; }
})();
