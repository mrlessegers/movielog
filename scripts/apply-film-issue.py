#!/usr/bin/env python3
"""Apply an add-film issue (filed by /add-film.html) to the data files.

Reads the issue body from the ISSUE_BODY environment variable, takes the ```json block in it,
and runs scripts/movielog.py watched|want with those values. The arguments are passed as a list
(no shell), so nothing in the issue is ever executed.

Writes a one-line summary to $GITHUB_OUTPUT as `summary=…` when run in GitHub Actions.
Exit code is non-zero when the issue can't be applied; the message says why.
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FLAGS = {
    "watched": ["year", "rating", "date", "director", "country", "tags", "review", "url", "image", "runtime", "logged_on", "tmdb", "mubi"],
    "want": ["type", "year", "director", "note", "url", "image", "runtime", "tmdb", "mubi"],
    "set-image": ["year"],
    "edit": ["year", "id"],
}
# fields an edit issue may change, in its "set" object (the edit command's flags)
EDIT_KEYS = {"set_title", "set_year", "director", "country", "rating", "watched", "review", "tags",
             "url", "image", "note", "runtime", "logged_on", "tmdb", "mubi"}
# an image dragged into the issue on GitHub (markdown or <img>), used when the JSON has none
ATTACHMENT = re.compile(r"""(?:!\[[^\]]*\]\(|<img[^>]*\ssrc=["'])(https://(?:github\.com/user-attachments/assets/|user-images\.githubusercontent\.com/|private-user-images\.githubusercontent\.com/)[^)"'\s]+)""")


def fail(msg):
    out(f"Couldn't add the film: {msg}")
    sys.exit(msg)


def out(summary):
    print(summary)
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write("summary<<__END__\n" + summary + "\n__END__\n")


def main():
    body = os.environ.get("ISSUE_BODY", "")
    m = re.search(r"```json\s*(\{.*?\})\s*```", body, re.S)
    if not m:
        fail("no ```json block in the issue body.")
    try:
        d = json.loads(m.group(1))
    except json.JSONDecodeError as e:
        fail(f"the JSON block doesn't parse ({e}).")
    action = d.get("action")
    if action not in FLAGS:
        fail('"action" must be "watched", "want", "set-image" or "edit".')
    title = str(d.get("title") or "").strip()
    if not title:
        fail('"title" is missing.')
    if d.get("year") and not re.fullmatch(r"\d{4}", str(d["year"])):
        fail('"year" must be four digits.')
    if d.get("date") and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(d["date"])):
        fail('"date" must be YYYY-MM-DD.')
    if d.get("rating") not in (None, ""):
        try:
            r = float(d["rating"])
        except (TypeError, ValueError):
            fail('"rating" must be a number.')
        if not (0.5 <= r <= 5 and (r * 2).is_integer()):
            fail('"rating" must be 0.5 to 5 in half steps.')

    if action == "edit":
        changes = d.get("set")
        if not isinstance(changes, dict) or not changes:
            fail('an edit needs a non-empty "set" object.')
        bad = sorted(set(changes) - EDIT_KEYS)
        if bad:
            fail("can't edit " + ", ".join(bad) + ".")
        if d.get("list") not in ("log", "watchlist"):
            fail('"list" must be "log" or "watchlist".')
        img = str(changes.get("image") or "").strip()
        if img and not re.match(r"https://\S+$", img):
            fail('"image" must be an https:// URL.')
    elif not d.get("image"):
        att = ATTACHMENT.search(body[m.end():]) or ATTACHMENT.search(body[:m.start()])
        if att:
            d["image"] = att.group(1)
    if d.get("image") and not re.match(r"https://\S+$", str(d["image"]).strip()):
        fail('"image" must be an https:// URL.')
    if action == "set-image" and not d.get("image"):
        fail("no image: put a URL in \"image\" or drag a photo into the issue.")

    argv = [sys.executable, os.path.join(HERE, "movielog.py"), action, title]
    if action == "set-image":
        argv.append(str(d["image"]).strip())
    for key in FLAGS[action]:
        val = d.get(key)
        if val not in (None, ""):
            argv += ["--" + key.replace("_", "-"), str(val).strip()]
    if action == "edit":
        if d["list"] == "watchlist":
            argv.append("--watchlist")
        for key, val in d["set"].items():          # "" is kept: it clears the field
            argv += ["--" + key.replace("_", "-"), "" if val is None else str(val).strip()]
    res = subprocess.run(argv, capture_output=True, text=True)
    text = (res.stdout + res.stderr).strip()
    if res.returncode != 0:
        fail(text or f"movielog.py exited with {res.returncode}.")
    if action in ("watched", "want") and not d.get("runtime"):
        # no running time given: try to look it up (only fills a blank, and a failed lookup is not an error)
        look = [sys.executable, os.path.join(HERE, "movielog.py"), "runtimes", "--title", title]
        if d.get("year"):
            look += ["--year", str(d["year"]).strip()]
        try:
            got = subprocess.run(look, capture_output=True, text=True, timeout=120)
            filled = re.search(r"Filled (\d+) running time", got.stdout)
            if filled and filled.group(1) != "0":
                text += " Looked up its running time."
        except subprocess.TimeoutExpired:
            pass
    out(text)


if __name__ == "__main__":
    main()
