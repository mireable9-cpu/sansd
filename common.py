"""Shared helpers for DailyHub: HTTP with caching, time zones, error types. Standard library only."""
import html
import json
import re
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta, timezone

try:
    from zoneinfo import ZoneInfo, available_timezones
except Exception:  # pragma: no cover
    ZoneInfo = None

    def available_timezones():
        return set()

UTC = timezone.utc
USER_AGENT = "Mozilla/5.0 (compatible; DailyHub/1.0)"


class ToolError(Exception):
    """A friendly message for the user."""


class DataError(Exception):
    """A data feed could not be loaded."""


def esc(text):
    return html.escape(str(text), quote=False)


def http_get(url, params=None, timeout=15):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


_cache = {}
_lock = threading.Lock()


def cached(url, params=None, ttl=60, kind="json"):
    """Fetch a URL with a small in-memory cache. kind: 'json' or 'raw' (bytes)."""
    key = (url, tuple(sorted((params or {}).items())), kind)
    now = time.time()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
    try:
        raw = http_get(url, params)
        value = json.loads(raw.decode("utf-8")) if kind == "json" else raw
    except Exception as e:
        raise DataError("%s: %s" % (type(e).__name__, e))
    with _lock:
        if len(_cache) > 500:
            _cache.clear()
        _cache[key] = (now, value)
    return value


FETCH_POOL = ThreadPoolExecutor(max_workers=8)


def split_message(text, limit=3900):
    out, cur = [], ""
    for line in text.split("\n"):
        if cur and len(cur) + len(line) + 1 > limit:
            out.append(cur)
            cur = ""
        cur += ("\n" if cur else "") + line
    if cur:
        out.append(cur)
    return out


def parse_tz(text):
    """Return (tzinfo, label) from 'UTC', '+1', '-5:30' or a city / zone name."""
    t = text.strip()
    if t.lower() in ("utc", "gmt", "z"):
        return UTC, "UTC"
    m = re.match(r"^(?:utc|gmt)?\s*([+-])\s*(\d{1,2})(?::?(\d{2}))?$", t, re.I)
    if m:
        mins = int(m.group(2)) * 60 + int(m.group(3) or 0)
        if mins > 14 * 60:
            raise ToolError("Time zone offsets go from -14 to +14 hours.")
        mins = mins if m.group(1) == "+" else -mins
        return timezone(timedelta(minutes=mins)), "UTC%s%02d:%02d" % ("+" if mins >= 0 else "-", abs(mins) // 60, abs(mins) % 60)
    if ZoneInfo is not None:
        try:
            lookup = {}
            for z in sorted(available_timezones()):
                lookup.setdefault(z.lower(), z)
                lookup.setdefault(z.split("/")[-1].replace("_", " ").lower(), z)
            name = lookup.get(t.lower().replace("_", " ")) or lookup.get(t.lower())
            if name:
                return ZoneInfo(name), name
        except Exception:
            pass
    raise ToolError("I couldn't find the time zone '%s'. Try a city (Lagos, London) or an offset like +1." % t[:25])
