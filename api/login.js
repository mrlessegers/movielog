// POST /api/login {username, password} -> sets the session cookie
const { adminName, configured, checkLogin, setSession, guard } = require('./_lib/auth');

module.exports = async (req, res) => {
  if (!guard(req, res)) return;
  if (!configured()) return res.status(503).json({ error: 'Login isn’t set up yet: ADMIN_USERNAME, ADMIN_PASSWORD and SESSION_SECRET (32+ characters) must be set in Vercel for Production, then redeploy.' });
  const { username = '', password = '' } = req.body || {};
  if (!checkLogin(username, password)) {
    await new Promise((r) => setTimeout(r, 1000));   // slow down password guessing
    return res.status(401).json({ error: 'Wrong username or password.' });
  }
  setSession(res, adminName());
  res.status(200).json({ ok: true, user: adminName() });
};
