// POST /api/logout -> clears the session cookie
const { clearSession, guard } = require('./_lib/auth');

module.exports = (req, res) => {
  if (!guard(req, res)) return;
  clearSession(res);
  res.status(200).json({ ok: true });
};
