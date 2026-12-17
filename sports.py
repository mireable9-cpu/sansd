"""Sports data for DailyHub: ESPN public scoreboard/standings feed (no API key)."""
import html
import re
import unicodedata
from collections import OrderedDict
from datetime import datetime, timedelta

from common import UTC, DataError, FETCH_POOL, cached, esc

ESPN_SITE = "https://site.api.espn.com/apis/site/v2/sports"
ESPN_V2 = "https://site.api.espn.com/apis/v2/sports"

# key -> (sport, league code, display name, emoji)
LEAGUES = OrderedDict([
    ("pl", ("soccer", "eng.1", "Premier League", "⚽")),
    ("laliga", ("soccer", "esp.1", "La Liga", "⚽")),
    ("bundesliga", ("soccer", "ger.1", "Bundesliga", "⚽")),
    ("seriea", ("soccer", "ita.1", "Serie A", "⚽")),
    ("ligue1", ("soccer", "fra.1", "Ligue 1", "⚽")),
    ("ucl", ("soccer", "uefa.champions", "Champions League", "🏆")),
    ("uel", ("soccer", "uefa.europa", "Europa League", "🏆")),
    ("mls", ("soccer", "usa.1", "MLS", "⚽")),
    ("nba", ("basketball", "nba", "NBA", "🏀")),
    ("nfl", ("football", "nfl", "NFL", "🏈")),
    ("mlb", ("baseball", "mlb", "MLB", "⚾")),
    ("nhl", ("hockey", "nhl", "NHL", "🏒")),
])


def norm(text):
    text = unicodedata.normalize("NFKD", (text or "").lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "", text)


_ALIASES = {"epl": "pl", "premier": "pl", "premierleague": "pl", "liga": "laliga", "bl": "bundesliga",
            "serie": "seriea", "ligue": "ligue1", "champions": "ucl", "championsleague": "ucl",
            "europa": "uel", "europaleague": "uel", "basketball": "nba", "hockey": "nhl", "baseball": "mlb"}
_LOOKUP = {}
for _k, _v in LEAGUES.items():
    _LOOKUP[norm(_k)] = _k
    _LOOKUP[norm(_v[2])] = _k
_LOOKUP.update(_ALIASES)


def find_league(text):
    return _LOOKUP.get(norm(text))


def parse_dt(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(UTC)
    except ValueError:
        try:
            return datetime.strptime(s, "%Y-%m-%dT%H:%MZ").replace(tzinfo=UTC)
        except ValueError:
            return None


def _score(c):
    s = c.get("score")
    if isinstance(s, dict):
        s = s.get("displayValue", s.get("value"))
    return None if s in (None, "") else str(s).split(".")[0]


def _team(c):
    t = c.get("team") or {}
    return t.get("displayName") or t.get("name") or t.get("shortDisplayName") or "TBD"


def parse_event(ev, key):
    """Defensive parser: a malformed event returns None instead of raising."""
    comp = (ev.get("competitions") or [{}])[0]
    status = ev.get("status") or comp.get("status") or {}
    stype = status.get("type") or {}
    sname = stype.get("name", "")
    comps = comp.get("competitors") or []
    if not comps:
        return None
    home = next((c for c in comps if c.get("homeAway") == "home"), comps[0])
    away = next((c for c in comps if c.get("homeAway") == "away"), comps[1] if len(comps) > 1 else {})
    state = stype.get("state")
    if state not in ("pre", "in", "post"):
        if "SCHEDULED" in sname or "POSTPONED" in sname:
            state = "pre"
        elif "FINAL" in sname or "FULL" in sname:
            state = "post"
        else:
            state = "in" if sname else "pre"
    soccer = LEAGUES[key][0] == "soccer"
    short = stype.get("shortDetail") or stype.get("detail") or ""
    clock = status.get("displayClock") or ""
    if "HALF" in sname and "FIRST" not in sname and "SECOND" not in sname:
        live = "HT"
    elif soccer:
        live = clock if clock and clock != "0'" else (short or "LIVE")
    else:
        live = short or clock or "LIVE"
    tag = ""
    if state == "post":
        tag = (short if 0 < len(short) <= 8 else "FT") if soccer else "Final"
    return {"league": key, "dt": parse_dt(ev.get("date")), "state": state, "live": live, "tag": tag,
            "postponed": any(w in sname for w in ("POSTPONED", "CANCEL", "SUSPEND")),
            "home": _team(home), "away": _team(away), "hs": _score(home), "as": _score(away)}


def fetch_events(key, start, end):
    sport, code = LEAGUES[key][0], LEAGUES[key][1]
    dates = start.strftime("%Y%m%d") if start == end else "%s-%s" % (start.strftime("%Y%m%d"), end.strftime("%Y%m%d"))
    try:
        data = cached("%s/%s/%s/scoreboard" % (ESPN_SITE, sport, code), {"dates": dates, "limit": 300}, ttl=45)
        return [p for p in (parse_event(e, key) for e in (data.get("events") or [])) if p]
    except DataError:
        return None


def fetch_many(keys, start, end):
    return OrderedDict(FETCH_POOL.map(lambda k: (k, fetch_events(k, start, end)), keys))


def local_today(tz):
    return datetime.now(UTC).astimezone(tz).date()


def fmt_time(dt, tz):
    return dt.astimezone(tz).strftime("%H:%M") if dt else "--:--"


def fmt_date(dt, tz):
    return dt.astimezone(tz).strftime("%a %d %b") if dt else "Date TBA"


def fmt_event(ev, tz):
    h, a = ev["home"], ev["away"]
    if ev["state"] == "pre":
        if ev["postponed"]:
            return "⏸ %s vs %s - postponed" % (h, a)
        return "🕒 %s  %s vs %s" % (fmt_time(ev["dt"], tz), h, a)
    score = "%s-%s" % (ev["hs"] or "0", ev["as"] or "0")
    if ev["state"] == "in":
        return "🔴 %s  %s %s %s" % (ev["live"], h, score, a)
    return "✅ %s  %s %s %s" % (ev["tag"], h, score, a)


def _group_by_date(events, tz, lines):
    last = None
    for ev in events:
        d = fmt_date(ev["dt"], tz)
        if d != last:
            if last is not None:
                lines.append("")
            lines.append("📅 " + d)
            last = d
        lines.append(fmt_event(ev, tz))


def scores_text(tz, tzname, key=None, live_only=False):
    today = local_today(tz)
    keys = [key] if key else list(LEAGUES)
    data = fetch_many(keys, today - timedelta(days=1), today + timedelta(days=1))
    if all(v is None for v in data.values()):
        raise DataError("no sports data")
    lines = []
    for k, evs in data.items():
        picked = [e for e in (evs or []) if e["state"] == "in" or
                  (not live_only and e["dt"] and e["dt"].astimezone(tz).date() == today)]
        if not picked:
            continue
        picked.sort(key=lambda e: (e["state"] != "in", e["dt"] or datetime.max.replace(tzinfo=UTC)))
        lines.append("%s %s" % (LEAGUES[k][3], LEAGUES[k][2]))
        lines += [fmt_event(e, tz) for e in picked]
        lines.append("")
    if not lines:
        where = " in %s" % LEAGUES[key][2] if key else ""
        return ("No live matches right now%s." if live_only else "No matches today%s. Try Fixtures to see what's coming up.") % where
    title = "🔴 Live now" if live_only else "📋 Today's matches"
    return "%s\n\n%s\n\nTimes shown in %s (change in ⚙️ Time zone)." % (title, "\n".join(lines).strip(), tzname)


def fixtures_text(tz, tzname, key):
    today = local_today(tz)
    evs = fetch_events(key, today, today + timedelta(days=7))
    if evs is None:
        raise DataError("no fixtures")
    up = sorted([e for e in evs if e["state"] in ("pre", "in") and e["dt"] and e["dt"].astimezone(tz).date() >= today],
                key=lambda e: e["dt"])
    name = "%s %s" % (LEAGUES[key][3], LEAGUES[key][2])
    if not up:
        return "%s\n\nNo fixtures in the next 7 days (the league may be on a break)." % name
    lines = []
    _group_by_date(up[:30], tz, lines)
    return "%s - upcoming fixtures\n\n%s\n\nTimes shown in %s." % (name, "\n".join(lines), tzname)


def results_text(tz, tzname, key):
    today = local_today(tz)
    evs = fetch_events(key, today - timedelta(days=7), today + timedelta(days=1))
    if evs is None:
        raise DataError("no results")
    done = sorted([e for e in evs if e["state"] == "post" and e["dt"]], key=lambda e: e["dt"], reverse=True)
    name = "%s %s" % (LEAGUES[key][3], LEAGUES[key][2])
    if not done:
        return "%s\n\nNo results in the last 7 days (the league may be on a break)." % name
    lines = []
    _group_by_date(done[:30], tz, lines)
    return "%s - latest results\n\n%s" % (name, "\n".join(lines))


# ---------------------------------------------------------------- tables
def _collect_groups(node, name=""):
    groups = []
    nm = node.get("name") or node.get("abbreviation") or name
    st = node.get("standings") or {}
    if st.get("entries"):
        groups.append((nm, st["entries"]))
    for child in node.get("children") or []:
        groups += _collect_groups(child, nm)
    return groups


def _stats(entry):
    out = {}
    for s in entry.get("stats") or []:
        n = s.get("name") or s.get("type")
        if n:
            out[n] = (s.get("displayValue") if s.get("displayValue") is not None else s.get("value"), s.get("value"))
    return out


def _fmt_table(entries, soccer):
    rows = []
    for e in entries:
        t = e.get("team") or {}
        rows.append((_stats(e), t.get("shortDisplayName") or t.get("displayName") or "?"))

    def rank_key(item):
        r = item[0].get("rank", (None, None))[1]
        if r is not None:
            return (0, float(r))
        return (1, -float(item[0].get("points", (0, 0))[1] or 0))

    rows.sort(key=rank_key)

    def g(sm, *names):
        for n in names:
            if n in sm and sm[n][0] is not None:
                return str(sm[n][0])
        return "-"

    if soccer:
        lines = ["#  Team            P  W  D  L   GD  Pts"]
        for i, (sm, name) in enumerate(rows[:24], 1):
            lines.append("%-2s %-14s %2s %2s %2s %2s %4s %4s" % (
                i, name[:14], g(sm, "gamesPlayed"), g(sm, "wins"), g(sm, "ties", "draws"), g(sm, "losses"),
                g(sm, "pointDifferential", "goalDifference"), g(sm, "points")))
    else:
        lines = ["#  Team            W   L   PCT"]
        for i, (sm, name) in enumerate(rows[:20], 1):
            lines.append("%-2s %-14s %3s %3s %5s" % (i, name[:14], g(sm, "wins"), g(sm, "losses"), g(sm, "winPercent", "winPct")))
    return "\n".join(lines)


def table_blocks(key):
    """Return a list of HTML messages (one per group/conference)."""
    sport, code, name, emoji = LEAGUES[key]
    data = cached("%s/%s/%s/standings" % (ESPN_V2, sport, code), None, ttl=300)
    groups = _collect_groups(data)
    if not groups:
        return ["%s %s\n\nNo table is available right now (the season may not have started)." % (emoji, esc(name))]
    out = []
    for gname, entries in groups[:6]:
        title = "%s %s" % (emoji, name) + (" - %s" % gname if gname and len(groups) > 1 else "")
        out.append("<b>%s</b>\n<pre>%s</pre>" % (esc(title), esc(_fmt_table(entries, sport == "soccer"))))
    return out
