'use strict';
// Accesso a Hubs con nome e password. L'email di accesso di Hubs arriva qui (SMTP interno)
// e resta in memoria: non viene spedita a nessuno.
const fs = require('fs'), http = require('http'), net = require('net'), tls = require('tls'), crypto = require('crypto');

const HUBS = process.env.HUBS_URL;
const CRED = process.env.CREDENTIALS_DIRECTORY;
const FILE = `${process.env.STATE_DIRECTORY}/users.json`;
const users = fs.existsSync(FILE) ? JSON.parse(fs.readFileSync(FILE)) : {};
function save() {
  fs.writeFileSync(FILE + '.tmp', JSON.stringify(users), { mode: 0o600 });
  fs.renameSync(FILE + '.tmp', FILE);
}
// nomi che non si possono registrare dal web
const RESERVED = new Set(['admin', 'administrator', 'root']);
// codici di invito monouso, creati da users.py: codice -> {per, usato_da}
const INVITES = `${process.env.STATE_DIRECTORY}/invites.json`;
const invites = fs.existsSync(INVITES) ? JSON.parse(fs.readFileSync(INVITES)) : {};
const free = code => Object.hasOwn(invites, code) && !invites[code].usato_da;
const signups = new Map(); // ip -> orari delle ultime registrazioni
const secureContext = tls.createSecureContext({ cert: fs.readFileSync(`${CRED}/cert`), key: fs.readFileSync(`${CRED}/key`) });
const pending = new Map(); // topic -> funzione che riceve il link

// ---------- SMTP interno ----------
function decodeMail(raw) {
  return raw.split(/\r\n--/).map(part => {
    const i = part.indexOf('\r\n\r\n'); const head = part.slice(0, i), body = part.slice(i + 4);
    if (/content-transfer-encoding:\s*base64/i.test(head)) return Buffer.from(body.split('\r\n--')[0], 'base64').toString();
    return body.replace(/=\r\n/g, '').replace(/=([0-9A-F]{2})/g, (_, h) => String.fromCharCode(parseInt(h, 16)));
  }).join('\n');
}
function deliver(raw) {
  for (const m of decodeMail(raw).replace(/&amp;/g, '&').match(/https:\/\/[^\s"<>]+auth_topic=[^\s"<>]+/g) || []) {
    const q = new URL(m).searchParams, topic = q.get('auth_topic');
    const wait = pending.get(topic);
    if (wait) { pending.delete(topic); wait({ token: q.get('auth_token'), payload: q.get('auth_payload') }); }
  }
}
net.createServer(raw => {
  let sock = raw, buf = '', data = null, secure = false;
  const say = l => sock.write(l + '\r\n');
  const onData = chunk => {
    buf += chunk.toString('latin1');
    if (buf.length + (data ? data.length : 0) > 1e6) return sock.destroy();
    let i;
    while ((i = buf.indexOf('\r\n')) >= 0) {
      const line = buf.slice(0, i); buf = buf.slice(i + 2);
      if (data !== null) {
        if (line === '.') { deliver(data); data = null; say('250 ok'); }
        else data += (line.startsWith('..') ? line.slice(1) : line) + '\r\n';
        continue;
      }
      const cmd = line.toUpperCase();
      if (cmd.startsWith('EHLO') || cmd.startsWith('HELO')) say(secure ? '250 hubs-auth' : '250-hubs-auth\r\n250 STARTTLS');
      else if (cmd === 'STARTTLS' && !secure) {
        say('220 go ahead'); raw.removeListener('data', onData); buf = ''; secure = true;
        sock = new tls.TLSSocket(raw, { isServer: true, secureContext });
        sock.on('data', onData).on('error', () => raw.destroy());
        return;
      } else if (cmd === 'DATA') { data = ''; say('354 end with .'); }
      else if (cmd === 'QUIT') { say('221 bye'); sock.end(); }
      else say('250 ok');
    }
  };
  raw.setTimeout(60000, () => raw.destroy());
  raw.on('data', onData).on('error', () => {});
  say('220 hubs-auth ESMTP');
}).listen(2525, '10.42.0.1');

// ---------- dialogo con Hubs ----------
function channel(topic, onEvent) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(HUBS.replace('https', 'wss') + '/socket/websocket?vsn=2.0.0');
    let ref = 1;
    const push = (event, payload) => ws.send(JSON.stringify(['1', String(++ref), topic, event, payload]));
    ws.onopen = () => ws.send(JSON.stringify(['1', '1', topic, 'phx_join', {}]));
    ws.onerror = () => reject(new Error('websocket'));
    ws.onmessage = e => {
      const [, r, , event, payload] = JSON.parse(e.data);
      if (r === '1' && event === 'phx_reply') payload.status === 'ok' ? resolve({ push, close: () => ws.close() }) : reject(new Error('join'));
      else onEvent(event, payload);
    };
  });
}
async function hubsToken(email) {
  const topic = `auth:${crypto.randomUUID()}`;
  const open = [];
  let gotCred, gotLink, timer;
  const cred = new Promise(r => (gotCred = r)), link = new Promise(r => (gotLink = r));
  const timeout = new Promise((_, rej) => (timer = setTimeout(() => rej(new Error('timeout')), 25000)));
  try {
    return await Promise.race([timeout, (async () => {
      const requester = await channel(topic, (ev, p) => ev === 'auth_credentials' && gotCred(p.credentials));
      open.push(requester);
      pending.set(topic, gotLink);
      requester.push('auth_request', { email, origin: 'hubs' });
      const l = await link;
      const verifier = await channel(topic, () => {});
      open.push(verifier);
      verifier.push('auth_verified', l);
      return cred;
    })()]);
  } finally {
    clearTimeout(timer); pending.delete(topic); open.forEach(c => c.close());
  }
}

// ---------- pagina web ----------
const fails = new Map(); // chiave -> {n, until}
const locked = (k, max = 5) => { const f = fails.get(k); return f && f.n >= max && f.until > Date.now(); };
const failed = k => { const f = fails.get(k); const old = f && f.until > Date.now() ? f.n : 0; fails.set(k, { n: old + 1, until: Date.now() + 15 * 60000 }); };
let busy = 0;

function page(res, status, body, script) {
  const nonce = crypto.randomBytes(16).toString('base64');
  res.writeHead(status, {
    'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store', 'Referrer-Policy': 'same-origin', 'X-Frame-Options': 'DENY',
    'Content-Security-Policy': `default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-${nonce}'; form-action 'self'; frame-ancestors 'none'`
  });
  res.end(`<!doctype html><html lang="it"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Accesso</title>
<style>body{font:16px system-ui;background:#2b2530;color:#f4ead5;display:grid;place-items:center;min-height:100vh;margin:0}form{display:grid;gap:12px;width:min(320px,90vw)}input,button{font:inherit;padding:10px;border-radius:6px;border:0}button{background:#b48a3c;color:#1b140a;font-weight:600}p{text-align:center}</style>
${body}${script ? `<script nonce="${nonce}">${script}</script>` : ''}</html>`);
}
const form = (msg, signup) => `<form method="post" action="/accesso"><h1>${signup ? 'Nuovo account' : 'Accesso'}</h1>${msg ? `<p>${msg}</p>` : ''}
<input type="hidden" name="mode" value="${signup ? 'signup' : 'signin'}">
<input name="name" placeholder="Nome utente" autocomplete="username" required autofocus>
<input name="password" type="password" placeholder="Password${signup ? ' (almeno 8 caratteri)' : ''}" autocomplete="${signup ? 'new' : 'current'}-password" required${signup ? ' minlength="8"' : ''}>
${signup ? '<input name="repeat" type="password" placeholder="Ripeti la password" autocomplete="new-password" required>' : ''}
${signup ? '<input name="invite" placeholder="Codice di invito" autocomplete="off" required>' : ''}
<button>${signup ? 'Crea account' : 'Entra'}</button>
<p>${signup ? '<a href="/accesso" style="color:inherit">Ho un account</a>' : '<a href="/accesso?nuovo" style="color:inherit">Crea un account</a>'}</p></form>`;
const scrypt = (password, salt) => new Promise((ok, ko) => crypto.scrypt(password, salt, 64, (e, h) => (e ? ko(e) : ok(h))));

async function enter(res, name, u) {
  const cred = JSON.stringify({ email: u.email, token: await hubsToken(u.email) }).replace(/</g, '\\u003c');
  console.log('accesso di', name);
  page(res, 200, '<p>Accesso eseguito...</p>',
    `const k='___hubs_store',s=JSON.parse(localStorage.getItem(k)||'{}');s.credentials=${cred};localStorage.setItem(k,JSON.stringify(s));location.replace(${JSON.stringify(u.admin ? '/admin' : '/')});`);
}

async function signup(res, ip, name, password, repeat, invite) {
  const no = (msg, code = 400) => page(res, code, form(msg, true));
  const recent = (signups.get(ip) || []).filter(t => t > Date.now() - 3600000);
  // soglia alta: una classe condivide lo stesso indirizzo, e i codici non sono indovinabili
  if (locked('invito:' + ip, 30)) return no('Troppi tentativi. Riprova tra 15 minuti.', 429);
  const code = invite.trim().toUpperCase();
  if (!free(code)) {
    failed('invito:' + ip); console.log('codice di invito non valido da', ip);
    return no('Codice di invito non valido o già usato.', 403);
  }
  if (recent.length >= 40) return no('Troppe registrazioni da questo indirizzo. Riprova più tardi.', 429);
  if (!/^[a-z0-9._-]{3,32}$/.test(name)) return no('Nome non valido: 3-32 caratteri tra lettere, numeri, punto, trattino.');
  if (password.length < 8 || password.length > 200) return no('La password deve avere almeno 8 caratteri.');
  if (password !== repeat) return no('Le password non coincidono.');
  const salt = crypto.randomBytes(16), hash = await scrypt(password, salt);
  if (RESERVED.has(name) || Object.hasOwn(users, name)) return no('Nome non disponibile.', 409);
  if (Object.keys(users).length >= 500) return no('Registrazioni chiuse.', 403);
  if (!free(code)) return no('Codice di invito non valido o già usato.', 403);
  users[name] = { salt: salt.toString('hex'), hash: hash.toString('hex'), email: `${name}@users.invalid`, admin: false };
  invites[code].usato_da = name;
  save();
  fs.writeFileSync(INVITES, JSON.stringify(invites), { mode: 0o600 });
  signups.set(ip, [...recent, Date.now()]);
  console.log('nuovo account', name, 'da', ip);
  await enter(res, name, users[name]);
}

http.createServer((req, res) => {
  if (req.method === 'GET') return page(res, 200, form('', req.url.includes('?nuovo')));
  if (req.method !== 'POST' || req.headers.origin !== HUBS) return page(res, 403, form('Richiesta non valida.'));
  let body = '';
  req.on('data', c => { body += c; if (body.length > 2000) req.destroy(); });
  req.on('end', async () => {
    const q = new URLSearchParams(body);
    const name = (q.get('name') || '').trim().toLowerCase(), password = q.get('password') || '';
    const ip = String(req.headers['x-forwarded-for'] || '').split(',').pop().trim();
    if (q.get('mode') === 'signup') {
      if (busy >= 4) return page(res, 503, form('Server occupato, riprova.', true));
      busy++;
      try { await signup(res, ip, name, password, q.get('repeat') || '', q.get('invite') || ''); }
      catch (e) { console.log('errore di registrazione:', e.message); page(res, 502, form('Hubs non risponde: prova ad accedere.')); }
      finally { busy--; }
      return;
    }
    if (locked('ip:' + ip) || locked('u:' + name)) return page(res, 429, form('Troppi tentativi. Riprova tra 15 minuti.'));
    if (busy >= 4) return page(res, 503, form('Server occupato, riprova.'));
    busy++;
    try {
      const u = Object.hasOwn(users, name) ? users[name] : null;
      const hash = await scrypt(password, Buffer.from(u ? u.salt : '00'.repeat(16), 'hex'));
      if (!u || !crypto.timingSafeEqual(hash, Buffer.from(u.hash, 'hex'))) {
        failed('ip:' + ip); failed('u:' + name); console.log('accesso rifiutato da', ip);
        return page(res, 401, form('Nome o password errati.'));
      }
      fails.delete('u:' + name);
      await enter(res, name, u);
    } catch (e) {
      console.log('errore di accesso:', e.message);
      page(res, 502, form('Hubs non risponde, riprova.'));
    } finally { busy--; }
  });
}).listen(9411, '127.0.0.1');
