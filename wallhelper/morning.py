"""The morning fetch: what the timer runs, and the window when it opens
on a morning that has none yet.

It walks the morning sources until one gives a photograph, and says what
came of it in an Outcome. The command prints that, and the window shows
it in the strip's first place. Either way it is also written to
LAST_FETCH, which is how the window knows whether this morning's run
kept a photograph.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import NamedTuple

from .config import autofetch_sources, config
from .library import credits, set_wallpaper
from .paths import DIR, LAST_FETCH
from .sources import fetch_source

SAVED = "saved"      # a new photograph
HELD = "held"        # the source's photograph is one the collection has,
                     # or had, when the fetch skips removed ones
TODAY = "today"      # today's already came, so nobody was asked
FAILED = "failed"    # no source gave a photograph
OFF = "off"          # the list of morning sources is empty: you want none
UNSET = "unset"      # the list names no source that could be asked
KINDS = (SAVED, HELD, TODAY, FAILED, OFF, UNSET)


class Outcome(NamedTuple):
    """What a morning fetch came to."""

    kind: str
    source: str          # whose photograph; after a failure, who was asked
    message: str         # one line, naming the source where there is one
    photo: Path | None = None
    when: str = ""       # local time it ran, once recorded

    @property
    def ok(self) -> bool:
        return self.kind not in (FAILED, UNSET)


def record(run: Outcome) -> Outcome:
    """Leave the run where the window will find it, and hand it back.

    Via a tempfile, like the config: a half-written note reads as no
    note. A state directory that cannot be written to is not a reason for
    a fetch to fail. A run with no photograph keeps the name the note had:
    it may be the only record of one that has been removed since.
    """
    before = last_run()
    photo = run.photo or (before.photo if before else None)
    run = run._replace(when=time.strftime("%Y-%m-%dT%H:%M:%S"))
    note = {"when": run.when, "kind": run.kind, "source": run.source,
            "message": run.message,
            "photo": photo.name if photo else ""}
    try:
        LAST_FETCH.parent.mkdir(parents=True, exist_ok=True)
        tmp = LAST_FETCH.with_name(LAST_FETCH.name + ".new")
        tmp.write_text(json.dumps(note, indent=2) + "\n")
        tmp.replace(LAST_FETCH)
    except OSError:
        pass
    return run


def last_run() -> Outcome | None:
    """The run record() left, or None when there is none to believe."""
    try:
        note = json.loads(LAST_FETCH.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(note, dict):
        return None
    fields = [note.get(key) for key in
              ("kind", "source", "message", "photo", "when")]
    if not all(isinstance(item, str) for item in fields):
        return None
    kind, source, message, photo, when = fields
    if kind not in KINDS or not when:
        return None
    return Outcome(kind, source, message, DIR / photo if photo else None,
                   when)


def todays(usable: list[str], *,
           skip_removed: bool = False) -> Outcome | None:
    """The photograph the last run kept, when it is today's and still here,
    or with `skip_removed` even when it has been removed since.

    This is what stops a second run the same day from asking again, and it
    is keyed on the run, not on what the folder happens to hold: a
    photograph saved by hand today is not the morning's. A photo
    named for an earlier day (Bing has not rolled over yet) is not today's
    either, and is left to the source to say it already has.
    """
    last = last_run()
    if (last is None or not last.ok or last.source not in usable
            or last.photo is None
            or not last.photo.name.startswith(time.strftime("%Y%m%d-"))):
        return None
    if last.photo.is_file():
        message = "already have today's photo"
    elif skip_removed:
        message = "today's photo came and was removed"
    else:
        return None
    return Outcome(TODAY, last.source, message, last.photo)


def _names_that_came() -> set[str]:
    """Every photograph with a record of having been in the collection.

    Neither record is enough alone. The strip prunes the ledger line of a
    photograph the Trash no longer holds, and the note names only the last
    one that came."""
    last = last_run()
    return {*credits(), *([last.photo.name] if last and last.photo else [])}


def fetch_morning(*, skip_removed: bool = False,
                  set_wall: bool = True) -> Outcome:
    """One photograph a day from the morning sources: ask each in turn
    until one has a photograph, and set it as the wallpaper unless
    `set_wall` is off.

    `skip_removed` is for the fetches nobody asked for, the strip's and
    the timer's: a photograph that came and was removed since counts as
    held, or it would come back each time the strip opens."""
    DIR.mkdir(parents=True, exist_ok=True)

    usable = autofetch_sources()
    if not usable:
        kind = OFF if config()["autofetch"] == [] else UNSET
        return record(Outcome(kind, "", "no morning source is switched on"))

    # Without this, a second run finds Bing already has today's and asks
    # again for nothing. The source would say so, too: that is HELD.
    if (kept := todays(usable, skip_removed=skip_removed)) is not None:
        return kept

    known = _names_that_came() if skip_removed else set()
    why: dict[str, str] = {}
    for name in usable:
        got = fetch_source(name, config()[name], known=known)
        if got.path is None:
            why[name] = got.why
        elif got.new:
            if set_wall:
                set_wallpaper(got.path)
            return record(Outcome(SAVED, name, f"{name} -> {got.path.name}",
                                  got.path))
        else:
            held = ("already have this photograph" if got.path.is_file()
                    else "this photograph came before and was removed")
            return record(Outcome(HELD, name, f"{name} \u2014 {held}",
                                  got.path))

    return record(Outcome(FAILED, ", ".join(usable), "; ".join(
        f"{name} \u2014 {reason}" for name, reason in why.items())))
