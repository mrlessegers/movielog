// Shared helpers for the admin API: password check, signed session cookie, request guards.
// Secrets come from Vercel environment variables (never from the repo):
//   ADMIN_USERNAME   the login name
//   ADMIN_PASSWORD   the login password (use a long one: 16+ characters)
//   SESSION_SECRET   a long random string used to sign the session cookie
//   GITHUB_TOKEN     fine-grained token of the repo owner: this repo only, Issues read/write
const crypto = require('crypto');

const COOKIE = 'ml_session';
const HINT = 'ml_admin';            // readable by page scripts; only decides whether Edit buttons show
const MAX_AGE = 14 * 24 * 3600;     // seconds a login lasts

function configured() {
  const e = process.env;
  return !!(e.ADMIN_USERNAME && e.ADMIN_PASSWORD && e.SESSION_SECRET && e.SESSION_SECRET.length >= 32);
}

// constant-time compare of two strings of any length
function same(a, b) {
  const h = (s) => crypto.createHash('sha256').update(String(s)).digest();
  return crypto.timingSafeEqual(h(a), h(b));
}

// Env values pasted into Vercel often pick up a trailing space or newline, or wrapping quotes.
function clean(v) {
  let s = String(v == null ? '' : v).trim();
  if (s.length >= 2 && /^(['"]).*\1$/.test(s)) s = s.slice(1, -1).trim();
  return s;
}
const adminName = () => clean(process.env.ADMIN_USERNAME);

function checkLogin(username, password) {
  if (!configured()) return false;
  // the username ignores case and spaces at the ends; the password must match exactly apart from those spaces
  // (evaluate both so timing doesn't reveal which one was wrong)
  const u = same(clean(username).toLowerCase(), adminName().toLowerCase());
  const p = same(clean(password), clean(process.env.ADMIN_PASSWORD));
  return u && p;
}

const b64 = (buf) => Buffer.from(buf).toString('base64url');
const sign = (data) => b64(crypto.createHmac('sha256', process.env.SESSION_SECRET).update(data).digest());

function makeSession(username) {
  const data = b64(JSON.stringify({ u: username, exp: Math.floor(Date.now() / 1000) + MAX_AGE }));
  return data + '.' + sign(data);
}

function readCookies(req) {
  const out = {};
  String(req.headers.cookie || '').split(';').forEach((part) => {
    const i = part.indexOf('=');
    if (i > 0) out[part.slice(0, i).trim()] = decodeURIComponent(part.slice(i + 1).trim());
  });
  return out;
}

// returns the signed-in username, or null
function session(req) {
  if (!configured()) return null;
  const raw = readCookies(req)[COOKIE];
  if (!raw || raw.indexOf('.') < 0) return null;
  const [data, mac] = raw.split('.');
  if (!same(mac, sign(data))) return null;
  try {
    const s = JSON.parse(Buffer.from(data, 'base64url').toString('utf8'));
    if (!s.exp || s.exp < Date.now() / 1000) return null;
    if (!same(s.u, adminName())) return null;   // renaming the admin logs everyone out
    return s.u;
  } catch (e) { return null; }
}

function setSession(res, username) {
  res.setHeader('Set-Cookie', [
    `${COOKIE}=${makeSession(username)}; Path=/; Max-Age=${MAX_AGE}; HttpOnly; Secure; SameSite=Strict`,
    `${HINT}=1; Path=/; Max-Age=${MAX_AGE}; Secure; SameSite=Strict`,
  ]);
}

function clearSession(res) {
  res.setHeader('Set-Cookie', [
    `${COOKIE}=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Strict`,
    `${HINT}=; Path=/; Max-Age=0; Secure; SameSite=Strict`,
  ]);
}

// Only same-site JSON POSTs: blocks other sites from submitting on your behalf.
function guard(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  if (req.method !== 'POST') { res.setHeader('Allow', 'POST'); res.status(405).json({ error: 'Use POST.' }); return false; }
  if (!/^application\/json\b/i.test(String(req.headers['content-type'] || ''))) { res.status(415).json({ error: 'Send JSON.' }); return false; }
  const origin = req.headers.origin;
  const host = req.headers['x-forwarded-host'] || req.headers.host;
  if (origin) {
    let ok = false;
    try { ok = new URL(origin).host === host; } catch (e) {}
    if (!ok) { res.status(403).json({ error: 'Cross-site request refused.' }); return false; }
  }
  return true;
}

module.exports = { adminName, configured, checkLogin, session, setSession, clearSession, guard };
