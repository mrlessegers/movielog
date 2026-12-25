# Movielog

A personal film log built with [CollectionBuilder-GH](https://collectionbuilder.github.io/) and published on GitHub Pages at <https://mrlessegers.github.io/movielog/>.

- `_data/movies.csv`: every film watched (the collection). One row per film: `watched` is the latest viewing and `earlier_watches` lists any other viewing dates (newest first, separated by `;`).
- `_data/watchlist.csv`: films to watch, shown on the Watchlist page. Series have `tv` in the `type` column and get their own TV section there.
- `imports/`: raw exports from MUBI and Letterboxd, kept for reference (not published).
- `scripts/movielog.py`: command-line tool that edits the two CSVs. Python 3, no extra packages.

## Day-to-day use

Run these from the repo root, then commit and push. GitHub Pages rebuilds the site.

```sh
# add to the watchlist
python3 scripts/movielog.py want "Sátántangó" --year 1994 --director "Béla Tarr" --note "clear a Sunday"

# add a series to the TV section of the watchlist; `watched` later moves it to the TV page
python3 scripts/movielog.py want "Carrie" --year 2026 --type tv

# log a film as watched (also removes it from the watchlist).
# Logging a film that is already in the log with a new --date records a rewatch and keeps the old date.
python3 scripts/movielog.py watched "Sátántangó" --year 1994 --rating 4.5 --review "..." 
#   --date YYYY-MM-DD (default today), --tags "cinema; rewatch", --director, --country
#   --logged-on "MUBI" / "Letterboxd" / "Film log 2016" / anything: where you logged it (default movielog)

# take a film off the watchlist without watching it
python3 scripts/movielog.py unwant "Sátántangó"

# fill in directors, countries, running times and stills for the watchlist (free TMDB key)
TMDB_API_KEY=... python3 scripts/movielog.py enrich --watchlist

# find MUBI ids (TMDB too with a key) for log films that have none, by title, year and director;
# sure matches get a still and running time, the rest are listed for checking by hand.
# On GitHub this runs in the "Enrich films" workflow (see below).
python3 scripts/movielog.py match --source "Film log 2016" --report imports/unmatched-films.csv

# TMDB stills for log films that have a TMDB id but no picture
TMDB_API_KEY=... python3 scripts/movielog.py stills

python3 scripts/movielog.py stats
```

### Enrich films (GitHub Actions)
The "Enrich films" workflow fills in whatever is missing, for old and new films, in the log and on the watchlist:
ids (matched by title, year and director), stills, watchlist details, running times and pictures for the TV page (`_data/tv.csv`). It only fills blanks and
never changes "Logged on". It runs after every change to `_data/movies.csv`, `_data/watchlist.csv` or `_data/tv.csv` on main
(including films added from the Add film page), every day at 03:00 Manila time, and on demand from the Actions tab.
It uses the `TMDB_API_KEY` repository secret when there is one. Films it couldn't match for sure are listed in
`imports/unmatched-films.csv`.

Ratings go from 0.5 to 5 in half stars, like Letterboxd.
You can also edit either CSV directly on GitHub; the script fills in the derived columns (`stars`, `subject` decade, `objectid`) the next time it runs.

## Reviews

Reviews live in the `review` column of `_data/movies.csv` and appear on each film's page and on the
[Reviews](https://mrlessegers.github.io/movielog/reviews.html) page (filter essays/notes, rating, source, year; sort by date, rating or length).

```sh
python3 scripts/movielog.py review "Yi Yi" --year 2000 --text "A short note."     # add or replace
python3 scripts/movielog.py review "Yi Yi" --year 2000 --file essay.md            # longer text from a file
python3 scripts/movielog.py review "Yi Yi" --year 2000 --append --text "More."    # add a paragraph
python3 scripts/movielog.py review "Yi Yi" --year 2000 --remove                   # delete it
python3 scripts/movielog.py reviews                    # list reviews, newest first
python3 scripts/movielog.py reviews --todo --min 4.5   # highly rated films still without a review
```

Blank lines separate paragraphs. Letterboxd-style `<em>`/`<strong>` and links are kept.

## Importing a MUBI watchlist

MUBI loads watchlists in the browser, so export yours from your own signed-in browser:

1. Open your watchlist on mubi.com, open the browser console, paste `scripts/mubi-watchlist-export.js` and press Enter.
   It scrolls until every film is loaded and downloads `mubi-watchlist.csv`.
2. Move the file into `imports/`, check what would change, then import:

   ```sh
   python3 scripts/movielog.py import-mubi-watchlist imports/mubi-watchlist.csv --dry-run -v
   python3 scripts/movielog.py import-mubi-watchlist imports/mubi-watchlist.csv --note "from MUBI"
   TMDB_API_KEY=... python3 scripts/movielog.py enrich --watchlist
   ```

Films you have already watched (matched by MUBI link, then title and year) and films already on the watchlist are skipped.

## Film stills

Each MUBI film shows a still loaded from MUBI's image server. The IDs come from `imports/mubi-ids.txt`, which lists one MUBI film ID per row of the ratings CSV, in the same order. They are applied with:

```sh
python3 scripts/movielog.py mubi-stills imports/mubi-ratings.csv imports/mubi-ids.txt
```

The ID is saved in the `mubi_id` column. To add a still to a film by hand, fill in that column; the image appears the next time the script runs.

## Migrating from Letterboxd

1. On Letterboxd go to Settings → Data → **Export your data** and download the zip.
2. Copy it into `imports/` and run:

   ```sh
   python3 scripts/movielog.py import-letterboxd imports/letterboxd-export.zip
   ```

   This reads `watched.csv`, `ratings.csv`, `diary.csv`, `reviews.csv` and `watchlist.csv`.
   Films already in the log (from MUBI) are matched by title and year (±1) and merged:
   the more recent rating wins, the latest watch date is kept, reviews from both are kept,
   Letterboxd's title casing and link are added, and diary tags become tags.
   Watchlist films you've already seen are skipped. Re-running the import is safe.

3. Letterboxd exports don't include directors or countries. To fill them in (and optionally add posters),
   get a free API key from <https://www.themoviedb.org/settings/api> and run:

   ```sh
   TMDB_API_KEY=... python3 scripts/movielog.py enrich            # director + country
   TMDB_API_KEY=... python3 scripts/movielog.py enrich --posters  # also poster images on Browse
   ```

Going the other way, `export-letterboxd out.csv` writes the MUBI history in Letterboxd's
[import format](https://letterboxd.com/about/importing-data/) so it can be uploaded at <https://letterboxd.com/import/>.

## Building locally

```sh
bundle install
bundle exec jekyll serve
```

Site settings are in `_config.yml` and `_data/theme.yml`; which fields appear where is set in the `_data/config-*.csv` files.
See the [CollectionBuilder docs](https://collectionbuilder.github.io/cb-docs/) for details.
