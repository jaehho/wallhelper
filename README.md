# wallhelper

Bing in the morning, and the ones you saved.

Every morning it fetches Bing's picture of the day, sets it as the wallpaper, and keeps it: on a timer you add (below), or else the first time you open it that day. Open it and your desktop is the preview: a strip of everything kept sits along the bottom edge of an empty workspace, and moving along it puts each photograph on the wall. Close it and the one on the wall stays. Photographs you delete go to Trash. There are no settings and nothing to tidy up later.

Built for Hyprland and hyprpaper. The window is GTK4 and libadwaita.

## Install

```sh
paru -S wallhelper-git
```

Or from a checkout, which is how it runs on the author's machine and what
contributors use:

```sh
make install
```

That puts a `wallhelper` launcher and a desktop entry under `~/.local`: no
sudo, nothing in `/usr`, no package. The launcher runs the checkout on the
system Python, so `git pull` is the update.

Neither way installs a timer. Without one, the day's photograph comes when you open the strip. To have it there in the morning, add these two files (the author's own are in the dotfiles repo):

```ini
# ~/.config/systemd/user/wallhelper-fetch.service
[Unit]
Description=Fetch the day's photograph

[Service]
Type=oneshot
# From a checkout: %h/.local/bin/wallhelper
ExecStart=/usr/bin/wallhelper fetch --wait
```

```ini
# ~/.config/systemd/user/wallhelper-fetch.timer
[Unit]
Description=Fetch the day's photograph every morning

[Timer]
# Bing's day turns over at 07:00 UTC in summer and 08:00 in winter. Pick
# an hour after that.
OnCalendar=*-*-* 08:00
Persistent=true

[Install]
WantedBy=timers.target
```

and switch it on with `systemctl --user enable --now wallhelper-fetch.timer`.

The window needs `python-gobject`, `gtk4` and `libadwaita` from the
distribution; the other commands need only Python 3.11. `make uninstall`
removes the launcher and the entry and leaves the photos, config and state
alone.

See `packaging/` for the recipe and the AUR workflow.

### hyprpaper

wallhelper changes the wallpaper on every display at once, which works only when `hyprpaper.conf` has this one `wallpaper` block, with `monitor` left empty and the path of your collection:

```
wallpaper {
    monitor =
    path = ~/Media/wallpapers/.current
    fit_mode = cover
}
```

A block that names a display, or has `monitor = *`, comes first for hyprpaper: the photograph on that display never changes, and nothing says why. After updating from a version before 25 December 2026, restart hyprpaper once, or log out and in: it still holds the settings that version made by name.

## Use

```
wallhelper fetch            pull the day's photo, again if you deleted it
wallhelper fetch --wait     what a timer runs: retries, and leaves a deleted photo deleted
wallhelper set <image>      make a photo in the collection the wallpaper
wallhelper delete           send what's on screen to the Trash
wallhelper info             what's on screen and where it came from
wallhelper gui              the strip
```

In the strip: the arrows, `h` and `l`, or a click move along it and the wall follows. `D` or `Backspace` deletes (UNDO on the message, `U` or `Ctrl+Z`, brings it back out of the Trash for a few seconds), `O` opens the source page, and `Esc`, `Enter`, DONE, `Ctrl+W` or `Ctrl+Q` close it. `?` or `Ctrl+?` lists the keys. The photograph that was on the wall when you opened it says BEFORE once you move off it, and the morning's says TODAY. If this morning's photograph has not come, the strip goes and gets it; its place says why if that fails, and `Enter` or a click on it tries again.

hyprland.lua (in the dotfiles) docks the window along the bottom edge and moves it to an empty workspace on the focused display, so the wallpaper above it is in full view, and takes you back to the workspace you came from when it closes.

## Sources

A source is data, not code:

```json
"peapix": {
  "url":    "https://peapix.com/bing/feed?country=jp",
  "list":   ".",
  "image":  "{fullUrl}",
  "title":  "{title}",
  "credit": "{copyright}",
  "link":   "{pageUrl}",
  "id":     "{fullUrl|stem}"
}
```

Fetch one JSON document, optionally pick entries from an array inside it, fill
the templates from each. `{a.path}` reads a value out of the reply,
`{date:%Y%m%d}` comes from the clock, `"."` as a list means the reply is itself
an array, and a string with no braces is used as-is.

| field | |
|---|---|
| `url` | the JSON to fetch |
| `list` | path to an array; the fetch picks one entry from it |
| `image` | the photograph's URL — the only required field |
| `title` | shown large on the label |
| `credit` | photographer; `place (© name)` splits across both label lines |
| `link` | what the source button opens |
| `id` | used in the filename, and without a `date` how a photograph you already have is recognised on a later day, so give one that no two photographs share; `\|name\|stem` trims a path or an extension |
| `date` | the photograph's own date, if it has one |
| `require` | `{"media_type": "image"}` skips entries that don't match |
| `replace` | `["pattern", "with"]` — a regex over the image URL |
| `headers` | extra request headers |
| `min_width` | skip anything narrower than this |
| `min_aspect` | skip anything below this width ÷ height; `1.3` drops squares and portraits |
| `key` | `{"into": placeholder}`: what to replace with your key, see below |

Filters in a template: `|name` (after the last `/` or `:`), `|stem` (without
the extension), `|text` (strip HTML, for credits that come wrapped in tags).

One name list decides what the morning fetches:

```json
"autofetch": ["bing"]
```

Only `bing` is shipped. A source of your own goes in `config.json` with its name in `autofetch`, and the morning tries the list in order until one gives a photograph. To stop the morning fetch, set `autofetch` to `[]`: that stops both the timer's fetch and the strip's own. Disabling the timer alone leaves the strip fetching the day's photograph when it opens.

A source needing an API key carries a placeholder in its URL or headers, named by `key`'s `into`. Until you replace it with your key, the source is not asked, so a placeholder is never sent to the API.

Your changes live in `~/.config/wallhelper/config.json`, and only your changes —
the shipped sources stay shipped, so they keep improving. If the file cannot be
read, wallhelper runs on the shipped settings and every command says why on stderr.

## How it fits together

- The collection is one folder. `.current` in it is a symlink, and
  hyprpaper.conf points at that, so the wallpaper survives a reboot. Talking
  to hyprpaper alone does not.
- `.credits` is tab-separated filename/title/byline/url. A dotfile, so an image
  browser pointed at the folder skips it.
- `~/.local/state/wallhelper/last-fetch.json` is what the last morning fetch
  came to: when, which source, and its reason if it failed. The strip reads it
  to know whether to fetch when it opens. It is rewritten each run and is not
  a log; the journal is the log.
  A second run the same day asks nobody when that note says today's photograph
  is still in the collection, and a photograph the source serves a second time
  (Bing before it rolls over) counts as fetched. So does one you deleted: only
  a plain `wallhelper fetch` brings it back.
- Everything fetched is kept. Deleting is the only removal, and it goes through
  the desktop wastebasket. A deleted photograph keeps its `.credits` line and
  thumbnails while the Trash holds it, so restoring it brings its caption
  back; both are pruned, when the window opens, once it is in neither place.
  If the Trash refuses the file, `delete` says it was deleted for good.

## Develop

```sh
make test     # python -m unittest discover -s tests -t .
make lint     # ruff, the version uv.lock pins (uv run)
make run      # the window, straight from the source tree
make dev      # the window on Broadway, cut off from the desktop (scripts/dev)
make install  # the launcher and desktop entry in ~/.local, no sudo
```

`make run` is the real thing: the window on your desktop, setting your wallpaper from your collection. To try a change without either, `make dev` runs `scripts/dev`: the window in a browser tab on GTK Broadway, over a scratch collection of six seeded photographs, with its own XDG folders, a private session bus that cannot start any installed service, and stubs for `hyprctl`, `notify-send` and the link handler that log what they were asked. It prints the address to open, and `scripts/dev help` says the rest. Two things differ from the real window there: Undo always fails, because restoring from the Trash takes gvfs and the script keeps gvfs off its bus, and GTK's animations are off, because GTK 4.24.1's Broadway server often aborts with them on.

`PRODUCT.md` is what this is and what it must never become. GitHub issues hold
what is open, plus what was done and why (label `decision`) and known traps
(label `gotcha`). The tests delete files, so run them through `make test` — anything
else and a guard stops them before they touch a real collection.

Modules: `paths` (every path, importing nothing), `config` (the shipped sources
and your deltas), `net`, `desktop` (notifications, hyprctl, hyprpaper),
`library` (the collection on disk), `sources` (the template engine),
`morning` (the daily fetch and the note it leaves), `cli`, and
`gui/` (`style`, `thumbs`, `strip`, `plate`, `sheets`, `window`, `app`). Importing `wallhelper.gui` is what pulls in GTK, which is why
the CLI does it inside the `gui` subcommand and nowhere else.
