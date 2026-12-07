// POST /api/login {username, password} -> sets the session cookie
const { configured, checkLogin, setSession, guard } = require('./_lib/auth');

module.exports = async (req, res) => {
  if (!guard(req, res)) return;
  if (!configured()) return res.status(503).json({ error: 'Login isn’t set up yet: ADMIN_USERNAME, ADMIN_PASSWORD and SESSION_SECRET must be set in Vercel.' });
  const { username = '', password = '' } = req.body || {};
  if (!checkLogin(username, password)) {
    await new Promise((r) => setTimeout(r, 1000));   // slow down password guessing
    return res.status(401).json({ error: 'Wrong username or password.' });
  }
  setSession(res, process.env.ADMIN_USERNAME);
  res.status(200).json({ ok: true, user: process.env.ADMIN_USERNAME });
};
