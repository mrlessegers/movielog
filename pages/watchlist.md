---
title: Watchlist
layout: page
permalink: /watchlist.html
# Films come from _data/watchlist.csv.
# Manage it with scripts/movielog.py (want / unwant / watched) or edit the CSV on GitHub.
---

## Watchlist

{% assign films = site.data.watchlist %}
{% assign has_director = films | map: 'director' | compact | join: '' | size %}
{% assign has_note = films | map: 'note' | compact | join: '' | size %}
<p><strong>{{ films | size }}</strong> films I want to watch. When I log one as watched it moves into the <a href="{{ '/browse.html' | relative_url }}">collection</a>.</p>

{% if films.size > 0 %}
<input id="watchlist-filter" class="form-control mb-3" type="search" placeholder="Filter by title, director or note" aria-label="Filter watchlist">
<div class="table-responsive">
<table class="table table-sm table-hover" id="watchlist-table">
  <thead><tr><th>Title</th><th>Year</th>{% if has_director > 0 %}<th>Director</th>{% endif %}<th>Added</th>{% if has_note > 0 %}<th>Note</th>{% endif %}<th>Links</th></tr></thead>
  <tbody>
  {% for f in films %}
    <tr>
      <td class="fw-semibold">{{ f.title }}</td><td>{{ f.year }}</td>{% if has_director > 0 %}<td>{{ f.director }}</td>{% endif %}<td class="text-nowrap data-mono">{{ f.added }}</td>{% if has_note > 0 %}<td>{{ f.note }}</td>{% endif %}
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
