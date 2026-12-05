/*
  Export a MUBI watchlist to CSV, from your own browser.

  1. Open your watchlist on mubi.com (e.g. https://mubi.com/en/users/21458/watchlist) and sign in.
  2. Open the browser console (Chrome/Edge: Cmd+Option+J or Ctrl+Shift+J; Safari: enable the Develop menu, then Cmd+Option+C).
  3. Paste this whole file and press Enter. It scrolls until every film has loaded, then downloads
     mubi-watchlist.csv (columns: title,year,director,mubi_url).
  4. Move the file into imports/ and run:
       python3 scripts/movielog.py import-mubi-watchlist imports/mubi-watchlist.csv

  It only reads what the page shows you; nothing is sent anywhere.
*/
(async () => {
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const filmLinks = () => [...document.querySelectorAll('a[href*="/films/"]')]
    .filter((a) => /\/films\/[^/?#]+\/?$/.test(new URL(a.href, location.href).pathname));

  // keep scrolling until no new films appear for a few rounds
  let last = 0, still = 0;
  while (still < 5) {
    window.scrollTo(0, document.body.scrollHeight);
    await sleep(1500);
    const n = new Set(filmLinks().map((a) => a.href.split(/[?#]/)[0])).size;
    console.log(`Loaded ${n} films…`);
    if (n === last) still++; else { still = 0; last = n; }
  }

  // one row per film URL; take the best title/year/director text found around its links
  const films = new Map();
  for (const a of filmLinks()) {
    const url = new URL(a.href, location.href);
    const key = 'https://mubi.com' + url.pathname.replace(/\/$/, '');
    const card = a.closest('li, article') || a.parentElement;
    const text = (card ? card.innerText : a.innerText || '').replace(/\s+/g, ' ').trim();
    const img = a.querySelector('img');
    const f = films.get(key) || { title: '', year: '', director: '', mubi_url: key };
    const title = (a.innerText || '').trim().split('\n')[0] || (img && img.alt) || '';
    if (title && title.length > f.title.length && !/^\d{4}$/.test(title)) f.title = title;
    const year = text.match(/\b(18[89]\d|19\d\d|20[0-4]\d)\b/);
    if (year && !f.year) f.year = year[1];
    const dir = card && card.querySelector('[class*="irector"], [data-testid*="irector"]');
    if (dir && !f.director) f.director = dir.innerText.trim();
    films.set(key, f);
  }
  // fall back to the URL slug when a card had no readable title
  for (const f of films.values()) {
    if (!f.title) f.title = decodeURIComponent(f.mubi_url.split('/').pop()).replace(/-\d{4}$/, '').replace(/-/g, ' ');
  }

  const q = (s) => '"' + String(s).replace(/"/g, '""') + '"';
  const csv = 'title,year,director,mubi_url\n' + [...films.values()].map((f) => [f.title, f.year, f.director, f.mubi_url].map(q).join(',')).join('\n') + '\n';
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
  link.download = 'mubi-watchlist.csv';
  document.body.appendChild(link); link.click(); link.remove();
  console.log(`Done: ${films.size} films saved to mubi-watchlist.csv`);
})();
