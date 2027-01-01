# Adrian's Movielog

A personal log of every film I have watched, with ratings and reviews, plus a watchlist and a TV section.

- **Live site:** <https://adrian-movielog-nine.vercel.app> (Vercel)
- **Second copy:** <https://mrlessegers.github.io/movielog/> (GitHub Pages, same pages, but no login)
- **Plans, decisions and open work:** [handoff.md](handoff.md)

## Contents

1. [How the site works](#how-the-site-works)
2. [Everyday use: adding and editing films](#everyday-use-adding-and-editing-films)
3. [Changing the basic elements of the site](#changing-the-basic-elements-of-the-site)
4. [The data files](#the-data-files)
5. [Automatic lookups: Enrich films](#automatic-lookups-enrich-films)
6. [The admin login](#the-admin-login)
7. [Hosting and settings](#hosting-and-settings)
8. [The command-line tool](#the-command-line-tool)
9. [Running the site on your own computer](#running-the-site-on-your-own-computer)
10. [When something goes wrong](#when-something-goes-wrong)

## How the site works

There is no database server. The films live in three CSV files in this repository, and [Jekyll](https://jekyllrb.com/)
turns those files into web pages. The site is built on the
[CollectionBuilder-GH](https://collectionbuilder.github.io/cb-docs/) template, with most pages customized.

```
Add / Edit form on the site
        |  (admin login, api/submit.js)
        v
GitHub issue titled "add-film: ..."
        |  (workflow "Add film from issue")
        v
CSV files in _data/  <----- edits made directly on GitHub
        |         ^
        |         |  (workflow "Enrich films": pictures, running times, ids)
        v
Vercel and GitHub Pages rebuild the site
```

Every change to the `main` branch rebuilds both copies of the site. A change normally shows within a few minutes.

| Folder or file | What it holds |
|---|---|
| `_config.yml` | Site title, tagline, description, address |
| `_data/` | The films (`movies.csv`, `watchlist.csv`, `tv.csv`), the menu and the display settings |
| `pages/` and `index.md` | One small file per page: its title, address and intro text |
| `_layouts/` | The HTML of each kind of page (home, browse, timeline, watchlist, TV...) |
| `_includes/` | Shared pieces: menu, footer, color mode switcher, film cards, page scripts |
| `_sass/` | Colors, fonts and styling |
| `assets/` | Images, libraries, and the data files the pages load |
| `api/` | The admin login and save functions, which run only on Vercel |
| `scripts/movielog.py` | The tool that reads and writes the CSV files |
| `.github/workflows/` | The two automations: "Add film from issue" and "Enrich films" |
| `imports/` | Original MUBI and Letterboxd exports, and the list of unmatched films |

## Everyday use: adding and editing films

Start by [logging in](https://adrian-movielog-nine.vercel.app/login.html). The link is also in the footer, as
"Admin log in". The **Add** menu item and the **Edit** buttons only appear once you are logged in.

### Add a film

Open **Add** and choose one:

- **Watched → log** for something you have seen. Only the title is required. The date starts as today.
- **Want → watchlist** for something you want to see. Choose **Film** or **TV series** here.
- **Change photo** to give a film already on the site a new picture.

Useful to know:

- **Rewatches:** add the film again with the new date. Both dates are kept, and each viewing counts in its own year on
  the timeline. The home page total counts each film once.
- **Logged on:** where you logged it, such as MUBI, Letterboxd or "Film log 2026". Any name works. Empty means `movielog`.
- **Links:** paste a TMDB, MUBI or Letterboxd link and the site uses exactly that film for its picture and running time.
- **Watchlist films:** adding one as watched takes it off the watchlist. A watchlist **TV series** added as watched moves
  to the TV page. Type the title as it appears on the watchlist.

### Edit a film

Click **Edit** on a Browse or watchlist card, or **Edit details** on a film's page. Only the fields you change are sent,
and clearing a field removes its value. The form reads the newest data from GitHub, so it can be ahead of the page.

### Things the site can't do yet

Do these in the CSV files on GitHub ([how](#editing-a-csv-file-on-github)) or with the [command-line tool](#the-command-line-tool):

- **Delete a film from the log:** delete its row in `_data/movies.csv`.
- **Remove a film from the watchlist:** delete its row in `_data/watchlist.csv`. The **Watched** and **Remove** buttons on
  cards only copy a command for the command-line tool. They don't save anything by themselves.
- **Edit or delete a watched TV entry:** change its row in `_data/tv.csv`.
- **Add watched TV that isn't on the watchlist:** add the series to the watchlist first, then add it as watched.
- **Correct or remove an earlier viewing date:** change `earlier_watches` in `_data/movies.csv`.

## Changing the basic elements of the site

You can do all of these on GitHub: open the file, click the pencil, make the change and click **Commit changes**.
To see a change before it goes live, choose "Create a new branch" when you commit. Vercel then builds a preview link on
the pull request.

### Title, tagline and description

In [`_config.yml`](_config.yml):

```yaml
title: Adrian's Movielog
tagline: every film I have watched, and the ones I still want to
description: "A personal log of films watched, ..."
```

The title shows in the menu, browser tab, home banner and footer. The tagline shows in the home banner, and the
description in the footer. Keep the quotes around the description, and leave `url`, `baseurl` and `source-code` alone
unless the site or repository moves.

### Menu

In [`_data/config-nav.csv`](_data/config-nav.csv). Each row is one menu item, in order from left to right:

```csv
display_name,stub,dropdown_parent,description
Browse,/browse.html,,
Explore,,,
Directors,/subjects.html,Explore,Everyone behind the camera; bigger names mean more films seen
```

- **Rename** an item by changing `display_name`. **Reorder** items by moving rows. **Hide** one by deleting its row (the page still exists).
- A row with no `stub` is a dropdown. Rows that name it in `dropdown_parent` appear inside it. If you rename a dropdown, change those rows too.
- Put quotes around a description that contains a comma.

The footer links are separate, in [`_includes/footer.html`](_includes/footer.html).

### Home page

| To change | Edit |
|---|---|
| Banner picture | `featured-image` in [`_data/theme.yml`](_data/theme.yml): a full image address, or a file in this repository such as `/assets/img/banner.jpg` |
| Caption under the banner ("Still: Yi Yi...") | `home-banner-credit` in [`_layouts/home-infographic.html`](_layouts/home-infographic.html). Change it together with the picture |
| "Every film I have watched since 2008..." | The `lede` line in the same file |
| How many films or reviews each section shows | `limit: 8` and `limit: 3` in the same file |
| Section order, or removing a section | Move or delete a whole `<section class="home-section">...</section>` block in the same file |

The film, hour and director counts are worked out from the data at each build.

### Colors

The site has three color modes, and visitors pick one with the button beside the search box. Classic is the default.

| Mode | Where its colors are |
|---|---|
| Classic | `:root { ... }` at the top of [`_sass/_custom.scss`](_sass/_custom.scss) |
| Dark | `html[data-theme="dark"] { ... }` in [`_sass/_color-modes.scss`](_sass/_color-modes.scss) |
| Light | `html[data-theme="light"] { ... }` in the same file |

The ones you are most likely to change:

| Name | Used for |
|---|---|
| `--paper` | Page background |
| `--card` | Cards, boxes and form fields |
| `--ink`, `--ink-soft`, `--ink-faint` | Main, secondary and muted text |
| `--accent`, `--accent-deep` | Links and buttons, and how they look on hover |
| `--rule` | Thin lines and borders |

For Classic, also match `text-color` and `link-color` in `_data/theme.yml`. The small color swatches in the switcher menu
are the `.theme-swatch-...` lines in `_color-modes.scss`, and the mode names and descriptions are in
[`_includes/theme-switch.html`](_includes/theme-switch.html).

Use plain characters only in the `.scss` files. Curly quotes or accents can stop the build (see
[When something goes wrong](#when-something-goes-wrong)).

### Fonts

Headings use Fraunces, text uses Newsreader, and labels use IBM Plex Mono, all from Google Fonts. To swap one:

1. Put the new font's `<link>` from Google Fonts in `font-cdn` in `_data/theme.yml`.
2. Change `--font-display`, `--font-body` or `--font-mono` at the top of `_sass/_custom.scss`.
3. For the text font, change `base-font-family` in `_data/theme.yml` too. Text size is `base-font-size` there and
   `font-size` under `body` in `_custom.scss`.

### Page text

| Page | Edit |
|---|---|
| About | [`pages/about.md`](pages/about.md), written in Markdown |
| Browse, Data, Timeline, Directors, Countries | The text below the second `---` in `pages/browse.md`, `data.md`, `timeline.md`, `subjects.md` and `locations.md` |
| Watchlist, TV, Reviews, Add, Log in | `_layouts/watchlist.html`, `tv.html`, `reviews.html`, `add-film.html`, and `pages/login.html` |

In the block between the two `---` lines, `title` is the browser tab title. Don't change `permalink` (the page's address)
or `layout` unless you also update the links that point to it.

### Add a new page

Create a file such as `pages/favorites.md`:

```markdown
---
title: Favorites
layout: page-narrow
permalink: /favorites.html
---

# Favorites

Your text here, in Markdown.
```

Then add a menu row to `_data/config-nav.csv`: `Favorites,/favorites.html,,`

### What shows on Browse, Data, Search and film pages

| To change | Edit |
|---|---|
| Columns of the Data tables | [`_data/config-table.csv`](_data/config-table.csv): one row per column. Reorder or delete rows, or change `display_name` to rename a column. Keep `watched`, because the table is sorted by it |
| What Search looks in | `_data/config-search.csv`: `index` is whether a field is searched, `display` is whether it shows in results |
| Browse sort buttons | `_layouts/browse.html` for the buttons and `SORTS` in `_includes/js/browse-js.html` for how each one sorts |
| What a Browse card shows | `makeCard` in `_includes/js/browse-js.html` |
| What a film's page shows | `_includes/js/film-item-js.html`. Each `row('Label', value)` is one line |
| Films needed to appear on Directors | `subjects-min: 3` in `_data/theme.yml` |

Some settings left over from the template have no effect here: `_data/config-metadata.csv`, `_data/config-map.csv`, and in
`theme.yml` `home-title-y-padding`, `home-banner-image-position`, `browse-buttons`, `navbar-color`, `navbar-background`,
and the map and timeline options.

### Browser tab icon

Replace [`favicon.ico`](favicon.ico) with another `.ico` file of the same name.

## The data files

| File | One row per | Count on 1 Jan 2027 |
|---|---|---|
| `_data/movies.csv` | Film watched | 2,440 |
| `_data/watchlist.csv` | Film or series to watch | 444 films, 1 series |
| `_data/tv.csv` | TV entry watched (an episode or a batch) | 12 |

Main columns of `movies.csv` (`tv.csv` has the same ones):

| Column | Meaning |
|---|---|
| `objectid` | The film's id, used in its page address. Must be unique. Don't change it |
| `title`, `creator`, `date`, `location` | Title, director, release year, country. Separate several directors with `;` |
| `rating` | 0.5 to 5, in half steps |
| `watched` | The latest viewing, as `YYYY-MM-DD` |
| `earlier_watches` | Other viewing dates, newest first, separated by `;`. A `?` means a rewatch whose earlier date isn't known |
| `review` | The review. A blank line starts a new paragraph |
| `subject` | Tags, separated by `;`. The decade is added automatically |
| `source` | "Logged on": where you logged it |
| `runtime` | Minutes. `-` means deliberately none, so it is not looked up |
| `filename`, `format` | Picture address, and `image/jpeg` when there is a picture (otherwise `record`) |
| `mubi_url`, `mubi_id`, `letterboxd_url`, `tmdb_id` | Links and ids, used for lookups |
| `stars`, `rated_on` | Filled in by the script |

`watchlist.csv` has its own columns: `title`, `year`, `director`, `added`, `note`, the links, `country`, `runtime`,
`image` and `type` (`tv` for a series, empty for a film).

### Editing a CSV file on GitHub

Open the file, click the pencil, and change only the row you need. Keep the number of commas the same, put quotes around
any value that contains a comma, and write a quote inside a quoted value as `""`. For a large file,
press `Ctrl+F` or `Cmd+F` in the editor to find the film.

Avoid saving these files from Excel, which can change dates and accented letters.

## Automatic lookups: Enrich films

The [Enrich films](https://github.com/mrlessegers/movielog/actions/workflows/enrich.yml) workflow fills in what is missing:
ids, pictures, running times, and watchlist directors and countries. It only fills blanks. It never replaces a picture,
running time or "Logged on" value that you set.

**When it runs**
- After a film is added or edited through the site.
- After a change to one of the three CSV files on `main`.
- Every night. It is set for 03:00 Manila time, but GitHub often starts it several hours late.
- Whenever you press **Run workflow** on its page.

**How it finds a film**
1. A TMDB, MUBI or Letterboxd link you gave is trusted and used first.
2. Otherwise it searches MUBI, Wikidata and TMDB, and accepts a match only when title, year and director agree.
3. Films it isn't sure about are listed in [`imports/unmatched-films.csv`](imports/unmatched-films.csv).

**To fix a film with no picture or running time:** open **Edit**, paste its TMDB or MUBI link and save. If neither site
has a picture, paste an image address into the photo field.

It uses the `TMDB_API_KEY` secret, under the repository's
[Actions secrets](https://github.com/mrlessegers/movielog/settings/secrets/actions).

## The admin login

Logging in at `/login.html` sets a cookie that lasts 14 days. Saving then goes through `api/submit.js` on Vercel, which
checks the login and opens a GitHub issue as the repository owner. The "Add film from issue" workflow applies the change
and closes the issue.

Hiding the Edit buttons only keeps the page tidy. The real protection is that saving needs a valid login, and the workflow
ignores any issue that wasn't opened by the repository owner.

The login works only on Vercel. On the GitHub Pages copy, the form opens a pre-filled GitHub issue for you to submit instead.

**To change the username or password,** edit `ADMIN_USERNAME` or `ADMIN_PASSWORD` in Vercel and redeploy. To log out every
browser, change `SESSION_SECRET` and redeploy.

**To renew the GitHub token,** create a new [fine-grained token](https://github.com/settings/personal-access-tokens/new)
limited to the movielog repository, with only **Issues: Read and write**. Paste it into `GITHUB_TOKEN` in Vercel and redeploy.

Never put a password, token or key in this repository. It is public.

## Hosting and settings

### Vercel

| Setting | Value |
|---|---|
| Framework preset | Jekyll |
| Build command | `bundle exec jekyll build --baseurl ""` |
| Output directory | `_site` |

The `--baseurl ""` part matters. `_config.yml` has `baseurl: /movielog` for GitHub Pages, and without the override every
link and stylesheet on Vercel would break.

Environment variables (Settings → Environment Variables). Redeploy after changing one:

| Name | What it's for |
|---|---|
| `LANG` | `C.UTF-8`. Lets the build read special characters |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD` | The admin login. Use 16 or more characters for the password |
| `SESSION_SECRET` | 32 or more random characters, used to sign the login cookie |
| `GITHUB_TOKEN` | Lets the site open issues on your behalf |

`vercel.json` adds security headers. It holds no build settings.

### GitHub

- **GitHub Pages** builds the second copy from `main`.
- **Actions secret:** `TMDB_API_KEY`, used by Enrich films.
- **Keep the repository public** unless the Edit form is changed first. It reads the CSV files from GitHub's public address.

### Which files are public

Everything in this repository is public. Jekyll also copies every folder that isn't listed under `exclude:` in
`_config.yml` to the website itself. Today that includes `imports/` (the raw MUBI and Letterboxd exports), `scripts/` and `docs/`.

## The command-line tool

`scripts/movielog.py` needs Python 3 and nothing else. Run it from the repository folder, then commit and push.
Add `--help` after any command to see all its options.

```sh
# Log a film. Logging it again with a new date records a rewatch.
python3 scripts/movielog.py watched "Sátántangó" --year 1994 --rating 4.5 --date 2026-12-05 --logged-on "Letterboxd"

# Watchlist
python3 scripts/movielog.py want "Sátántangó" --year 1994 --director "Béla Tarr" --note "clear a Sunday"
python3 scripts/movielog.py want "Carrie" --year 2026 --type tv
python3 scripts/movielog.py unwant "Sátántangó" --year 1994

# Change details (add --watchlist for a watchlist film)
python3 scripts/movielog.py edit "Yi Yi" --year 2000 --rating 5
python3 scripts/movielog.py set-image "Yi Yi" https://example.com/still.jpg --year 2000

# Reviews
python3 scripts/movielog.py review "Yi Yi" --year 2000 --text "A short note."    # add or replace
python3 scripts/movielog.py review "Yi Yi" --year 2000 --file essay.md           # from a file
python3 scripts/movielog.py review "Yi Yi" --year 2000 --append --text "More."   # add a paragraph
python3 scripts/movielog.py review "Yi Yi" --year 2000 --remove
python3 scripts/movielog.py reviews --todo --min 4.5                             # rated highly, no review yet

# Totals
python3 scripts/movielog.py stats
```

The lookups that Enrich films runs are also commands: `links`, `match`, `stills`, `enrich --watchlist`, `tv-stills` and
`runtimes`. Put `TMDB_API_KEY=...` in front of a command to use TMDB.

### Importing from Letterboxd

1. On Letterboxd, go to Settings → Data → **Export your data**.
2. Run `python3 scripts/movielog.py import-letterboxd path/to/export.zip`.

Films already in the log are matched by title and year and merged: the newest rating wins, and every review is kept.
Running the import again is safe. Keep the zip itself out of the repository, because everything here is public.

To go the other way, `export-letterboxd out.csv` writes a file you can upload at <https://letterboxd.com/import/>.

### Importing a MUBI watchlist

1. Open your watchlist on mubi.com, open the browser console, paste in `scripts/mubi-watchlist-export.js` and press Enter.
   It scrolls through the list and downloads `mubi-watchlist.csv`.
2. Preview with `python3 scripts/movielog.py import-mubi-watchlist path/to/mubi-watchlist.csv --dry-run -v`.
3. Run it again without `--dry-run -v` to import.

Films already in the log or on the watchlist are skipped.

### Importing MUBI ratings

`import-mubi` reads a MUBI ratings CSV, and `mubi-stills` adds pictures from a list of MUBI film ids. The original import
used `imports/mubi-ratings.csv` and `imports/mubi-ids.txt`.

## Running the site on your own computer

You need Ruby and Bundler.

```sh
bundle install
LANG=C.UTF-8 bundle exec jekyll serve
```

Then open <http://localhost:4000/movielog/>. A full build takes about a minute. The admin login doesn't work locally,
because it needs Vercel.

## When something goes wrong

| Problem | What to do |
|---|---|
| A change isn't showing | Wait a few minutes, then refresh with `Ctrl+Shift+R` or `Cmd+Shift+R`. Then check [Actions](https://github.com/mrlessegers/movielog/actions) and Vercel's Deployments tab for a failure |
| "Invalid US-ASCII character" in the Vercel build | Check that `LANG` = `C.UTF-8` is set for that environment (Production or Preview), then redeploy |
| Login says "Wrong username or password" | Paste `ADMIN_PASSWORD` into Vercel again with nothing around it, then redeploy |
| Login says it "isn't set up yet" | A login variable is missing in Vercel, or `SESSION_SECRET` is shorter than 32 characters |
| Login works, but saving says "GitHub refused" | The GitHub token has probably expired. [Renew it](#the-admin-login) |
| Sent, but the film never appears | Open the repository's [issues](https://github.com/mrlessegers/movielog/issues). A failed change stays open with a comment saying why. Reopening a closed issue runs it again |
| The build fails after editing a CSV | Usually a missing quote or an extra comma. Open the file's **History** on GitHub and compare your last change |
| The nightly lookup stopped | GitHub can pause scheduled workflows after 60 days without repository activity. Turn Enrich films back on from its Actions page |

To undo any change, open the commit or merged pull request on GitHub. A merged pull request has a **Revert** button.
