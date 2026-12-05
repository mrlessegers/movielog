---
title: Watchlist
layout: page-full-width
permalink: /watchlist.html
# Films come from _data/watchlist.csv.
# Manage it with scripts/movielog.py (want / unwant / watched) or edit the CSV on GitHub.
---

## Watchlist

{% assign films = site.data.watchlist %}
<p><strong>{{ films | size }}</strong> films I want to watch. When I log one as watched it moves into the <a href="{{ '/browse.html' | relative_url }}">collection</a>.</p>

{% if films.size > 0 %}
<input id="watchlist-filter" class="form-control mb-3" type="search" placeholder="Filter by title, director or note" aria-label="Filter watchlist">
<div class="table-responsive">
<table class="table table-sm table-hover" id="watchlist-table">
  <thead><tr><th>Title</th><th>Year</th><th>Director</th><th>Added</th><th>Note</th><th>Links</th></tr></thead>
  <tbody>
  {% for f in films %}
    <tr>
      <td>{{ f.title }}</td><td>{{ f.year }}</td><td>{{ f.director }}</td><td class="text-nowrap">{{ f.added }}</td><td>{{ f.note }}</td>
      <td class="text-nowrap">{% if f.letterboxd_url %}<a href="{{ f.letterboxd_url }}" target="_blank" rel="noopener">Letterboxd</a> {% endif %}{% if f.mubi_url %}<a href="{{ f.mubi_url }}" target="_blank" rel="noopener">MUBI</a>{% endif %}</td>
    </tr>
  {% endfor %}
  </tbody>
</table>
</div>
<script>
document.getElementById("watchlist-filter").addEventListener("input", function () {
  var q = this.value.trim().toLowerCase();
  document.querySelectorAll("#watchlist-table tbody tr").forEach(function (row) {
    row.style.display = row.textContent.toLowerCase().indexOf(q) === -1 ? "none" : "";
  });
});
</script>
{% else %}
<p class="text-muted">The watchlist is empty. Add a film with <code>python3 scripts/movielog.py want "Title" --year 1975</code>.</p>
{% endif %}
