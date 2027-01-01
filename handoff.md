# Handoff: Adrian's Movielog

What was planned, what was decided and why, what is done, and what still needs building.
Written on 1 January 2027 from the project conversations, the merged pull requests and the code as it stood that day.
For how the site works and how to change it, see the [README](README.md).

## Where things stand

| | 1 January 2027 |
|---|---|
| Live site | <https://adrian-movielog-nine.vercel.app>, working |
| Films logged | 2,440 (about 3,831 hours) |
| Watchlist | 444 films and 1 series |
| TV entries | 12 |
| Reviews | 183 |
| Open pull requests and issues | None, apart from the pull request that adds this file |
| Nightly lookup | Running, last successful on 1 January |

## Waiting on Adrian

These can't move without an answer or an action from you.

1. **Netflix films.** You chose to log only the films you mark. Fill in `netflix-films-to-confirm.xlsx` (in the project's
   files) and send it back in the "Log films from Netflix and VLC" thread. One year at a time is fine, and typing the titles
   works too. It lists 551 films not in the log and 91 possible rewatches. Nothing from Netflix or VLC has been imported yet.
2. **VLC.** One film in that thread looked finished but isn't logged. Did you finish it, and on what date?
3. **Five films with no watch date:** The Dupes, Everywhere Was the Same, Hope, Obsession and Once a Moth. A month is enough.
   They have no rating either, and sit under "No watch date" at the bottom of the timeline.
4. **American Horror Story: Season 13 dates.** They are the US air dates. Should they move one day later for Manila?
5. **Ashes (2012)** began as a test entry on 5 December 2026, and was later edited into a normal one. It heads
   "Recently watched" on the home page. Is 5 December a real viewing date? If not, correct the date or delete the row.
6. **Details to check from the 2026 log:** The Two Towers was read as 4.5 stars (the page says `****.05`). The unidentified
   experimental film and DMT: Dumont-Time Zeigt have no director, year or country.
7. **GitHub token.** The admin login can't save once the token in Vercel expires. If you picked the suggested 90 days
   on 7 December 2026, that is around 7 March 2027. Put a reminder in your calendar. The README has the
   [steps to renew it](README.md#the-admin-login).

## Still to build or fix

Nothing here has been started. "Found" says where each item came from: the site assessment (5 December), the security review
(7 December), a conversation, or the check made while writing this file.

### Do first: small and worthwhile

| # | What | Why | Where | Found |
|---|---|---|---|---|
| 1 | Add `JEKYLL_ENV` = `production` in Vercel and redeploy | The live site still has no description or link preview for search engines and shared links | Vercel only | Assessment |
| 2 | Stop publishing `imports/`, `scripts/`, `docs/`, `objects/` and `SECURITY.md` on the website | The raw MUBI and Letterboxd exports can be downloaded from the site. They would still be visible in the public repository | `exclude:` in `_config.yml` | Assessment |
| 3 | Make the watchlist's **Watched** and **Remove** buttons save when logged in | They still copy a command for the terminal, from before the login existed | `_layouts/watchlist.html`, `_includes/js/browse-js.html`. Remove also needs an `unwant` action in `scripts/apply-film-issue.py` | Check |
| 4 | Show the same watchlist number everywhere | The menu counts the TV series (445) and the home page doesn't (444) | `_includes/collection-nav.html` | Check |
| 5 | Update old wording | About says the site is hosted on GitHub Pages and describes only MUBI and Letterboxd. The watchlist help says the site is read-only | `pages/about.md`, `_layouts/watchlist.html` | Check |

### Editing features

| # | What | Why | Found |
|---|---|---|---|
| 6 | TV option for **Watched** in the Add form | Watched TV can only be added through the watchlist, or by hand in `_data/tv.csv`. Offered on 6 December; only the watchlist half was built | Conversation |
| 7 | Edit buttons for TV entries | The Edit form handles only the log and the watchlist | Check |
| 8 | Delete a film from the log on the site | It needs a CSV edit today | Check |
| 9 | Edit earlier viewing dates in the form | `earlier_watches` can only be changed in the CSV | Check |

### Films and data

| # | What | Details | Found |
|---|---|---|---|
| 10 | Pictures for 40 log films and 3 watchlist films | Listed [below](#films-without-a-picture) | Conversation |
| 11 | Running times for 46 log films and 2 watchlist films | The watchlist ones are Phantom India and DumbLand. The fix is the same as for pictures | Conversation |
| 12 | Missing details in the log | 16 films have no director and 22 have no country | Assessment |
| 13 | Dates in 2011 | 1,103 films have their latest viewing in 2011, 472 of them on just three days. They were logged in bulk on joining MUBI, as the About page says. Decide whether to leave them, or mark them as undated so the timeline isn't skewed | Assessment |
| 14 | Invisible Labor (2024) | Its watch date is 19 September 2023, before its release year | Assessment |
| 15 | Tidy tags | Single years ("2018"), decades ("2010s") and streaming services are mixed together | Assessment |
| 16 | MUBI pictures for watchlist films | The watchlist stores no MUBI id, so only TMDB pictures are found automatically | Conversation |

### More logs that could be imported

None of these has been asked for yet, except Netflix.

- **Your current blog (temporalimprints.vercel.app):** the 2025-to-present log, the all-years log and the TV log.
- **The 2026 log on the same site:** it ended on 6 July 2026 when it was imported on 25 December. Import only what has been added since.
- **Netflix TV:** about 2,600 episodes in roughly 400 series. They stay out unless you ask for them.

### Search engines, speed and accessibility

All from the 5 December assessment.

| # | What | Why |
|---|---|---|
| 17 | Settle on one address | Vercel and GitHub Pages serve the same site, and `sitemap.xml` lists the GitHub address without `/movielog`, so its links are wrong for both. Either turn off GitHub Pages and set `url` to the Vercel address, or add a canonical link |
| 18 | Give each film its own title and description | Every film shares `item.html`, filled in by script, so films can't be found by search or previewed in a shared link |
| 19 | Load one film at a time on film pages | Each film page downloads the data for the whole log (about 936 KB when measured) |
| 20 | Show Browse in parts | It builds every card at once, which is slow on older phones |
| 21 | Darken muted text and underline links in paragraphs | Color contrast failed the accessibility check |
| 22 | Add a main heading to Browse, Directors, Countries and About | They start at a second-level heading |
| 23 | Smaller banner on inner pages on phones | It took about a quarter of the first screen |
| 24 | Plan for pictures disappearing | Most are loaded from MUBI's and TMDB's servers. If either blocks that, they all break at once |

### Optional

- Replace the two curly quotes in `_sass/_custom.scss` (lines 403 and 404) with `\201C` and `\201D`, so the build no longer
  depends on the `LANG` setting. You chose the Vercel setting instead on 5 December, and it works.
- Limit who can open issues, in the repository's settings. Issues from other people are already ignored.
- Use a custom domain. It hasn't been discussed, but it would fit with item 17.

## Decisions already made

Keep to these unless you change your mind.

| Decision | Reason |
|---|---|
| Each viewing counts in its own year on the timeline. The home total counts a film once | Yearly totals then match your blog logs |
| A rewatch with no known earlier date is stored as `?` | You asked for these films to be marked as rewatches anyway |
| You choose "Logged on", and lookups never change it | You were worried about films from outside MUBI and Letterboxd being labelled as theirs |
| Lookups only fill blanks, and accept a match only when title, year and director agree | A blank is better than the wrong film. Links you paste are trusted |
| TV has its own section and stays out of film totals | You asked for a separate section |
| Miniseries stay under Films | You consider them films |
| Classic is the default color mode | It is the original design. Dark and Light were added beside it |
| The `LANG` setting is in Vercel, not a code change | Your choice on 5 December |
| CSV files and GitHub stay as the back end, with a small login on Vercel | You wanted a real login page. A separate database would mean rebuilding the lookups and maintaining a server |
| The repository stays public | The Edit form reads the CSV files from GitHub's public address |
| From Netflix, log only the films you mark | Netflix lists a film even if you only sampled it |
| Films from your computer's DONE folder count as watched, the rest go on the watchlist | You said so on 25 December |
| Changes arrive as pull requests, and you merge them | You see each change before it goes live |

## What has been done

| When | What | Pull requests |
|---|---|---|
| 5 Dec | Site connected to Vercel, build fixed with the `LANG` setting | None needed |
| 5 Dec | Site assessment: 13 suggested fixes. The broken picture links have since been dealt with | None |
| 5 Dec | Classic, Dark and Light color modes | [7](https://github.com/mrlessegers/movielog/pull/7) |
| 5 Dec | Running times on film pages, the home page and the Add form | [8](https://github.com/mrlessegers/movielog/pull/8), [9](https://github.com/mrlessegers/movielog/pull/9) |
| 5 Dec | Better sorting on Browse, including by running time | [10](https://github.com/mrlessegers/movielog/pull/10) |
| 5 Dec | "Jump to" as a dropdown on Timeline and Reviews | [11](https://github.com/mrlessegers/movielog/pull/11) |
| 5 Dec | 2016 film log (144 new films) and rewatch tracking | [13](https://github.com/mrlessegers/movielog/pull/13) |
| 5 Dec | "Logged on" field and the Elsewhere filter | [15](https://github.com/mrlessegers/movielog/pull/15) |
| 5 Dec | Automatic lookups, combined into Enrich films | [14](https://github.com/mrlessegers/movielog/pull/14), [16](https://github.com/mrlessegers/movielog/pull/16), [17](https://github.com/mrlessegers/movielog/pull/17), [19](https://github.com/mrlessegers/movielog/pull/19) |
| 5 Dec | TMDB and MUBI links in the Add and Edit forms | [20](https://github.com/mrlessegers/movielog/pull/20) |
| 5-6 Dec | Fixes: old data on film pages, empty Edit form on Vercel | [22](https://github.com/mrlessegers/movielog/pull/22), [25](https://github.com/mrlessegers/movielog/pull/25) |
| 6 Dec | 2017 log (54 new films), 2019 log (8 new films), TV page | [28](https://github.com/mrlessegers/movielog/pull/28), [29](https://github.com/mrlessegers/movielog/pull/29) |
| 7 Dec | Security review, Edit buttons hidden from visitors, admin login. You confirmed the login works on 25 December | [30](https://github.com/mrlessegers/movielog/pull/30), [31](https://github.com/mrlessegers/movielog/pull/31), [32](https://github.com/mrlessegers/movielog/pull/32) |
| 25 Dec | 17 films added to the watchlist and 5 logged. TV sections on the watchlist, Browse and Data | [33](https://github.com/mrlessegers/movielog/pull/33) |
| 25 Dec | Pictures for TV entries, and TV on the timeline | [34](https://github.com/mrlessegers/movielog/pull/34), [35](https://github.com/mrlessegers/movielog/pull/35) |
| 25 Dec | 2026 film log (26 new films, 6 rewatches) | [36](https://github.com/mrlessegers/movielog/pull/36) |

## Films without a picture

To fix one, open **Edit**, paste its TMDB or MUBI link and save. The lookup does the rest. If neither site has a picture,
paste an image address into the photo field.

**No TMDB or MUBI id (36):**
- From the 2026 log: Bodabil, Alingangaw, Jeepney Driver, Mahanito, Bedtime Stories: RAID 1, 2 and 4,
  DMT: Dumont-Time Zeigt, Unidentified experimental film
- 2007 shorts: War in Peace, Upsurge, The Cinema Around the Corner, Sole Meeting, In the Dark, Happy Ending,
  Darkness, Awkward, 5,557 Miles From Cannes, 47 Years Later, Ohayo
- Histoire(s) du Cinéma: 2a, 2b, 3a, 3b, 4a and 4b
- Others: Theory of Relativity (2015), 33mm Man (2008), I Won't Last a Day Without You (2011), I Love You to Death (2016),
  Death (2010), I Do Bidoo Bidoo (2012), In the Middle of an End (2016), Wanting (2013), Firelight (1967),
  She's Dating a Gangster (2014)

**On TMDB, but with no picture there (4):** EDSA (2016), Mind the Gap (2013), Audio Perpetua (2015) and Surreal Random MMS Texts... (2008).
Try a MUBI link or an image address.

**Watchlist (3):** Tom (2002), The Line (1981) and Rugby Boyz (2006). These need an image address.

## Notes for whoever continues the work

- **Test the build before merging:** `LANG=C.UTF-8 bundle exec jekyll build --baseurl ""`. It takes about a minute.
- **Don't build addresses from `site.baseurl`.** It is empty on Vercel. For the repository name, use `source-code` from `_config.yml`.
- **CSV line endings:** the three data files use Windows line endings (CRLF). Use `scripts/movielog.py` to write rows, or keep the
  same endings. Mixed endings have broken the build before.
- **Keep `_sass/` files to plain characters.** The Vercel build may read them as plain ASCII.
- **The lookups need the internet.** Some development environments block MUBI, TMDB and Wikidata. Run them through the Enrich films workflow instead.
- **Importing a blog log:** use the source name "Film log YEAR". If a film is already logged within about a week of the blog's
  date, treat it as the same viewing and only add the source. Otherwise add a rewatch.
- **When a watchlist film is logged by a bulk import,** copy its links and picture across first. `watched` does this, but the import code doesn't.
- **Never commit** raw Netflix or VLC files, folder listings, passwords or tokens. The repository is public.
