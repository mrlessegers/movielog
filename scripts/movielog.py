#!/usr/bin/env python3
"""Manage the movielog collection: watched films and watchlist.

Data lives in two CSV files that CollectionBuilder reads:
  _data/movies.csv     films you have watched (the collection)
  _data/watchlist.csv  films (and, with type "tv", series) you want to watch
  _data/tv.csv         series and episodes you have watched

Commands (run from the repo root):
  python3 scripts/movielog.py import-mubi imports/mubi-ratings.csv
  python3 scripts/movielog.py import-letterboxd ~/Downloads/letterboxd-export.zip
  python3 scripts/movielog.py want "Title" --year 1975 --director "Name" --note "why"
  python3 scripts/movielog.py unwant "Title" [--year 1975]
  python3 scripts/movielog.py watched "Title" --year 1975 --rating 4.5 [--date 2026-12-05] [--review "..."]
  python3 scripts/movielog.py edit "Title" --year 1975 --director "Name" --rating 4 [--watchlist]
  python3 scripts/movielog.py set-image "Title" https://…/still.jpg [--year 1975]
  python3 scripts/movielog.py enrich            # fill director/country/poster from TMDB (needs TMDB_API_KEY)
  python3 scripts/movielog.py runtimes          # fill running times (Wikidata, then TMDB if TMDB_API_KEY is set, then MUBI)
  python3 scripts/movielog.py export-letterboxd out.csv   # file you can import into Letterboxd
  python3 scripts/movielog.py stats

Only the Python standard library is used.
"""
import argparse
import csv
import datetime as dt
import io
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOVIES = os.path.join(ROOT, "_data", "movies.csv")
WATCHLIST = os.path.join(ROOT, "_data", "watchlist.csv")
TV = os.path.join(ROOT, "_data", "tv.csv")   # series watched; same columns as movies.csv

MOVIE_FIELDS = [
    "objectid", "title", "creator", "date", "location", "rating", "stars",
    "watched", "rated_on", "review", "subject", "format", "filename",
    "mubi_url", "mubi_id", "letterboxd_url", "tmdb_id", "source", "runtime", "earlier_watches",
]
MUBI_STILL = "https://images.mubicdn.net/images/film/{}/image-w1280.jpg?size=800x"

WATCH_FIELDS = [
    "title", "year", "director", "added", "note", "letterboxd_url", "mubi_url", "tmdb_id",
    "country", "runtime", "image", "type",       # type: "tv" for a series, empty for a film
]


# ---------- helpers ----------

def norm(title):
    """Normalise a title for matching across services."""
    t = unicodedata.normalize("NFKD", title or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).casefold()
    t = t.replace("&", " and ")
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    return t


def slug(title, year):
    s = norm(title).replace(" ", "-") or "film"
    return f"{s[:60].strip('-')}-{year}" if year else s[:60]


def stars(rating):
    if rating in ("", None):
        return ""
    r = float(rating)
    return "★" * int(r) + ("½" if r - int(r) >= 0.5 else "")


def fmt_rating(r):
    if r in ("", None):
        return ""
    r = float(r)
    return str(int(r)) if r == int(r) else str(r)


def decade(year):
    try:
        return f"{int(year) // 10 * 10}s"
    except (TypeError, ValueError):
        return ""


def split_multi(value):
    return [v.strip() for v in (value or "").split(";") if v.strip()]


def join_multi(values):
    out = []
    for v in values:
        if v and v not in out:
            out.append(v)
    return "; ".join(out)


def read_csv(path, fields):
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return [{k: (r.get(k) or "") for k in fields} for r in rows]


def write_csv(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


# Same film, different title on MUBI and Letterboxd (keys are loose() forms)
ALIASES = {
    "my life in pink": "ma vie en rose",
    "saute ma ville": "blow up my town",
    "film as subversive art amos vogel and cinema 16": "film as a subversive art amos vogel and cinema 16",
    "anna s engagement": "anna s engagements",
}


def loose(title):
    """A looser title key: drops brackets, leading articles and British spellings."""
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", title or "")
    t = norm(t)
    t = re.sub(r"\bcolours?\b", lambda m: m.group(0).replace("ou", "o"), t)
    t = re.sub(r"^(the|a|an) ", "", t).strip()
    return ALIASES.get(t, t)


def _year_ok(row_year, year, slack):
    try:
        return abs(int(row_year) - int(year)) <= slack
    except ValueError:
        return False


def find(rows, title, year, title_key="title", year_key="date"):
    """Find a row by title and year (year may differ by 1 between services)."""
    n = norm(title)
    candidates = [r for r in rows if norm(r[title_key]) == n]
    if not candidates:
        # looser match, but then the year must agree (within 1)
        if not year:
            return None
        lk = loose(title)
        candidates = [r for r in rows if lk and loose(r[title_key]) == lk and _year_ok(r[year_key], year, 1)]
        if not candidates:
            return None
    if not year:
        return candidates[0] if len(candidates) == 1 else None
    exact = [r for r in candidates if r[year_key] == str(year)]
    if exact:
        return exact[0]
    for r in candidates:
        if _year_ok(r[year_key], year, 1):
            return r
    return None


def finalize(row):
    row["stars"] = stars(row["rating"])
    row["rating"] = fmt_rating(row["rating"])
    subjects = [s for s in split_multi(row["subject"]) if not re.fullmatch(r"\d{4}s", s)]
    row["subject"] = join_multi([decade(row["date"])] + subjects)
    if not row["format"]:
        row["format"] = "record"
    # a MUBI still replaces the plain record (a TMDB poster, if added, is kept)
    if row["mubi_id"] and (row["format"] == "record" or "mubicdn.net" in row["filename"]):
        row["format"] = "image/jpeg"
        row["filename"] = MUBI_STILL.format(row["mubi_id"])
    if not row["filename"] and row["format"] == "record":
        row["filename"] = row["letterboxd_url"] or row["mubi_url"]
    return row


def tmdb_ref(value):
    """A TMDB id from what you paste: a themoviedb.org link to a film or series, "123", or "tv:123"."""
    v = (value or "").strip()
    m = re.search(r"themoviedb\.org/(?:[a-z]{2}(?:-[A-Z]{2})?/)?(movie|tv)/(\d+)", v) or re.fullmatch(r"(?:(tv):)?(\d+)", v)
    if not m:
        sys.exit(f"Not a TMDB link or id: {v!r}. Paste a link like https://www.themoviedb.org/movie/12345.")
    return ("tv:" if m.group(1) == "tv" else "") + m.group(2)


def _is_tmdb_image(url):
    return "image.tmdb.org" in (url or "")


def logged_on(value):
    """Tidy a "logged on" list (the source column): known services get their usual spelling."""
    known = {"mubi": "MUBI", "letterboxd": "Letterboxd"}
    return join_multi(known.get(v.casefold(), v) for v in split_multi(value))


UNKNOWN_WATCH = "?"


def add_watch(row, date):
    """Record a viewing: "watched" holds the latest, "earlier_watches" every other date (newest first, then "?" for a rewatch of unknown date)."""
    earlier = split_multi(row["earlier_watches"])
    unknown = [d for d in earlier if d == UNKNOWN_WATCH][:1]   # "?" = an earlier viewing, date not known
    dates = {d for d in earlier + [row["watched"], date or ""] if d and d != UNKNOWN_WATCH}
    dates = sorted(dates, reverse=True)
    row["watched"] = dates[0] if dates else ""
    row["earlier_watches"] = join_multi(dates[1:] + unknown)


def unique_id(rows, title, year):
    base = slug(title, year)
    ids = {r["objectid"] for r in rows}
    oid, n = base, 2
    while oid in ids:
        oid, n = f"{base}-{n}", n + 1
    return oid


class Store:
    def __init__(self):
        self.movies = read_csv(MOVIES, MOVIE_FIELDS)
        self.watchlist = read_csv(WATCHLIST, WATCH_FIELDS)

    def save(self):
        for r in self.movies:
            finalize(r)
        self.movies.sort(key=lambda r: (r["watched"] or "0000", r["title"]), reverse=True)
        self.watchlist.sort(key=lambda r: (r["added"] or "0000", r["title"]), reverse=True)
        write_csv(MOVIES, self.movies, MOVIE_FIELDS)
        write_csv(WATCHLIST, self.watchlist, WATCH_FIELDS)

    def upsert_movie(self, rec, prefer_title=False, rewatch=False):
        """Merge a watched film into the collection. Returns 'added' or 'merged'."""
        row = find(self.movies, rec["title"], rec.get("date"))
        if row is None:
            row = {k: "" for k in MOVIE_FIELDS}
            row["objectid"] = unique_id(self.movies, rec["title"], rec.get("date"))
            self.movies.append(row)
            status = "added"
            prefer_title = True
        else:
            status = "merged"
        if prefer_title and rec.get("title"):
            row["title"] = rec["title"]
        for k in ("creator", "date", "location", "mubi_url", "mubi_id", "letterboxd_url", "tmdb_id"):
            if rec.get(k) and not row[k]:
                row[k] = rec[k]
        # keep the most recent rating
        if rec.get("rating") not in ("", None) and (
            row["rating"] == "" or (rec.get("rated_on") or "") >= row["rated_on"]
        ):
            row["rating"] = str(rec["rating"])
            row["rated_on"] = rec.get("rated_on") or row["rated_on"]
        # a film logged again by hand is a rewatch: keep both dates. Imports (MUBI rating dates and
        # the like) only move "watched" forward, so re-running them never invents a viewing.
        if rewatch:
            add_watch(row, rec.get("watched"))
        elif rec.get("watched") and rec["watched"] > row["watched"]:
            row["watched"] = rec["watched"]
        # keep every distinct review
        new_review = (rec.get("review") or "").strip()
        if new_review and new_review not in row["review"]:
            row["review"] = f"{row['review']}\n\n{new_review}".strip()
        row["subject"] = join_multi(split_multi(row["subject"]) + split_multi(rec.get("subject")))
        row["source"] = join_multi(split_multi(row["source"]) + split_multi(rec.get("source")))
        # a film you watched leaves the watchlist
        hit = find(self.watchlist, row["title"], row["date"], year_key="year")
        if hit:
            self.watchlist.remove(hit)
        return status


# ---------- title casing (MUBI exports titles in capitals) ----------

_MINOR = {"a", "an", "and", "as", "at", "but", "by", "for", "from", "in", "into", "nor", "of", "on", "or",
          "over", "the", "to", "up", "with", "vs", "vs.", "via", "per",
          "de", "la", "le", "les", "du", "des", "el", "los", "las", "di", "da", "del", "della", "y", "et",
          "und", "der", "die", "das", "von", "van", "en", "sa", "ng", "na", "o", "e"}
_UPPER = {"USA", "UK", "TV", "DJ", "FBI", "CIA", "NYC", "AI", "MV", "JLG", "XXY", "NBI", "AVP", "WR", "LSD",
          "SOS", "OK", "CEO", "BC", "NY", "DVD", "VHS", "MMS", "3D", "2D", "UFO", "CTE", "SABU", "S.O.N.S."}
_NOT_ROMAN = {"DI", "MI", "LI", "MIX", "DID", "MID", "DIM", "CIVIL", "LIVID", "MILD", "MIMIC", "DILL", "VIC",
              "LIV", "MIC", "VIM", "CID", "DC", "CD", "MD", "MC", "CC", "XL", "LID", "DIX"}
_ROMAN = re.compile(r"^(?=[MDCLXVI])M*(C[MD]|D?C{0,3})(X[CL]|L?X{0,3})(I[XV]|V?I{0,3})$")


def _cap(word):
    """Capitalise one word, handling hyphens, slashes and French/Italian elision (L'atalante -> L'Atalante)."""
    def one(part):
        m = re.match(r"^([^\w]*)(\w)(.*)$", part, re.UNICODE)
        if not m:
            return part
        head, first, rest = m.groups()
        el = re.match(r"^(['’])(\w)(.*)$", rest)
        if first.lower() in ("l", "d") and el:          # l'eclisse, d'or
            return head + first.upper() + el.group(1) + el.group(2).upper() + el.group(3)
        return head + first.upper() + rest
    return "-".join("/".join(one(p) for p in h.split("/")) for h in word.split("-"))


def smart_title(title):
    """Title-case a title that is entirely in capitals; leave anything else alone."""
    if not title or title != title.upper() or not re.search(r"[A-Z]{2}", title):
        return title
    words = title.split(" ")
    out = []
    for i, w in enumerate(words):
        core = re.sub(r"^[^\w.]+|[^\w.]+$", "", w)
        if core in _UPPER or all(c in _UPPER for c in core.split("/")) or re.fullmatch(r"(?:[A-Z]\.){2,}[A-Z]?\.?", core) or (
                _ROMAN.match(core) and len(core) > 1 and core not in _NOT_ROMAN):
            out.append(w)
            continue
        lw = w.lower()
        if re.fullmatch(r"\W*\d+(st|nd|rd|th|s)?\W*", lw):     # 5th, 1970s
            out.append(lw)
            continue
        if re.search(r"\d", core) and re.search(r"[a-z]", lw):   # 3D, 2046
            out.append(w)
            continue
        prev = words[i - 1] if i else ""
        starts_clause = i == 0 or prev.endswith((":", "-", "—", "!", "?", ".", "(", "[")) or w.startswith(("(", "["))
        if not starts_clause and i != len(words) - 1 and re.sub(r"[^\w.]", "", lw) in _MINOR:
            out.append(lw)
            continue
        if i and re.match(r"^d['’]\w", lw):                       # Âge d'Or
            out.append("d" + lw[1] + _cap(lw[2:]))
            continue
        out.append(_cap(lw))
    return " ".join(out)


# ---------- commands ----------

def cmd_import_mubi(args):
    store = Store()
    counts = {"added": 0, "merged": 0}
    with open(args.csv, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    ids = _mubi_ids(args.ids, rows) if args.ids else [""] * len(rows)
    for r, mubi_id in zip(rows, ids):
        director = re.sub(r"\s*&\s*\d+\s+more$", "", r["Director"]).strip()
        rec = {
            "title": r["Title"],
            "creator": join_multi([d.strip() for d in director.split(",")]),
            "date": r["Year"],
            "location": r["Country"],
            "rating": r["Rating (out of 5)"],
            "rated_on": r["Date Rated"],
            "watched": r["Date Rated"],  # MUBI only records when you rated
            "review": r["Review"],
            "mubi_url": r["MUBI URL"],
            "mubi_id": r.get("MUBI Film ID") or mubi_id,
            "source": "MUBI",
        }
        counts[store.upsert_movie(rec)] += 1
    store.save()
    print(f"MUBI: {counts['added']} added, {counts['merged']} merged. Total films: {len(store.movies)}")


def _mubi_ids(path, rows):
    """MUBI film IDs, one per row of the ratings CSV, in the same order."""
    with open(path) as f:
        ids = f.read().split()
    if len(ids) != len(rows):
        sys.exit(f"{path} has {len(ids)} IDs but the CSV has {len(rows)} films")
    return ids


def cmd_mubi_stills(args):
    """Attach MUBI film IDs (and so film stills) to films already in the log."""
    with open(args.csv, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    by_url = {r["MUBI URL"]: i for r, i in zip(rows, _mubi_ids(args.ids, rows))}
    store = Store()
    n = 0
    for m in store.movies:
        mubi_id = by_url.get(m["mubi_url"])
        if mubi_id:
            m["mubi_id"] = mubi_id
            n += 1
    store.save()
    print(f"MUBI stills: {n} of {len(store.movies)} films now have an image.")


def _lb_files(path):
    """Yield (name, text) for the CSVs in a Letterboxd export zip or folder."""
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                if name.endswith(".csv") and "/" not in name.strip("/"):
                    yield name, z.read(name).decode("utf-8-sig")
    else:
        for name in os.listdir(path):
            if name.endswith(".csv"):
                with open(os.path.join(path, name), encoding="utf-8-sig") as f:
                    yield name, f.read()


def _clean_director(text, year=""):
    """MUBI cards show e.g. 'ANDY WARHOL 1963' or 'A, B 2001': drop the year, fix capitals, ';'-separate."""
    t = re.sub(r"\s*\b(18|19|20)\d\d\s*$", "", (text or "").strip())
    names = [n.strip() for n in re.split(r",|&| and ", t) if n.strip()]
    return join_multi(smart_title(n.upper()) if n == n.upper() else n for n in names)


def cmd_import_mubi_watchlist(args):
    """Add films from a MUBI watchlist CSV (title,year,director,mubi_url) that aren't watched or listed yet."""
    store = Store()
    by_url = {m["mubi_url"].rstrip("/").split("/films/")[-1]: m for m in store.movies if m["mubi_url"]}
    wl_urls = {w["mubi_url"].rstrip("/").split("/films/")[-1] for w in store.watchlist if w["mubi_url"]}
    with open(args.csv, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    added, seen, listed = [], [], 0
    today = dt.date.today().isoformat()
    for r in rows:
        raw = (r.get("title") or "").strip()
        title = smart_title(raw.upper()) if raw == raw.lower() else smart_title(raw)   # slug-style titles
        year = (r.get("year") or "").strip()
        url = (r.get("mubi_url") or "").strip()
        slug = url.rstrip("/").split("/films/")[-1] if url else ""
        watched = by_url.get(slug) if slug else None
        if watched is None and title:
            watched = find(store.movies, title, year)
        if watched is not None:
            seen.append(f"{watched['title']} ({watched['date']})")
            continue
        if (slug and slug in wl_urls) or find(store.watchlist, title, year, year_key="year"):
            hit = find(store.watchlist, title, year, year_key="year")
            if hit is not None and url and not hit["mubi_url"]:
                hit["mubi_url"] = url          # remember the MUBI page for a film already listed
            listed += 1
            continue
        store.watchlist.append({k: "" for k in WATCH_FIELDS} | {
            "title": title, "year": year, "director": _clean_director(r.get("director"), year),
            "added": args.date or today, "note": args.note or "", "mubi_url": url})
        wl_urls.add(slug)
        added.append(f"{title} ({year})" if year else title)
    if not args.dry_run:
        store.save()
    print(f"MUBI watchlist: {len(rows)} films read.")
    print(f"  {len(seen)} already watched (skipped)")
    print(f"  {listed} already on the watchlist")
    print(f"  {len(added)} {'would be ' if args.dry_run else ''}added")
    if args.verbose:
        for t in added:
            print(f"    + {t}")
        for t in seen:
            print(f"    = watched: {t}")
    if added and not args.dry_run:
        print("Next: TMDB_API_KEY=... python3 scripts/movielog.py enrich --watchlist   (directors, countries, stills)")


def cmd_set_tmdb(args):
    """Point a watchlist film (or, with --log, a logged film) at a specific TMDB entry; "tv:ID" for series."""
    store = Store()
    rows, key = (store.movies, "date") if args.log else (store.watchlist, "year")
    row = find(rows, args.title, args.year, year_key=key)
    if row is None:
        sys.exit(f"“{args.title}” not found{' in the log' if args.log else ' on the watchlist'} (add --year?).")
    row["tmdb_id"] = args.id
    if not args.log:
        # "-" keeps enrich from filling a running time (e.g. one part of a longer film)
        row.update(image="", country="", runtime="-" if args.no_runtime else "")
    store.save()
    print(f"“{row['title']}” now points at TMDB {args.id}. Run enrich{' --watchlist' if not args.log else ''} to fetch its details.")


def cmd_check_watchlist(args):
    """Take films off the watchlist that are already in the log (same TMDB id, MUBI page, or title and year)."""
    store = Store()
    slug = lambda u: (u or "").rstrip("/").split("/films/")[-1] if u else ""
    by_tmdb = {m["tmdb_id"]: m for m in store.movies if m["tmdb_id"]}
    by_mubi = {slug(m["mubi_url"]): m for m in store.movies if m["mubi_url"]}
    found = []
    for w in store.watchlist:
        m, how = None, ""
        if w["tmdb_id"] and w["tmdb_id"] in by_tmdb:
            m, how = by_tmdb[w["tmdb_id"]], "TMDB id"
        elif w["mubi_url"] and slug(w["mubi_url"]) in by_mubi:
            m, how = by_mubi[slug(w["mubi_url"])], "MUBI page"
        else:
            m = find(store.movies, w["title"], w["year"])
            how = "title and year" if m else ""
        if m is not None:
            found.append((w, m, how))
    for w, m, how in found:
        print(f"  {w['title']} ({w['year']})  =  watched {m['watched']} as “{m['title']}” ({m['date']})  [{how}]")
    if not args.dry_run:
        for w, _, _ in found:
            store.watchlist.remove(w)
        store.save()
    print(f"{len(found)} watchlist films are already in the log"
          + (" (dry run: nothing changed)." if args.dry_run else f"; removed. Watchlist now {len(store.watchlist)} films."))


def cmd_import_letterboxd(args):
    files = dict(_lb_files(args.export))
    if not files:
        sys.exit("No CSV files found. Point this at the Letterboxd export .zip or its unzipped folder.")
    store = Store()
    counts = {"added": 0, "merged": 0}

    def rows(name):
        return list(csv.DictReader(io.StringIO(files.get(name, ""))))

    def base(r):
        return {"title": r["Name"], "date": r["Year"], "letterboxd_url": r.get("Letterboxd URI", ""),
                "source": "Letterboxd"}

    # films with a real watch date in the diary or reviews
    dated = {(norm(r["Name"]), r["Year"]) for n in ("diary.csv", "reviews.csv") for r in rows(n)
             if r.get("Watched Date")}

    # watched.csv: every film marked watched; Date is when it was logged
    for r in rows("watched.csv"):
        rec = base(r)
        # Date here is when the film was logged, not watched: use it only for films new to the log
        # that have no diary date
        if not store_has(store, rec) and (norm(r["Name"]), r["Year"]) not in dated:
            rec["watched"] = r["Date"]
        counts[store.upsert_movie(rec, prefer_title=True)] += 1
    # ratings.csv: current rating per film
    for r in rows("ratings.csv"):
        rec = base(r)
        rec.update(rating=r["Rating"], rated_on=r["Date"])
        counts[store.upsert_movie(rec, prefer_title=True)] += 1
    # diary.csv and reviews.csv: actual watch dates, tags, reviews
    for name in ("diary.csv", "reviews.csv"):
        for r in rows(name):
            rec = base(r)
            rec["watched"] = r.get("Watched Date") or r["Date"]
            rec["subject"] = "; ".join(t.strip() for t in (r.get("Tags") or "").split(",") if t.strip())
            rec["review"] = r.get("Review", "")
            # the diary URI points at the diary entry, not the film page; don't overwrite
            if store_has(store, rec):
                rec.pop("letterboxd_url")
            counts[store.upsert_movie(rec, prefer_title=True)] += 1

    wl_added = 0
    for r in rows("watchlist.csv"):
        if find(store.movies, r["Name"], r["Year"]):
            continue
        if find(store.watchlist, r["Name"], r["Year"], year_key="year"):
            continue
        store.watchlist.append({"title": r["Name"], "year": r["Year"], "director": "",
                                "added": r["Date"], "note": "",
                                "letterboxd_url": r.get("Letterboxd URI", ""), "mubi_url": "",
                                "tmdb_id": ""})
        wl_added += 1
    store.save()
    print(f"Letterboxd: {counts['added']} new films, {counts['merged']} records merged into existing films, "
          f"{wl_added} added to watchlist.")
    print(f"Total films: {len(store.movies)}, watchlist: {len(store.watchlist)}")
    missing = sum(1 for m in store.movies if not m["creator"])
    if missing:
        print(f"{missing} films have no director/country (Letterboxd exports don't include them). "
              "Run `enrich` with a TMDB API key to fill them in.")


def _minutes(value):
    """A running time as whole minutes ("97", "1h 37m", "1:37" or "97 min"); "" if none. Exits on nonsense."""
    v = str(value or "").strip().lower()
    if not v:
        return ""
    if v == "-":
        return "-"                                 # known to have no single running time
    if m := re.fullmatch(r"(\d+)\s*(?:m|min|mins|minutes)?", v):
        mins = int(m.group(1))
    elif m := (re.fullmatch(r"(\d+)\s*h(?:ours?|rs?)?\s*(?:(\d+)\s*(?:m|min|mins|minutes)?)?", v)
               or re.fullmatch(r"(\d+):(\d{1,2})", v)):
        mins = int(m.group(1)) * 60 + int(m.group(2) or 0)
    else:
        sys.exit(f"Running time “{value}” is not a number of minutes.")
    if not 0 < mins <= 1500:
        sys.exit(f"Running time “{value}” is out of range (1 to 1500 minutes).")
    return str(mins)


def store_has(store, rec):
    return find(store.movies, rec["title"], rec.get("date")) is not None


def cmd_want(args):
    store = Store()
    if find(store.movies, args.title, args.year):
        print(f"Note: you've already logged “{args.title}” as watched.")
    if find(store.watchlist, args.title, args.year, year_key="year"):
        sys.exit(f"“{args.title}” is already on the watchlist.")
    store.watchlist.append({"title": args.title, "year": args.year or "", "director": args.director or "",
                            "added": dt.date.today().isoformat(), "note": args.note or "",
                            "letterboxd_url": args.url or "", "mubi_url": args.mubi or "", "tmdb_id": tmdb_ref(args.tmdb) if args.tmdb else "",
                            "runtime": _minutes(args.runtime), "image": args.image or "",
                            "type": "tv" if args.type == "tv" else ""})
    store.save()
    print(f"Added “{args.title}” to the {'TV ' if args.type == 'tv' else ''}watchlist ({len(store.watchlist)} titles).")


def cmd_unwant(args):
    store = Store()
    hit = find(store.watchlist, args.title, args.year, year_key="year")
    if not hit:
        sys.exit(f"“{args.title}” is not on the watchlist (add --year if there are several).")
    store.watchlist.remove(hit)
    store.save()
    print(f"Removed “{hit['title']}” from the watchlist.")


def _watched_series(store, wl, args):
    """Move a series from the watchlist to the TV page's list (_data/tv.csv), outside the film log."""
    shows = read_csv(TV, MOVIE_FIELDS)
    row = {k: "" for k in MOVIE_FIELDS}
    rating = args.rating if args.rating is not None else ""
    image = args.image or wl["image"]
    row.update({
        "objectid": unique_id(shows, wl["title"], wl["year"]), "title": wl["title"], "date": wl["year"],
        "creator": args.director or wl["director"], "location": args.country or wl["country"],
        "rating": fmt_rating(rating), "stars": stars(rating), "rated_on": args.date if rating != "" else "",
        "watched": args.date, "review": args.review or "", "subject": args.tags or "",
        "format": "image/jpeg" if image else "record", "filename": image,
        "mubi_url": args.mubi or wl["mubi_url"], "letterboxd_url": args.url or wl["letterboxd_url"],
        "tmdb_id": tmdb_ref(args.tmdb) if args.tmdb else wl["tmdb_id"],
        "source": logged_on(args.logged_on) or "movielog", "runtime": _minutes(args.runtime) or wl["runtime"],
    })
    store.watchlist.remove(wl)
    write_csv(TV, [row] + shows, MOVIE_FIELDS)
    store.save()
    print(f"Logged “{wl['title']}” on the TV page and removed it from the watchlist.")


def cmd_watched(args):
    store = Store()
    wl = find(store.watchlist, args.title, args.year, year_key="year")
    if wl and wl["type"] == "tv":
        return _watched_series(store, wl, args)
    year = args.year or (wl["year"] if wl else "")
    rec = {"title": args.title, "date": year, "creator": args.director or (wl["director"] if wl else ""),
           "location": args.country or (wl["country"] if wl else ""), "tmdb_id": wl["tmdb_id"] if wl else "", "rating": args.rating if args.rating is not None else "",
           "rated_on": args.date, "watched": args.date, "review": args.review or "",
           "subject": args.tags or "", "letterboxd_url": args.url or (wl["letterboxd_url"] if wl else ""),
           "source": logged_on(args.logged_on) or "movielog"}
    status = store.upsert_movie(rec, prefer_title=True, rewatch=True)
    row = find(store.movies, args.title, year)
    if row is not None and args.mubi and args.mubi != row["mubi_url"]:
        if not _mubi_slug(args.mubi):
            sys.exit(f"Not a MUBI film link: {args.mubi!r}.")
        row["mubi_url"], row["mubi_id"] = args.mubi, ""
        if "mubicdn.net" in row["filename"] and not args.image:
            row["filename"], row["format"] = "", "record"
    if row is not None and args.tmdb:
        new = tmdb_ref(args.tmdb)
        if new != row["tmdb_id"] and _is_tmdb_image(row["filename"]) and not args.image:
            row["filename"], row["format"] = "", "record"      # the enrich workflow fetches the right still
        row["tmdb_id"] = new
    if row is not None:
        runtime = _minutes(args.runtime) or (wl["runtime"] if wl else "")
        if runtime:
            row["runtime"] = runtime
    if args.image and row is not None:             # a photo you chose wins over any other picture
        row["filename"], row["format"] = args.image, "image/jpeg"
    elif wl and wl.get("image"):                   # keep the still found for the watchlist
        if row is not None and "image" not in (row["format"] or "") and not row["mubi_id"]:
            row["filename"], row["format"] = wl["image"], "image/jpeg"
    store.save()
    print(f"{'Logged' if status == 'added' else 'Updated'} “{args.title}”"
          f"{' and removed it from the watchlist' if wl else ''}.")


def cmd_set_image(args):
    """Give a film in the log (or, failing that, the watchlist) a picture of your choosing."""
    if not re.match(r"https?://", args.url):
        sys.exit("The image must be an http(s) URL.")
    store = Store()
    row = None if args.watchlist else find(store.movies, args.title, args.year)
    if row is not None:
        row["filename"], row["format"] = args.url, "image/jpeg"
        where = "log"
    else:
        row = find(store.watchlist, args.title, args.year, year_key="year")
        if row is None:
            sys.exit(f"“{args.title}” is in neither the log nor the watchlist (add --year if there are several).")
        row["image"] = args.url
        where = "watchlist"
    store.save()
    print(f"Set the picture for “{row['title']}” in the {where}.")


# edit flag -> column, per file. An empty value ("") clears the field.
EDIT_LOG = {"set_title": "title", "set_year": "date", "director": "creator", "country": "location",
            "rating": "rating", "watched": "watched", "review": "review", "tags": "subject",
            "url": "letterboxd_url", "image": "filename", "runtime": "runtime", "logged_on": "source", "tmdb": "tmdb_id", "mubi": "mubi_url"}
EDIT_WATCH = {"set_title": "title", "set_year": "year", "director": "director", "country": "country",
              "runtime": "runtime", "note": "note", "url": "letterboxd_url", "image": "image", "tmdb": "tmdb_id", "mubi": "mubi_url"}


def cmd_edit(args):
    """Overwrite fields of a film in the log (default) or on the watchlist."""
    store = Store()
    fields = EDIT_WATCH if args.watchlist else EDIT_LOG
    given = {k: v.strip() for k in set(EDIT_LOG) | set(EDIT_WATCH) if (v := getattr(args, k)) is not None}
    wrong = [k for k in given if k not in fields]
    if wrong:
        sys.exit(f"Not a {'watchlist' if args.watchlist else 'log'} field: "
                 + ", ".join("--" + k.replace("_", "-") for k in wrong))
    if not given:
        sys.exit("Nothing to change: give at least one field, e.g. --director \"Name\".")
    if args.watchlist:
        row = find(store.watchlist, args.title, args.year, year_key="year")
    elif args.id:
        row = next((m for m in store.movies if m["objectid"] == args.id), None)
    else:
        row = find(store.movies, args.title, args.year)
    if row is None:
        sys.exit(f"“{args.title}” is not in the {'watchlist' if args.watchlist else 'log'} (add --year or --id).")
    if given.get("set_year") and not re.fullmatch(r"\d{4}", given["set_year"]):
        sys.exit("--set-year must be four digits.")
    if given.get("rating"):
        try:
            r = float(given["rating"])
        except ValueError:
            sys.exit("--rating must be a number.")
        if not (0.5 <= r <= 5 and (r * 2).is_integer()):
            sys.exit("--rating must be 0.5 to 5 in half steps.")
        if not row["rated_on"]:
            row["rated_on"] = dt.date.today().isoformat()
    if given.get("runtime"):
        given["runtime"] = _minutes(given["runtime"])
    if "logged_on" in given:
        given["logged_on"] = logged_on(given["logged_on"])
        if not given["logged_on"]:
            sys.exit("--logged-on can't be empty: say where the film was logged, e.g. MUBI or \"Film log 2016\".")
    if given.get("tmdb"):
        given["tmdb"] = tmdb_ref(given["tmdb"])
        if given["tmdb"] != row["tmdb_id"]:
            # a different TMDB entry: drop what came from the old one, so the enrich workflow refills it
            img = "image" if args.watchlist else "filename"
            if "image" not in given and _is_tmdb_image(row[img]):
                row[img] = ""
                if not args.watchlist:
                    row["format"] = "record"
            if args.watchlist and "runtime" not in given and row["runtime"] != "-":
                row["runtime"] = ""
    if "mubi" in given:
        if given["mubi"] and not _mubi_slug(given["mubi"]):
            sys.exit(f"Not a MUBI film link: {given['mubi']!r}. Paste a link like https://mubi.com/films/…")
        if not args.watchlist and given["mubi"] != row["mubi_url"]:
            row["mubi_id"] = ""                  # the links step finds the new film's id
            if "mubicdn.net" in row["filename"] and "image" not in given:
                row["filename"], row["format"] = "", "record"
    if given.get("watched") and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", given["watched"]):
        sys.exit("--watched must be YYYY-MM-DD.")
    for k, v in given.items():
        col = fields[k]
        if col == "rating" and not v:
            row["rated_on"] = ""
        if not args.watchlist and col == "filename":
            row["format"] = "image/jpeg" if v else ""
        row[col] = v
    store.save()
    print(f"Updated “{row['title']}” in the {'watchlist' if args.watchlist else 'log'}: "
          + ", ".join(k.replace("set_", "") for k in given) + ".")


def tmdb(path, key, **params):
    params["api_key"] = key
    url = f"https://api.themoviedb.org/3/{path}?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(url, timeout=20) as resp:
        return json.load(resp)


def _has_image(m):
    return "image" in (m["format"] or "")


def _pick(results, year, title):
    """Choose the search result with the same title (or original title) and a release year within 1."""
    want = {norm(title), loose(title)}
    for r in results:
        names = {norm(r.get("title")), norm(r.get("original_title")),
                 loose(r.get("title") or ""), loose(r.get("original_title") or "")}
        if not want & names:
            continue
        ry = (r.get("release_date") or "")[:4]
        if not year or (ry.isdigit() and abs(int(ry) - int(year)) <= 1):
            return r
    return None


def _country(d):
    """Main country of a TMDB film: its origin country if given (production countries are alphabetical)."""
    prod = d.get("production_countries") or []
    names = {c.get("iso_3166_1"): c.get("name") for c in prod}
    for code in d.get("origin_country") or []:
        if names.get(code):
            return names[code]
    return prod[0]["name"] if prod else ""


def _compact(t):
    return re.sub(r"[^a-z0-9]", "", norm(t))


def _pick_loose(results, year, title):
    """Second chance for titles mangled in exports: same letters ignoring punctuation (year within 3),
    or one title a shortened form of the other ("Intolerance" / "Intolerance: Love's Struggle…") with the same year."""
    want = _compact(title)
    yr = int(year) if str(year).isdigit() else None
    def ry(r):
        d = (r.get("release_date") or "")[:4]
        return int(d) if d.isdigit() else None
    for r in results:
        names = {_compact(r.get("title")), _compact(r.get("original_title"))}
        if want in names and (yr is None or (ry(r) and abs(ry(r) - yr) <= 3)):
            return r, "same"
    if yr is not None and len(want) >= 6:
        for r in results:
            if not ry(r) or abs(ry(r) - yr) > 1:
                continue
            for n in (_compact(r.get("title")), _compact(r.get("original_title"))):
                if len(n) >= 6 and (n.startswith(want) or want.startswith(n)):
                    return r, "prefix"
    return None, ""


def _same_director(a_names, b_names):
    """True if two director lists plausibly name the same person: a shared name part
    ("Quay Brothers" / "Stephen Quay") or near-identical surnames ("Khutsiev" / "Khutsiyev")."""
    import difflib
    parts = lambda names: {_compact(t) for n in names for t in n.replace("-", " ").split() if len(_compact(t)) >= 3}
    last = lambda names: [_compact(n.split()[-1]) for n in names if n.split()]
    if parts(a_names) & parts(b_names) - {"brothers", "the", "and"}:
        return True
    return any(difflib.SequenceMatcher(None, x, y).ratio() >= .8 for x in last(a_names) for y in last(b_names))


def _tv_as_movie(r):
    """Give a TMDB TV search result the field names of a film result."""
    return dict(r, title=r.get("name"), original_title=r.get("original_name"), release_date=r.get("first_air_date"))


def _tmdb_details(key, ref):
    """Details for a TMDB film ("123") or TV entry ("tv:123"), with TV fields renamed to match films."""
    if not str(ref).startswith("tv:"):
        return tmdb(f"movie/{ref}", key, append_to_response="credits")
    d = tmdb(f"tv/{ref[3:]}", key, append_to_response="aggregate_credits")
    crew = d.get("aggregate_credits", {}).get("crew", [])
    directors = [c["name"] for c in crew if any(j.get("job") == "Director" for j in c.get("jobs", []))]
    directors = directors or [c["name"] for c in d.get("created_by", [])]
    per_episode = (d.get("episode_run_time") or [0])[0] or 0
    total = per_episode * (d.get("number_of_episodes") or 0)
    return dict(d, title=d.get("name"), original_title=d.get("original_name"), release_date=d.get("first_air_date"),
                runtime=total if 0 < total <= 1200 else None,   # TMDB episode lengths are often unreliable
                credits={"crew": [{"job": "Director", "name": n} for n in directors]})


def _watchlist_candidates(key, w):
    """TMDB matches for a watchlist film, best first: strict film match, looser film match, then TV."""
    year = w["year"] if w["year"].isdigit() else ""
    seen, out = set(), []
    def add(ref, how, hit):
        if ref not in seen:
            seen.add(ref)
            out.append((ref, how, hit))
    for params in ({"query": w["title"], "year": year} if year else None, {"query": w["title"]}):
        if params:
            hit = _pick(tmdb("search/movie", key, **params).get("results") or [], year, w["title"])
            if hit:
                add(str(hit["id"]), "exact", hit)
    queries = [w["title"]]
    short = re.split(r"\s+(?:part|pt)\s+\d", w["title"], flags=re.I)[0]
    if short != w["title"]:
        queries.append(short)
    if len(w["title"].split()) > 4:
        queries.append(" ".join(w["title"].split()[:4]))
    for q in queries:
        for params in ({"query": q, "year": year} if year else None, {"query": q}):
            if params:
                hit, how = _pick_loose(tmdb("search/movie", key, **params).get("results") or [], year, w["title"])
                if hit:
                    add(str(hit["id"]), how, hit)
    for params in ({"query": w["title"], "first_air_date_year": year} if year else None, {"query": w["title"]}):
        if params:
            res = [_tv_as_movie(r) for r in tmdb("search/tv", key, **params).get("results") or []]
            hit, how = _pick(res, year, w["title"]), "exact"
            if not hit:
                hit, how = _pick_loose(res, year, w["title"])
            if hit:
                add("tv:" + str(hit["id"]), "TV " + how, hit)
    return out


def _enrich_watchlist(store, key, args):
    """Fill director, country, running time and a still for watchlist films from TMDB."""
    todo = [w for w in store.watchlist if args.all or not (w["tmdb_id"] and w["image"])]
    if args.limit:
        todo = todo[: args.limit]
    done, missed = 0, []
    for w in todo:
        try:
            if w["tmdb_id"]:
                d, chosen = _tmdb_details(key, w["tmdb_id"]), w["tmdb_id"]
            else:
                d = chosen = None
                rejected = []
                for ref, how, hit in _watchlist_candidates(key, w):
                    if w["type"] == "tv" and not ref.startswith("tv:"):
                        continue                      # a series never matches a film of the same name
                    det = _tmdb_details(key, ref)
                    dirs = [c["name"] for c in det.get("credits", {}).get("crew", []) if c.get("job") == "Director"]
                    # a new match must agree with the director we already know (e.g. from MUBI)
                    if w["director"] and dirs and not _same_director(split_multi(w["director"]), dirs):
                        rejected.append(f"“{det.get('title')}” by {', '.join(dirs)}")
                        continue
                    d, chosen = det, ref
                    if args.verbose and how != "exact":
                        print(f"  {how} match: {w['title']} ({w['year']}) -> {det.get('title')} ({(det.get('release_date') or '')[:4]})")
                    break
                if d is None:
                    missed.append(f"{w['title']} ({w['year']})" + (f" - rejected {'; '.join(rejected)}" if rejected else ""))
                    continue
        except Exception as e:  # network or API error: skip this film
            print(f"  error for {w['title']}: {type(e).__name__}")
            continue
        w["tmdb_id"] = chosen
        if d.get("title") and _compact(d["title"]) == _compact(w["title"]) and d["title"] != w["title"]:
            w["title"] = d["title"]               # same title, TMDB's punctuation and casing
        directors = [c["name"] for c in d.get("credits", {}).get("crew", []) if c.get("job") == "Director"]
        if directors and not (w["type"] == "tv" and w["director"]):   # keep a series' creator
            w["director"] = join_multi(directors)
        if not w["country"] or args.all:
            w["country"] = _country(d) or w["country"]
        if d.get("runtime") and not w["runtime"]:
            w["runtime"] = str(d["runtime"])
        if not w["year"] and d.get("release_date"):
            w["year"] = d["release_date"][:4]
        if not w["image"]:
            if d.get("backdrop_path"):
                w["image"] = f"https://image.tmdb.org/t/p/w780{d['backdrop_path']}"
            elif d.get("poster_path"):
                w["image"] = f"https://image.tmdb.org/t/p/w342{d['poster_path']}"
        if args.verbose:
            print(f"  {w['title']} ({w['year']}) -> {d.get('title')} | {w['director']} | {w['country']} | {w['runtime']} min")
        done += 1
    store.save()
    print(f"Watchlist: enriched {done} of {len(todo)} films.")
    for t in missed:
        print(f"  not found: {t}")


def cmd_stills(args):
    """Give log films that have a TMDB id but no picture a TMDB still (a poster if there is no still).
    Films with a MUBI id already show MUBI's still; films with neither id are left to `match`."""
    key = os.environ.get("TMDB_API_KEY")
    if not key:
        sys.exit("Set TMDB_API_KEY (free at https://www.themoviedb.org/settings/api) and run again.")
    store = Store()
    todo = [m for m in store.movies if m["tmdb_id"] and not m["mubi_id"] and not _has_image(m)]
    done, missed = 0, []
    for m in todo:
        try:
            d = _tmdb_details(key, m["tmdb_id"])
        except Exception as e:
            print(f"  TMDB error for {m['title']}: {type(e).__name__}")
            continue
        path = d.get("backdrop_path") or d.get("poster_path")
        if not path:
            missed.append(f"{m['title']} ({m['date']})")
            continue
        size = "w780" if path == d.get("backdrop_path") else "w342"
        m["filename"], m["format"] = f"https://image.tmdb.org/t/p/{size}{path}", "image/jpeg"
        if d.get("runtime") and not m["runtime"]:
            m["runtime"] = str(d["runtime"])
        done += 1
    store.save()
    print(f"Stills: added {done} of {len(todo)} log films with a TMDB id and no picture.")
    for t in missed:
        print(f"  TMDB has no picture for: {t}")


def _tv_parts(title):
    """("Show", season, first episode) from a tv.csv title such as "Show: Season 4, Episodes 8-12"."""
    m = re.match(r"(.+?):\s*(?:Season\s+(\d+))?(?:,?\s*Episodes?\s+(\d+).*)?$", title, re.I)
    if not m or not (m.group(2) or m.group(3)):
        return title, "", ""
    return m.group(1), m.group(2) or "1", m.group(3) or ""


def _tv_find(key, show, row):
    """TMDB id of a series with exactly this name, begun by the entry's year; "" when unsure."""
    want = {norm(show), loose(show)}
    hits = [r for r in tmdb("search/tv", key, query=show).get("results") or []
            if want & {norm(r.get("name")), norm(r.get("original_name")), loose(r.get("name") or "")}
            and (not row["date"] or (r.get("first_air_date") or "9999")[:4] <= row["date"])]
    if len(hits) > 1:                               # several shows of that name: the year must settle it
        hits = [r for r in hits if (r.get("first_air_date") or "")[:4] == row["date"]]
    return str(hits[0]["id"]) if len(hits) == 1 else ""


def cmd_tv_stills(args):
    """Pictures for the series and episodes in _data/tv.csv, from TMDB: a still of the (first) episode,
    else the series' own still or poster. Only fills entries that have no picture."""
    key = os.environ.get("TMDB_API_KEY")
    if not key:
        sys.exit("Set TMDB_API_KEY (free at https://www.themoviedb.org/settings/api) and run again.")
    shows = read_csv(TV, MOVIE_FIELDS)
    todo = [r for r in shows if not _has_image(r)]
    done, missed, found = 0, [], {}
    for r in todo:
        show, season, episode = _tv_parts(r["title"])
        try:
            if not r["tmdb_id"]:
                if show not in found:
                    found[show] = _tv_find(key, show, r)
                if not found[show]:
                    missed.append(f"{r['title']} (no sure match for the series)")
                    continue
                r["tmdb_id"] = "tv:" + found[show]
            ref, path, size = r["tmdb_id"][3:], "", "w780"
            if episode:
                try:
                    path = tmdb(f"tv/{ref}/season/{season}/episode/{episode}", key).get("still_path") or ""
                except urllib.error.HTTPError as e:
                    if e.code != 404:                # numbered differently on TMDB: use the series' picture
                        raise
            if not path:
                d = tmdb(f"tv/{ref}", key)
                path = d.get("backdrop_path") or d.get("poster_path") or ""
                size = "w780" if d.get("backdrop_path") else "w342"
        except Exception as e:  # network or API error: try again next time
            print(f"  TMDB error for {r['title']}: {type(e).__name__}")
            continue
        if not path:
            missed.append(f"{r['title']} (no picture on TMDB)")
            continue
        r["filename"], r["format"] = f"https://image.tmdb.org/t/p/{size}{path}", "image/jpeg"
        done += 1
    write_csv(TV, shows, MOVIE_FIELDS)
    print(f"TV: added {done} of {len(todo)} missing pictures.")
    for t in missed:
        print(f"  none for: {t}")


def cmd_enrich(args):
    key = os.environ.get("TMDB_API_KEY")
    if not key:
        sys.exit("Set TMDB_API_KEY (free at https://www.themoviedb.org/settings/api) and run again.")
    if args.watchlist:
        return _enrich_watchlist(Store(), key, args)
    want_img = args.posters or args.stills
    store = Store()
    todo = [m for m in store.movies
            if args.all or not (m["creator"] and m["location"]) or (want_img and not _has_image(m))]
    if args.limit:
        todo = todo[: args.limit]
    done, missed = 0, []
    for m in todo:
        try:
            if m["tmdb_id"]:
                movie_id = m["tmdb_id"]
            else:
                year = m["date"] if m["date"].isdigit() else ""
                hit = None
                if year:
                    hit = _pick(tmdb("search/movie", key, query=m["title"], year=year).get("results") or [], year, m["title"])
                if not hit:
                    hit = _pick(tmdb("search/movie", key, query=m["title"]).get("results") or [], year, m["title"])
                if not hit:
                    missed.append(f"{m['title']} ({m['date']})")
                    continue
                movie_id = hit["id"]
            d = tmdb(f"movie/{movie_id}", key, append_to_response="credits")
        except Exception as e:  # network or API error: skip this film
            print(f"  error for {m['title']}: {type(e).__name__}")
            continue
        m["tmdb_id"] = str(movie_id)
        directors = [c["name"] for c in d.get("credits", {}).get("crew", []) if c.get("job") == "Director"]
        if directors and not m["creator"]:
            m["creator"] = join_multi(directors)
        if not m["location"]:
            m["location"] = _country(d)
        if not m["date"] and d.get("release_date"):
            m["date"] = d["release_date"][:4]
        # never replace a MUBI still; only fill films that have no picture
        if want_img and not m["mubi_id"] and not _has_image(m):
            path = (args.stills and d.get("backdrop_path")) or d.get("poster_path") or d.get("backdrop_path")
            if path:
                size = "w780" if path == d.get("backdrop_path") else "w342"
                m["filename"] = f"https://image.tmdb.org/t/p/{size}{path}"
                m["format"] = "image/jpeg"
        if args.verbose:
            print(f"  {m['title']} ({m['date']}) -> {d.get('title')} ({(d.get('release_date') or '')[:4]}) "
                  f"| {m['creator']} | {m['location']} | {'img' if _has_image(m) else 'no img'}")
        done += 1
        if done % 25 == 0:
            store.save()
            print(f"  {done}/{len(todo)}")
    store.save()
    print(f"Enriched {done} of {len(todo)} films.")
    if missed:
        print(f"Not found on TMDB ({len(missed)}):")
        for t in missed:
            print(f"  {t}")


# ---------- running times ----------
# Wikidata needs no key. Its films carry TMDB (P4947), MUBI (P7299) and Letterboxd (P6127) ids,
# and a duration (P2047) that the query service also gives normalised to seconds.
WIKIDATA_SPARQL = "https://query.wikidata.org/sparql"
WIKIDATA_IDS = {"tmdb": "P4947", "mubi": "P7299", "letterboxd": "P6127"}
UA = "movielog-runtimes/1.0 (https://github.com/mrlessegers/movielog)"


def _http_json(url, data=None, headers=None, timeout=60):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def _wikidata_runtimes(kind, ids):
    """{id: minutes} for ids of one kind ("tmdb", "mubi", "letterboxd"), from Wikidata."""
    found, ids = {}, sorted(set(ids))
    for i in range(0, len(ids), 200):
        values = " ".join(json.dumps(x) for x in ids[i:i + 200])
        query = f"""SELECT ?id ?secs ?rank WHERE {{
  VALUES ?id {{ {values} }}
  ?item wdt:{WIKIDATA_IDS[kind]} ?id; p:P2047 ?st.
  ?st psn:P2047/wikibase:quantityAmount ?secs; wikibase:rank ?rank.
  FILTER(?rank != wikibase:DeprecatedRank)
}}"""
        try:
            res = _http_json(WIKIDATA_SPARQL, urllib.parse.urlencode({"query": query}).encode(),
                             {"Accept": "application/sparql-results+json",
                              "Content-Type": "application/x-www-form-urlencoded"})
        except Exception as e:
            print(f"  Wikidata {kind} batch {i // 200 + 1} failed: {type(e).__name__} {e}")
            continue
        per_id = {}
        for b in res["results"]["bindings"]:
            mins = round(float(b["secs"]["value"]) / 60)
            preferred = b["rank"]["value"].endswith("PreferredRank")
            if 0 < mins <= 1500:
                per_id.setdefault(b["id"]["value"], []).append((not preferred, mins))
        for k, vals in per_id.items():
            best = [m for p, m in vals if p == min(v[0] for v in vals)]
            found[k] = max(set(best), key=best.count)     # the most often stated value
        time.sleep(1)
    return found


def _tmdb_runtime(key, ref):
    d = _tmdb_details(key, ref)
    return d.get("runtime") or None


def _mubi_runtime(mubi_id):
    """Running time from MUBI's public film API (the one its website uses)."""
    d = _http_json(f"https://api.mubi.com/v4/films/{mubi_id}",
                   headers={"Client": "web", "Client-Country": "US", "Accept": "application/json"}, timeout=20)
    return d.get("duration") or None


def _mubi_fill(store, todo, fill, minutes):
    """Look films up on MUBI one at a time, politely: about one request a second, and on HTTP 429
    (too many requests) wait as long as MUBI asks (or 30 s, doubling) and try the same film again.
    Stops after `minutes`, saving as it goes, so a later run carries on where this one stopped."""
    deadline = time.monotonic() + minutes * 60
    delay, strikes, done, left = 1.0, 0, 0, [t for t in todo if not t[0]["runtime"]]
    print(f"  MUBI: {len(left)} films to look up (stopping after {minutes} min)")
    for n, (row, _, mubi_id, _) in enumerate(left):
        if time.monotonic() > deadline:
            print(f"  MUBI: time is up with {len(left) - n} films still to look up. Run again to continue.")
            break
        if strikes >= 20:
            print("  MUBI: 20 errors in a row, stopping. Run again later to continue.")
            break
        for attempt in range(6):
            try:
                fill(row, _mubi_runtime(mubi_id), "MUBI")
                strikes = 0
                break
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < 5 and time.monotonic() < deadline:
                    ra = e.headers.get("Retry-After", "")
                    wait = int(ra) if ra.isdigit() else min(30 * 2 ** attempt, 300)
                    delay = min(delay * 1.5, 5.0)            # and go slower from now on
                    print(f"  MUBI: too many requests, waiting {wait} s (now {delay:.1f} s between films)")
                    time.sleep(wait)
                    continue
                strikes += e.code != 404                   # 404: MUBI doesn't know the film
                print(f"  MUBI error for {row['title']}: HTTP {e.code}")
                break
            except Exception as e:
                strikes += 1
                print(f"  MUBI error for {row['title']}: {type(e).__name__} {e}")
                break
        done += 1
        if done % 50 == 0:
            store.save()
            print(f"  MUBI: {done}/{len(left)}")
        time.sleep(delay)


def _lb_slug(url):
    m = re.search(r"letterboxd\.com/film/([^/]+)", url or "")
    return m.group(1) if m else ""


def _mubi_slug(url):
    m = re.search(r"mubi\.com/(?:[a-z]{2}/)*films/([^/?#]+)", url or "")
    return m.group(1) if m else ""


def _resolve_boxd(url):
    """The letterboxd.com/film/… address a boxd.it short link points to ("" if it can't be followed)."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            final = resp.geturl()
    except urllib.error.HTTPError as e:      # Letterboxd may refuse the page itself after the redirect
        final = e.geturl() or ""
    except Exception:
        return ""
    return final if _lb_slug(final) else ""


def _mubi_film(slug_or_id):
    """MUBI's record (id, duration) for a film page slug or id: the film API first, then a search."""
    try:
        d = _http_json(f"https://api.mubi.com/v4/films/{urllib.parse.quote(str(slug_or_id))}", headers=MUBI_HEADERS, timeout=20)
        if d.get("id"):
            return {"id": str(d["id"]), "runtime": d.get("duration") or ""}
    except Exception:
        pass
    words = re.sub(r"-\d{4}$", "", str(slug_or_id)).replace("-", " ")
    for c in _mubi_search(words):
        if c["url"].rstrip("/").endswith("/films/" + str(slug_or_id)):
            return {"id": c["id"], "runtime": c["runtime"]}
    return None


def _wikidata_by(prop, value):
    """{"tmdb", "mubi"} ids of the Wikidata film with this identifier (e.g. P6127 Letterboxd slug)."""
    hits = _wd_get({"action": "query", "list": "search", "srnamespace": 0, "srlimit": 2,
                    "srsearch": f"haswbstatement:{prop}={value}"}).get("query", {}).get("search", [])
    if len(hits) != 1:
        return {}
    e = _wd_get({"action": "wbgetentities", "ids": hits[0]["title"], "props": "claims"}).get("entities", {}).get(hits[0]["title"], {})
    get = lambda pr: next((c["mainsnak"]["datavalue"]["value"] for c in e.get("claims", {}).get(pr, [])
                           if c.get("mainsnak", {}).get("snaktype") == "value"), "")
    return {"tmdb": str(get("P4947") or ""), "mubi": str(get("P7299") or "")}


def cmd_links(args):
    """Use the MUBI and Letterboxd links you gave a film (log or watchlist) to find its ids, so the other
    enrich steps can fetch the right still and running time. A link you gave is trusted: no title matching."""
    store = Store()
    done = 0
    for m in store.movies:
        wants_mubi = bool(m["mubi_url"] and not m["mubi_id"] and _mubi_slug(m["mubi_url"]))
        wants_lb = bool(m["letterboxd_url"] and not m["mubi_id"] and not m["tmdb_id"])
        if not (wants_mubi or wants_lb):
            continue
        try:
            if wants_mubi:
                f = _mubi_film(_mubi_slug(m["mubi_url"]))
                if f:
                    m["mubi_id"] = f["id"]
                    if f["runtime"] and not m["runtime"]:
                        m["runtime"] = str(int(f["runtime"]))
                    done += 1
                    print(f"  {m['title']}: MUBI {f['id']} from its MUBI link")
            if m["letterboxd_url"] and not m["mubi_id"] and not m["tmdb_id"]:
                url = m["letterboxd_url"]
                if "boxd.it/" in url:
                    url = _resolve_boxd(url) or url
                if _lb_slug(url):
                    ids = _wikidata_by("P6127", _lb_slug(url))
                    if ids.get("mubi") or ids.get("tmdb"):
                        m["mubi_id"], m["tmdb_id"] = ids.get("mubi", ""), ids.get("tmdb", "")
                        done += 1
                        print(f"  {m['title']}: ids from its Letterboxd link ({ids})")
        except Exception as e:
            print(f"  link lookup failed for {m['title']}: {type(e).__name__} {e}")
        time.sleep(args.delay)
    for w in store.watchlist:
        if w["tmdb_id"]:
            continue
        try:
            ids = {}
            if w["letterboxd_url"]:
                url = _resolve_boxd(w["letterboxd_url"]) if "boxd.it/" in w["letterboxd_url"] else w["letterboxd_url"]
                if _lb_slug(url):
                    ids = _wikidata_by("P6127", _lb_slug(url))
            if not ids.get("tmdb") and _mubi_slug(w["mubi_url"]):
                f = _mubi_film(_mubi_slug(w["mubi_url"]))
                if f:
                    ids = _wikidata_by("P7299", f["id"]) or {}
                    if not ids.get("tmdb"):          # no TMDB id known: use MUBI's still and running time
                        if not w["image"]:
                            w["image"] = MUBI_STILL.format(f["id"])
                        if f["runtime"] and not w["runtime"]:
                            w["runtime"] = str(int(f["runtime"]))
                        done += 1
            if ids.get("tmdb"):
                w["tmdb_id"] = ids["tmdb"]
                done += 1
                print(f"  {w['title']} [watchlist]: TMDB {ids['tmdb']} from its link")
        except Exception as e:
            print(f"  link lookup failed for {w['title']}: {type(e).__name__} {e}")
        time.sleep(args.delay)
    store.save()
    print(f"Links: used the MUBI/Letterboxd links of {done} films.")


def cmd_runtimes(args):
    """Fill missing running times in the log and the watchlist. Only exact id matches are used, never a
    title search, so a film without a match keeps an empty running time instead of a guess."""
    store = Store()
    log = [m for m in store.movies if not m["runtime"]]
    wl = [w for w in store.watchlist if not w["runtime"]]
    if args.title:
        log = [m for m in log if m is find(store.movies, args.title, args.year)]
        wl = [w for w in wl if w is find(store.watchlist, args.title, args.year, year_key="year")]
    todo = [(m, m["tmdb_id"], m["mubi_id"], _lb_slug(m["letterboxd_url"])) for m in log] + \
           [(w, w["tmdb_id"] if not w["tmdb_id"].startswith("tv:") else "", "", _lb_slug(w["letterboxd_url"])) for w in wl]
    print(f"Films without a running time: {len(log)} in the log, {len(wl)} on the watchlist.")
    how = {}

    def fill(row, mins, source):
        if mins and not row["runtime"]:
            row["runtime"] = str(int(mins))
            how[source] = how.get(source, 0) + 1
            if args.verbose:
                print(f"  {row['title']}: {row['runtime']} min ({source})")

    for kind, pos in (("tmdb", 1), ("mubi", 2), ("letterboxd", 3)):
        left = [t for t in todo if not t[0]["runtime"] and t[pos]]
        if not left:
            continue
        got = _wikidata_runtimes(kind, [t[pos] for t in left])
        print(f"  Wikidata by {kind} id: {len(got)} of {len(left)} found")
        for t in left:
            fill(t[0], got.get(t[pos]), "Wikidata")

    key = os.environ.get("TMDB_API_KEY")
    if key:
        for row, tmdb_id, _, _ in todo:
            if not row["runtime"] and tmdb_id:
                try:
                    fill(row, _tmdb_runtime(key, tmdb_id), "TMDB")
                except Exception as e:
                    print(f"  TMDB error for {row['title']}: {type(e).__name__}")
    else:
        print("  TMDB skipped (no TMDB_API_KEY)")

    if not args.no_mubi:
        _mubi_fill(store, [t for t in todo if t[2]], fill, args.mubi_minutes)

    store.save()
    missing = [t[0] for t in todo if not t[0]["runtime"]]
    print(f"Filled {sum(how.values())} running times ("
          + (", ".join(f"{n} from {s}" for s, n in how.items()) or "none") + f"). Still missing: {len(missing)}.")
    lines = [f"{r['title']} ({r.get('date') or r.get('year') or '?'})" + ("" if r in log else " [watchlist]") for r in missing]
    for line in lines:
        print(f"  missing: {line}")
    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            f.write(f"Filled: {json.dumps(how)}\nMissing ({len(lines)}):\n" + "".join(l + "\n" for l in lines))


# ---------- matching films that have no id yet ----------
MUBI_HEADERS = {"Client": "web", "Client-Country": "US", "Accept": "application/json"}


def _mubi_search(title, page=1):
    """Films from MUBI's public search (the one its website uses), as plain dicts."""
    q = urllib.parse.urlencode({"query": title, "page": page, "per_page": 24})
    for attempt in range(5):
        try:
            d = _http_json(f"https://api.mubi.com/v4/search/films?{q}", headers=MUBI_HEADERS, timeout=20)
            break
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 4:
                raise
            ra = e.headers.get("Retry-After", "")
            wait = int(ra) if ra.isdigit() else 30 * 2 ** attempt
            print(f"  MUBI: too many requests, waiting {wait} s")
            time.sleep(wait)
    films = d.get("films") if isinstance(d, dict) else d
    if films is None:
        raise ValueError(f"unexpected MUBI search answer (keys: {', '.join(d)[:200]})")
    out = []
    for f in films:
        f = f.get("film", f)
        out.append({"id": str(f.get("id") or ""), "title": f.get("title") or "",
                    "original_title": f.get("original_title") or "", "year": str(f.get("year") or ""),
                    "directors": [x.get("name", "") for x in (f.get("directors") or []) if isinstance(x, dict)],
                    "runtime": f.get("duration") or "", "url": f.get("web_url") or (
                        f"https://mubi.com/films/{f['slug']}" if f.get("slug") else "")})
    return out


WIKIDATA_API = "https://www.wikidata.org/w/api.php"
# film, feature, short, documentary, animated, TV, silent, anthology/segment-like film classes
WIKIDATA_FILM_CLASSES = ["Q11424", "Q24869", "Q24862", "Q93204", "Q202866", "Q506240", "Q226730", "Q1259759"]
WIKIDATA_MINUTES = {"Q7727": 1, "Q11574": 1 / 60, "Q25235": 60}


def _wd_get(params):
    return _http_json(WIKIDATA_API + "?" + urllib.parse.urlencode(dict(params, format="json")), timeout=30)


def _wikidata_search(title):
    """Films on Wikidata whose name or alias matches the title, with their MUBI/TMDB ids and running time.
    Wikidata knows many films under several titles (original, English, alternative spellings)."""
    classes = "|".join(f"P31={c}" for c in WIKIDATA_FILM_CLASSES)
    hits = _wd_get({"action": "query", "list": "search", "srnamespace": 0, "srlimit": 15,
                    "srsearch": f"{title} haswbstatement:{classes}"}).get("query", {}).get("search", [])
    ids = [h["title"] for h in hits if re.fullmatch(r"Q\d+", h.get("title", ""))]
    if not ids:
        return []
    ents = _wd_get({"action": "wbgetentities", "ids": "|".join(ids), "props": "labels|aliases|claims"}).get("entities", {})

    def vals(claims, prop):
        return [c["mainsnak"]["datavalue"]["value"] for c in claims.get(prop, [])
                if c.get("mainsnak", {}).get("snaktype") == "value" and c.get("rank") != "deprecated"]

    dir_ids = sorted({v["id"] for e in ents.values() for v in vals(e.get("claims", {}), "P57")})
    dir_names = {}
    for i in range(0, len(dir_ids), 50):
        for q, e in _wd_get({"action": "wbgetentities", "ids": "|".join(dir_ids[i:i + 50]), "props": "labels"}).get("entities", {}).items():
            labels = e.get("labels", {})
            lab = labels.get("en") or next(iter(labels.values()), None)
            if lab:
                dir_names[q] = lab["value"]
    out = []
    for q in ids:
        e = ents.get(q) or {}
        cl = e.get("claims", {})
        names = [v["value"] for v in e.get("labels", {}).values()] + [a["value"] for al in e.get("aliases", {}).values() for a in al]
        years = sorted(v["time"][1:5] for v in vals(cl, "P577") if v.get("time", "")[1:5].isdigit())
        mins = ""
        for v in vals(cl, "P2047"):
            unit = v.get("unit", "").rsplit("/", 1)[-1]
            if unit in WIKIDATA_MINUTES:
                mins = round(float(v["amount"]) * WIKIDATA_MINUTES[unit]) or ""
                break
        mubi, tmdb_id = vals(cl, "P7299"), vals(cl, "P4947")
        out.append({"id": q, "title": (e.get("labels", {}).get("en") or {}).get("value") or (names[0] if names else ""),
                    "original_title": "", "aka": names, "year": years[0] if years else "",
                    "directors": [dir_names[v["id"]] for v in vals(cl, "P57") if v["id"] in dir_names],
                    "runtime": mins, "mubi": str(mubi[0]) if mubi else "", "tmdb": str(tmdb_id[0]) if tmdb_id else "",
                    "url": f"https://www.wikidata.org/wiki/{q}"})
    return out


def _tmdb_search(key, title, year):
    out = []
    for params in ({"query": title, "year": year} if year else None, {"query": title}):
        if not params:
            continue
        for r in tmdb("search/movie", key, **params).get("results") or []:
            if any(o["id"] == str(r["id"]) for o in out):
                continue
            out.append({"id": str(r["id"]), "title": r.get("title") or "", "original_title": r.get("original_title") or "",
                        "year": (r.get("release_date") or "")[:4], "directors": None, "runtime": "",
                        "url": f"https://www.themoviedb.org/movie/{r['id']}"})
    return out


def _judge(row, cands, directors_of=None):
    """Split search results into (sure, unsure). Sure: same title (or original title), year within 1 and,
    where both sides name directors, a shared director. Unsure: right director and year, other title."""
    years = lambda c: abs(int(c["year"]) - int(row["date"])) if c["year"].isdigit() and row["date"].isdigit() else 99
    want = {norm(row["title"]), loose(row["title"]), _compact(row["title"])}
    ours = split_multi(row["creator"])
    sure, unsure = [], []
    for c in cands:
        if years(c) > 1:
            continue
        names = {f(t) for t in [c["title"], c["original_title"]] + c.get("aka", []) for f in (norm, loose, _compact)} - {""}
        dirs = c["directors"]
        if dirs is None and directors_of and ours:
            dirs = c["directors"] = directors_of(c)
        same_dir = bool(ours and dirs and _same_director(ours, dirs))
        if want & names and (same_dir or not ours or not dirs):
            sure.append(c)
        elif same_dir:
            unsure.append(c)
    return sure, unsure


def cmd_match(args):
    """Find MUBI (or, with TMDB_API_KEY, TMDB) ids for log films that have neither, by title, year and
    director. Sure matches get the id (and with it a MUBI still) and the running time MUBI gives;
    anything less certain is only reported, never written."""
    store = Store()
    todo = [m for m in store.movies if not m["mubi_id"] and not m["tmdb_id"]
            and (not args.source or args.source in split_multi(m["source"]))]
    if args.limit:
        todo = todo[: args.limit]
    key = os.environ.get("TMDB_API_KEY")
    print(f"Films without a MUBI or TMDB id: {len(todo)}." + ("" if key else " (TMDB skipped: no TMDB_API_KEY)"))
    report, found = [], {"MUBI": 0, "TMDB": 0, "Wikidata": 0}

    def tmdb_dirs(c):
        try:
            crew = tmdb(f"movie/{c['id']}/credits", key).get("crew") or []
            return [x["name"] for x in crew if x.get("job") == "Director"]
        except Exception:
            return []

    mubi_ok, mubi_fails = 0, 0
    for n, m in enumerate(todo, 1):
        where, sure, unsure = "", [], []
        try:
            res = _mubi_search(m["title"])
            sure, unsure = _judge(m, res)
            where = "MUBI"
            mubi_ok += 1
            # common titles ("Room", "The Witch") can sit past the first page; also try without "The/A/An"
            bare = re.sub(r"^(the|a|an)\s+", "", m["title"], flags=re.I)
            for query, page in [(m["title"], 2), (m["title"], 3)] + ([(bare, 1)] if bare != m["title"] else []):
                if sure:
                    break
                more = _mubi_search(query, page)
                s2, u2 = _judge(m, more)
                sure, unsure = s2, unsure + [c for c in u2 if c not in unsure]
                if not more:
                    break
                time.sleep(args.delay)
        except Exception as e:
            mubi_fails += 1
            print(f"  MUBI search failed for {m['title']}: {type(e).__name__} {e}")
            if mubi_fails >= 5 and not mubi_ok and not key:
                sys.exit("MUBI search failed 5 times in a row; stopping without changes.")
        if len(sure) != 1 and key:
            try:
                t_sure, t_unsure = _judge(m, _tmdb_search(key, m["title"], m["date"]), tmdb_dirs)
                if len(t_sure) == 1 or not sure:
                    sure, where = t_sure, "TMDB"
                unsure += t_unsure
            except Exception as e:
                print(f"  TMDB search failed for {m['title']}: {type(e).__name__} {e}")
        if len(sure) != 1:
            # Wikidata: other titles and spellings, and MUBI/TMDB ids that the searches above missed
            try:
                w_sure, w_unsure = _judge(m, _wikidata_search(m["title"]))
                w_sure = [c for c in w_sure if c["mubi"] or c["tmdb"]]
                if len(w_sure) == 1:
                    sure, where = w_sure, "Wikidata"
                unsure += [c for c in w_unsure if c["mubi"] or c["tmdb"]]
            except Exception as e:
                print(f"  Wikidata search failed for {m['title']}: {type(e).__name__} {e}")
        if len(sure) == 1:
            c = sure[0]
            if where == "Wikidata":
                if c["mubi"]:
                    m["mubi_id"], m["mubi_url"] = c["mubi"], m["mubi_url"] or f"https://mubi.com/films/{c['mubi']}"
                if c["tmdb"]:
                    m["tmdb_id"] = c["tmdb"]
                if c["runtime"] and not m["runtime"]:
                    m["runtime"] = str(int(c["runtime"]))
            elif where == "MUBI":
                m["mubi_id"], m["mubi_url"] = c["id"], c["url"] or m["mubi_url"]
                if c["runtime"] and not m["runtime"]:
                    m["runtime"] = str(int(c["runtime"]))
            else:
                m["tmdb_id"] = c["id"]
            found[where] += 1
            if args.verbose:
                print(f"  {m['title']} ({m['date']}) -> {where} {c['title']} ({c['year']}) {c['url']}")
        else:
            why = "several equally good matches" if len(sure) > 1 else ("possible match, title differs" if unsure else "no match")
            for c in (sure or unsure)[:3] or [None]:
                report.append([m["objectid"], m["title"], m["date"], m["creator"], why] +
                              ([c["title"], c["year"], "; ".join(c["directors"] or []), c["url"]] if c else ["", "", "", ""]))
        if n % 25 == 0:
            store.save()
            print(f"  {n}/{len(todo)}")
        time.sleep(args.delay)
    store.save()
    unsure_films = len({r[0] for r in report})
    print(f"Matched {found['MUBI']} on MUBI, {found['TMDB']} on TMDB and {found['Wikidata']} through Wikidata. "
          f"Not matched: {unsure_films}.")
    if args.report:
        with open(args.report, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["objectid", "title", "year", "director", "why", "candidate_title", "candidate_year",
                        "candidate_director", "candidate_url"])
            w.writerows(report)
        print(f"Unmatched films and possible matches: {args.report}")
    for r in report:
        print("  unmatched: " + " | ".join(x for x in r[1:] if x))


def cmd_export_letterboxd(args):
    """Write a CSV in Letterboxd's import format (to bring MUBI history into Letterboxd)."""
    store = Store()
    rows = [m for m in store.movies if args.include_letterboxd or "Letterboxd" not in m["source"]]
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Title", "Year", "Directors", "Rating", "WatchedDate", "Review", "tmdbID"])
        for m in rows:
            w.writerow([m["title"], m["date"], m["creator"].replace("; ", ", "), m["rating"],
                        m["watched"], m["review"], m["tmdb_id"]])
    print(f"Wrote {len(rows)} films to {args.out}. Import at https://letterboxd.com/import/")


def _review_words(text):
    return len(re.sub(r"<[^>]+>", " ", text or "").split())


def cmd_review(args):
    """Add, replace, extend or remove the review of a film already in the log."""
    store = Store()
    m = find(store.movies, args.title, args.year)
    if m is None:
        sys.exit(f"“{args.title}” isn't in the log. Log it first with: movielog.py watched \"{args.title}\"")
    if args.remove:
        m["review"] = ""
        store.save()
        print(f"Removed the review of “{m['title']}” ({m['date']}).")
        return
    if args.file:
        text = sys.stdin.read() if args.file == "-" else open(args.file, encoding="utf-8").read()
    else:
        text = args.text or ""
    text = text.strip()
    if not text and args.rating is None:
        sys.exit("Give the review with --text \"...\" or --file review.md (use --file - to read from stdin).")
    if text:
        if args.append and m["review"].strip():
            m["review"] = m["review"].rstrip() + "\n\n" + text
        else:
            m["review"] = text
    if args.rating is not None:
        m["rating"] = str(args.rating)
        m["rated_on"] = args.date
    store.save()
    words = _review_words(m["review"])
    print(f"{'Updated' if text else 'Rated'} “{m['title']}” ({m['date']}): {words} words"
          f"{', ' + m['stars'] if m['stars'] else ''}.")


def cmd_reviews(args):
    """List reviews, or (with --todo) recently watched films that have none yet."""
    store = Store()
    films = store.movies                     # already ordered by watch date, newest first
    if args.todo:
        rows = [m for m in films if not m["review"].strip()
                and (args.min is None or (m["rating"] and float(m["rating"]) >= args.min))]
        print(f"{len(rows)} films without a review" + (f" rated {args.min}+" if args.min else "") + ":")
    else:
        rows = [m for m in films if m["review"].strip()]
        if args.min is not None:
            rows = [m for m in rows if m["rating"] and float(m["rating"]) >= args.min]
        essays = sum(1 for m in rows if _review_words(m["review"]) >= 150)
        print(f"{len(rows)} reviews ({essays} of 150+ words):")
    for m in rows[: args.limit]:
        extra = "" if args.todo else f"  {_review_words(m['review'])} words"
        print(f"  {m['watched'] or '----------'}  {m['stars']:<6} {m['title']} ({m['date']}){extra}")
    if len(rows) > args.limit:
        print(f"  … and {len(rows) - args.limit} more (use --limit)")


def cmd_fix_titles(args):
    """Title-case films whose titles are entirely in capitals (as MUBI exports them)."""
    store = Store()
    changed = 0
    for m in store.movies:
        new = smart_title(m["title"])
        if new != m["title"]:
            if args.verbose:
                print(f"  {m['title']}  ->  {new}")
            m["title"] = new
            changed += 1
    store.save()
    print(f"Retitled {changed} films.")


def cmd_stats(args):
    store = Store()
    ms = store.movies
    rated = [float(m["rating"]) for m in ms if m["rating"]]
    print(f"Films watched: {len(ms)}   Watchlist: {len(store.watchlist)}")
    if rated:
        print(f"Average rating: {sum(rated) / len(rated):.2f} over {len(rated)} rated films")
    by_year = {}
    for m in ms:
        y = (m["watched"] or "????")[:4]
        by_year[y] = by_year.get(y, 0) + 1
    for y in sorted(by_year):
        print(f"  {y}: {by_year[y]}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("import-mubi", help="import a MUBI ratings CSV")
    s.add_argument("csv")
    s.add_argument("--ids", help="text file of MUBI film IDs, one per CSV row in order (adds stills)")
    s.set_defaults(func=cmd_import_mubi)

    s = sub.add_parser("mubi-stills", help="add MUBI film stills using a list of MUBI film IDs")
    s.add_argument("csv", help="the MUBI ratings CSV")
    s.add_argument("ids", help="text file of MUBI film IDs, one per CSV row in order")
    s.set_defaults(func=cmd_mubi_stills)

    s = sub.add_parser("import-mubi-watchlist", help="add films from a MUBI watchlist CSV (see scripts/mubi-watchlist-export.js)")
    s.add_argument("csv")
    s.add_argument("--date", help="date to record as added (default today)")
    s.add_argument("--note", help="note for every film added, e.g. 'from MUBI'")
    s.add_argument("--dry-run", action="store_true", help="show what would change without saving")
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(func=cmd_import_mubi_watchlist)

    s = sub.add_parser("set-tmdb", help="pin a film to a TMDB entry (ID, or tv:ID for a series)")
    s.add_argument("title")
    s.add_argument("id")
    s.add_argument("--year")
    s.add_argument("--log", action="store_true", help="a film in the log instead of the watchlist")
    s.add_argument("--no-runtime", action="store_true", help="don't take the running time from TMDB (e.g. one part of a longer film)")
    s.set_defaults(func=cmd_set_tmdb)

    s = sub.add_parser("check-watchlist", help="remove watchlist films that are already in the log")
    s.add_argument("--dry-run", action="store_true", help="only list the matches")
    s.set_defaults(func=cmd_check_watchlist)

    s = sub.add_parser("import-letterboxd", help="import a Letterboxd export (.zip or folder)")
    s.add_argument("export")
    s.set_defaults(func=cmd_import_letterboxd)

    s = sub.add_parser("want", help="add a film or series to the watchlist")
    s.add_argument("title")
    s.add_argument("--type", choices=["film", "tv"], default="film", help="tv puts it in the TV section")
    s.add_argument("--year")
    s.add_argument("--director")
    s.add_argument("--note")
    s.add_argument("--url")
    s.add_argument("--image", help="URL of a still or poster")
    s.add_argument("--runtime", help="running time in minutes")
    s.add_argument("--tmdb", help="TMDB link or id of the film")
    s.add_argument("--mubi", help="MUBI link of the film")
    s.set_defaults(func=cmd_want)

    s = sub.add_parser("unwant", help="remove a film from the watchlist")
    s.add_argument("title")
    s.add_argument("--year")
    s.set_defaults(func=cmd_unwant)

    s = sub.add_parser("watched", help="log a film you watched (removes it from the watchlist)")
    s.add_argument("title")
    s.add_argument("--year")
    s.add_argument("--rating", type=float, help="0.5 to 5")
    s.add_argument("--date", default=dt.date.today().isoformat(), help="YYYY-MM-DD, default today")
    s.add_argument("--director")
    s.add_argument("--country")
    s.add_argument("--review")
    s.add_argument("--tags", help="semicolon separated")
    s.add_argument("--url")
    s.add_argument("--image", help="URL of a still or poster (replaces any other picture)")
    s.add_argument("--runtime", help="running time in minutes")
    s.add_argument("--tmdb", help="TMDB link or id of the film (the enrich workflow then fills its still and running time)")
    s.add_argument("--mubi", help="MUBI link of the film")
    s.add_argument("--logged-on", dest="logged_on",
                   help='where you logged it, ";"-separated: MUBI, Letterboxd or any other name (default movielog)')
    s.set_defaults(func=cmd_watched)

    s = sub.add_parser("edit", help="change a film's details (log by default, --watchlist for the list)")
    s.add_argument("title", help="current title")
    s.add_argument("--year", help="current year, to tell films apart")
    s.add_argument("--id", help="objectid of a log film (overrides title/year)")
    s.add_argument("--watchlist", action="store_true", help="edit a watchlist film")
    s.add_argument("--set-title", dest="set_title")
    s.add_argument("--set-year", dest="set_year")
    for name in ("director", "country", "rating", "review", "tags", "url", "image", "note", "runtime", "tmdb", "mubi"):
        s.add_argument("--" + name)
    s.add_argument("--watched", help="date watched, YYYY-MM-DD (log)")
    s.add_argument("--logged-on", dest="logged_on", help='where it was logged, replacing the current list, e.g. "MUBI; Letterboxd" (log)')
    s.set_defaults(func=cmd_edit)

    s = sub.add_parser("set-image", help="give a film (log first, then watchlist) a picture by URL")
    s.add_argument("title")
    s.add_argument("url")
    s.add_argument("--year")
    s.add_argument("--watchlist", action="store_true", help="only look on the watchlist")
    s.set_defaults(func=cmd_set_image)

    s = sub.add_parser("links", help="find ids from the MUBI/Letterboxd links films were given (log and watchlist)")
    s.add_argument("--delay", type=float, default=0.3)
    s.set_defaults(func=cmd_links)

    s = sub.add_parser("stills", help="TMDB stills for log films that have a TMDB id but no picture (TMDB_API_KEY)")
    s.set_defaults(func=cmd_stills)

    s = sub.add_parser("tv-stills", help="TMDB pictures for the series and episodes in _data/tv.csv (TMDB_API_KEY)")
    s.set_defaults(func=cmd_tv_stills)

    s = sub.add_parser("enrich", help="fill director/country (and posters) from TMDB")
    s.add_argument("--posters", action="store_true", help="add poster images to films with no picture")
    s.add_argument("--stills", action="store_true", help="add landscape stills (poster if none) to films with no picture")
    s.add_argument("--watchlist", action="store_true", help="enrich the watchlist instead (director, country, runtime, still)")
    s.add_argument("-v", "--verbose", action="store_true", help="print each match")
    s.add_argument("--all", action="store_true", help="look up every film, not just incomplete ones")
    s.add_argument("--limit", type=int)
    s.set_defaults(func=cmd_enrich)

    s = sub.add_parser("runtimes", help="fill missing running times (Wikidata, TMDB with TMDB_API_KEY, MUBI)")
    s.add_argument("--title", help="only this film (with --year to tell films apart)")
    s.add_argument("--year")
    s.add_argument("--no-mubi", action="store_true", help="skip the MUBI lookup")
    s.add_argument("--mubi-minutes", type=float, default=45, help="stop the MUBI lookup after this many minutes (default 45)")
    s.add_argument("--report", help="also write the films still missing a running time to this file")
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(func=cmd_runtimes)

    s = sub.add_parser("match", help="find MUBI/TMDB ids for log films that have none (title, year, director)")
    s.add_argument("--source", help='only films with this source, e.g. "Film log 2016"')
    s.add_argument("--limit", type=int, default=0)
    s.add_argument("--delay", type=float, default=1.0, help="seconds between films (default 1)")
    s.add_argument("--report", help="write unmatched films and possible matches to this CSV")
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(func=cmd_match)

    s = sub.add_parser("export-letterboxd", help="write a Letterboxd import CSV")
    s.add_argument("out")
    s.add_argument("--include-letterboxd", action="store_true",
                   help="also include films that came from Letterboxd")
    s.set_defaults(func=cmd_export_letterboxd)

    s = sub.add_parser("review", help="add, replace, extend or remove a film's review")
    s.add_argument("title")
    s.add_argument("--year")
    s.add_argument("--text", help="the review text")
    s.add_argument("--file", help="read the review from a text/markdown file (- for stdin)")
    s.add_argument("--append", action="store_true", help="add to the existing review instead of replacing it")
    s.add_argument("--remove", action="store_true", help="delete the review")
    s.add_argument("--rating", type=float, help="also set the rating, 0.5 to 5")
    s.add_argument("--date", default=dt.date.today().isoformat(), help="rating date when --rating is given")
    s.set_defaults(func=cmd_review)

    s = sub.add_parser("reviews", help="list reviews, or films still waiting for one (--todo)")
    s.add_argument("--todo", action="store_true", help="list films without a review instead")
    s.add_argument("--min", type=float, help="only films rated at least this")
    s.add_argument("--limit", type=int, default=25)
    s.set_defaults(func=cmd_reviews)

    s = sub.add_parser("fix-titles", help="title-case titles that are entirely in capitals")
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(func=cmd_fix_titles)

    s = sub.add_parser("stats", help="print a summary")
    s.set_defaults(func=cmd_stats)

    args = p.parse_args()
    if isinstance(getattr(args, "rating", None), float) and not 0.5 <= args.rating <= 5:   # edit checks its own
        sys.exit("--rating must be between 0.5 and 5")
    args.func(args)


if __name__ == "__main__":
    main()
