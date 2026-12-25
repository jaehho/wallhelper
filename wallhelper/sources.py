"""A source is data, not code.

Fetch one JSON document, optionally pick an entry out of an array inside it,
and fill a handful of templates from that entry. Every shipped source is
written in this language, which means adding one is a config edit and the
window can offer to test it.
"""

from __future__ import annotations

import contextlib
import html
import json
import random
import re
import time
import urllib.parse
from collections.abc import Collection
from pathlib import Path
from typing import NamedTuple

from .config import needs_setup
from .library import images, measure, name_day, remember, slugify
from .net import (
    FAILURES,
    FetchError,
    describe,
    download,
    fetch_url,
)
from .paths import DIR

_REPLACE_PAIR_LEN = 2
_YYYYMMDD_LEN = 8


def dig(data, path: str):
    """Walk dotted JSON: 'images.0.urlbase'. Missing anything means None.

    "." is the document itself, which is how a source reads an API that
    returns a bare array rather than an object wrapping one.
    """
    if not path or path == ".":
        return data
    for part in str(path).split("."):
        if isinstance(data, list):
            try:
                data = data[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(data, dict):
            if part not in data:
                return None
            data = data[part]
        else:
            return None
    return data


TOKEN = re.compile(r"\{([^{}]+)\}")


def fill(template, data) -> str:
    """Substitute {some.path} out of the JSON, and {date:%Y-%m-%d} out of the
    clock. A string with no braces is returned unchanged, which is how a
    literal URL or a fixed credit line works.

    A path may be followed by filters: {a.b|name|stem|text}. Values pulled
    out of APIs are so often filenames, namespaced titles
    ('File:Tallinn ....jpg'), or HTML that trimming them needed to be sayable
    in the template rather than in here.
    """
    if not template:
        return ""

    def one(match):
        key, *filters = match.group(1).split("|")
        if key.startswith("date:"):
            text = time.strftime(key[5:])
        else:
            found = dig(data, key)
            text = "" if found is None else str(found)
        for raw in filters:
            step = raw.strip()
            if step == "name":       # after the last / or :
                text = re.split(r"[/:]", text)[-1]
            elif step == "stem":     # without the extension
                text = Path(text).stem
            elif step == "text":     # HTML credit -> plain words
                text = html.unescape(re.sub(r"<[^>]+>", "", text))
                text = re.sub(r"\s+", " ", text).strip()
        return text

    return TOKEN.sub(one, str(template)).strip()


def _resolve(spec: dict, timeout: int = 30) -> tuple[list | None, str]:
    """The one resolution path both the probe and the fetch walk: validate
    the spec, fetch the JSON document, dig the list out of it.

    Answers (entries, complaint). Entries is None when the source cannot be
    resolved, and the complaint is the line the CHECK button shows -- a
    fetch ignores it and just tries the next source.
    """
    if not isinstance(spec, dict) or not spec.get("image"):
        return None, "no image template"

    document: object = {}
    url = fill(spec.get("url"), {})
    if url:
        try:
            reply = fetch_url(url, timeout=timeout,
                              headers=spec.get("headers"))
        except FAILURES as problem:
            return None, describe(problem)
        try:
            document = json.loads(reply)
        except ValueError:
            return None, "the reply is not JSON"

    if spec.get("list"):
        found = dig(document, spec["list"])
        if not isinstance(found, list) or not found:
            return None, f"nothing to pick from at {spec['list']}"
        return found, ""
    return [document], ""


class Listing(NamedTuple):
    """What one source has to offer today."""

    candidates: list[dict]
    complaint: str     # why there are none, in a line; "" when there are


def list_source(_name: str, spec: dict, timeout: int = 30) -> Listing:
    """Every usable entry from one source today. Nothing is downloaded.

    Each candidate is filled -- image, title, credit, link, date, ident --
    after `require` and `replace` have been applied, so a fetch never
    picks one it could not then adopt. A source with nothing to offer
    says why in the complaint.

    A source still holding its key placeholder is not asked: the request
    would carry the placeholder to the API as if it were a key.
    """
    if needs_setup(spec):
        return Listing([], "needs a key")
    entries, complaint = _resolve(spec, timeout)
    if entries is None:
        return Listing([], complaint)

    demands = spec.get("require")
    demands = demands if isinstance(demands, dict) else {}
    out = []
    for entry in entries:
        if any(str(dig(entry, key)) != str(want)
               for key, want in demands.items()):
            continue

        src = fill(spec["image"], entry)
        if not src:
            continue
        swap = spec.get("replace")
        if isinstance(swap, (list, tuple)) and len(swap) == _REPLACE_PAIR_LEN:
            with contextlib.suppress(re.error):
                src = re.sub(str(swap[0]), str(swap[1]), src)

        title = fill(spec.get("title"), entry)
        # Try each in turn rather than taking the first non-empty one: a title
        # written in Japanese is not empty but slugifies to nothing, and two
        # of those in a day would land on the same filename.
        ident, from_reply = "", False
        for template, text in (
                (spec.get("id"), fill(spec.get("id"), entry)),
                (spec.get("title"), title),
                (spec["image"], Path(urllib.parse.urlparse(src).path).stem)):
            ident = slugify(text)
            if ident:
                from_reply = bool(TOKEN.search(str(template)))
                break
        out.append({
            "image": src,
            "title": title,
            "credit": fill(spec.get("credit"), entry),
            "link": fill(spec.get("link"), entry),
            "date": fill(spec.get("date"), entry),
            "ident": ident,
            # An id written out in the config ("title": "From the feed", or
            # an image that is always today.jpg) is every photograph's.
            "ident_from_reply": from_reply,
        })
    return Listing(out, "" if out else "nothing to offer today")


def _floor(spec: dict, key: str) -> float:
    """A numeric demand of the source, 0 when it makes none."""
    try:
        return float(spec.get(key) or 0)
    except (TypeError, ValueError):
        return 0.0


def refusal(spec: dict, size: tuple[int, int] | None) -> str:
    """Why a photograph of this size is not worth keeping from this source,
    in a few words, or "" when it is.

    One too small to cover the screen is worse than none (`min_width`), and
    so is one whose shape `cover` would crop to a strip: a square or a
    portrait on a landscape screen (`min_aspect`, width over height).
    """
    narrowest, squarest = _floor(spec, "min_width"), _floor(spec, "min_aspect")
    if not (narrowest or squarest):
        return ""
    if size is None:
        return "can't tell its size"
    width, height = size
    if width < narrowest:
        return f"too small: {width} px"
    if width < squarest * height:
        return f"not wide enough: {width} \u00d7 {height}"
    return ""


def _own_day(cand: dict) -> str:
    """The candidate's own date as YYYYMMDD, or "" when it gives none."""
    day = re.sub(r"\D", "", str(cand.get("date") or ""))
    return day if len(day) == _YYYYMMDD_LEN else ""


def target(name: str, cand: dict) -> Path:
    """Where adopt keeps a candidate: {day}-{name}-{ident}{suffix} in the
    collection. The day is the candidate's own date, or today when it has
    none, so an undated one is another file tomorrow (see held_as)."""
    src = cand.get("image") or ""
    ident = cand.get("ident") or time.strftime("%H%M%S")
    day = _own_day(cand) or time.strftime("%Y%m%d")
    suffix = Path(urllib.parse.urlparse(src).path).suffix or ".jpg"
    return DIR / f"{day}-{name}-{ident}{suffix}"


def held_as(name: str, cand: dict,
            known: Collection[str] = ()) -> Path | None:
    """The photograph in the collection that this candidate is, if any.

    A dated candidate is the file target names. An undated one is held
    under the day it was saved, so the same source and id on any day is
    the same photograph. Dates are not ignored where there are any: Bing
    may use a title twice. A name in `known` counts though its file is
    gone.
    """
    out = target(name, cand)
    if out.exists() or out.name in known:
        return out
    if _own_day(cand) or not cand.get("ident_from_reply"):
        return None
    after_day = out.name[_YYYYMMDD_LEN:]
    for other in (*(path.name for path in images(DIR)), *known):
        if name_day(other) and other[_YYYYMMDD_LEN:] == after_day:
            return DIR / other
    return None


class AlreadyHeldError(FetchError):
    """The candidate is a photograph the collection already holds."""

    def __init__(self, path: Path):
        super().__init__("already in the collection")
        self.path = path


def adopt(name: str, spec: dict, cand: dict, *,
          known: Collection[str] = ()) -> Path:
    """Download one candidate into the collection and remember who made it.

    Same filename rules as the daily fetch (see target). FetchError, saying
    why, when it was not kept; AlreadyHeldError when the answer is that it
    already was. A name in `known` counts as held even with its file gone.
    """
    src = cand.get("image") or ""
    if not src:
        msg = "no image to fetch"
        raise FetchError(msg)
    if (held := held_as(name, cand, known)) is not None:
        raise AlreadyHeldError(held)
    out = target(name, cand)
    download(src, out)

    complaint = refusal(spec, measure(out))
    if complaint:
        out.unlink(missing_ok=True)
        raise FetchError(complaint)

    remember(out.name, cand.get("title") or "", cand.get("credit") or "",
             cand.get("link") or "")
    return out


class Fetched(NamedTuple):
    """What asking one source for a photograph came to."""

    path: Path | None    # the photograph, new or already held
    new: bool            # saved just now, not found in the collection
    why: str             # with no path: the reason, in a line


def fetch_source(name: str, spec: dict, *,
                 known: Collection[str] = ()) -> Fetched:
    """Run one source described entirely by config: list, pick one, keep it.

    That covers every shipped one and, more to the point, the next one --
    adding a source is writing an object, not editing this file.

    A source whose photograph the collection already holds has answered:
    it is a path that is not new. So is one whose name is in `known`, and
    then the path may have no file. A source that could give nothing says
    why, in the words of the first thing that went wrong.
    """
    listing = list_source(name, spec)
    cands = listing.candidates
    if not cands:
        return Fetched(None, False, listing.complaint)

    # Start somewhere random and walk, so a folder full of past picks doesn't
    # make a list source give up on its first collision.
    start = random.randrange(len(cands))
    held, why = None, ""
    for step in range(len(cands)):
        cand = cands[(start + step) % len(cands)]
        try:
            return Fetched(adopt(name, spec, cand, known=known), True, "")
        except AlreadyHeldError as err:
            held = held or err.path
        except FetchError as err:
            why = why or str(err)
    if held and not why:
        return Fetched(held, False, "")
    return Fetched(None, False, why)
