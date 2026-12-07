// GET /api/session -> {admin: true|false}
const { session, clearSession } = require('./_lib/auth');

module.exports = (req, res) => {
  res.setHeader('Cache-Control', 'no-store');
  const user = session(req);
  if (!user) clearSession(res);   // also drops a stale "show Edit buttons" hint
  res.status(200).json({ admin: !!user, user: user || undefined });
};
