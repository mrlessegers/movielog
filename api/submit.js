// POST /api/submit {title, body} -> files the add-film issue on GitHub as the repo owner.
// The add-film Action then applies it exactly as before (it still only accepts the owner's issues).
const { session, guard } = require('./_lib/auth');

const OWNER = process.env.GITHUB_OWNER || 'mrlessegers';
const REPO = process.env.GITHUB_REPO || 'movielog';

module.exports = async (req, res) => {
  if (!guard(req, res)) return;
  if (!session(req)) return res.status(401).json({ error: 'Log in first.' });
  if (!process.env.GITHUB_TOKEN) return res.status(503).json({ error: 'GITHUB_TOKEN isn’t set in Vercel.' });
  const { title, body } = req.body || {};
  if (typeof title !== 'string' || !title.startsWith('add-film: ') || title.length > 300)
    return res.status(400).json({ error: 'Bad title.' });
  if (typeof body !== 'string' || !body.includes('```json') || body.length > 60000)
    return res.status(400).json({ error: 'Bad body.' });

  const r = await fetch(`https://api.github.com/repos/${OWNER}/${REPO}/issues`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${process.env.GITHUB_TOKEN}`,
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28',
      'User-Agent': 'movielog-admin',
    },
    body: JSON.stringify({ title, body }),
  });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) return res.status(502).json({ error: `GitHub refused (${r.status} ${j.message || ''}).`.trim() });
  res.status(200).json({ number: j.number, html_url: j.html_url });
};
