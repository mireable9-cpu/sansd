"""News (BBC RSS), daily content (Wikipedia feed + built-in quotes) and weather (Open-Meteo). No API keys."""
import email.utils
import html
import xml.etree.ElementTree as ET
from collections import OrderedDict
from datetime import date, datetime

from common import UTC, DataError, ToolError, cached, esc

BBC = "https://feeds.bbci.co.uk/"
NEWS_TOPICS = OrderedDict([
    ("top", ("🌍 Top stories", "news/rss.xml")),
    ("world", ("🌐 World", "news/world/rss.xml")),
    ("africa", ("🌍 Africa", "news/world/africa/rss.xml")),
    ("business", ("💼 Business", "news/business/rss.xml")),
    ("technology", ("💻 Technology", "news/technology/rss.xml")),
    ("science", ("🔬 Science & Environment", "news/science_and_environment/rss.xml")),
    ("health", ("🩺 Health", "news/health/rss.xml")),
    ("entertainment", ("🎬 Entertainment & Arts", "news/entertainment_and_arts/rss.xml")),
])
SPORT_TOPICS = OrderedDict([
    ("sport", ("🏆 Top sport", "sport/rss.xml")),
    ("football", ("⚽ Football", "sport/football/rss.xml")),
    ("cricket", ("🏏 Cricket", "sport/cricket/rss.xml")),
    ("f1", ("🏎 Formula 1", "sport/formula1/rss.xml")),
    ("tennis", ("🎾 Tennis", "sport/tennis/rss.xml")),
    ("rugby", ("🏉 Rugby Union", "sport/rugby-union/rss.xml")),
    ("golf", ("⛳ Golf", "sport/golf/rss.xml")),
    ("boxing", ("🥊 Boxing", "sport/boxing/rss.xml")),
    ("athletics", ("🏃 Athletics", "sport/athletics/rss.xml")),
])
ALL_TOPICS = OrderedDict(list(NEWS_TOPICS.items()) + list(SPORT_TOPICS.items()))


def _ago(dt):
    if not dt:
        return ""
    secs = (datetime.now(UTC) - dt).total_seconds()
    if secs < 0 or secs > 14 * 86400:
        return dt.strftime("%d %b")
    if secs < 3600:
        return "%d min ago" % max(1, int(secs // 60))
    if secs < 86400:
        return "%d h ago" % int(secs // 3600)
    return "%d d ago" % int(secs // 86400)


def parse_rss(raw):
    items = []
    for it in ET.fromstring(raw).iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        pub = it.findtext("pubDate")
        dt = None
        if pub:
            try:
                dt = email.utils.parsedate_to_datetime(pub).astimezone(UTC)
            except Exception:
                dt = None
        if title and link:
            items.append((title, link, dt))
    return items


def headlines(topic, count=8):
    label, path = ALL_TOPICS[topic]
    try:
        items = parse_rss(cached(BBC + path, None, ttl=300, kind="raw"))
    except ET.ParseError:
        raise DataError("bad feed")
    return label, items[:count]


def news_html(topic):
    label, items = headlines(topic)
    if not items:
        return "No news found for %s right now." % esc(label)
    lines = ["📰 <b>%s</b>\n" % esc(label)]
    for n, (title, link, dt) in enumerate(items, 1):
        when = _ago(dt)
        lines.append('%d. <a href="%s">%s</a>%s' % (n, html.escape(link, quote=True), esc(title),
                                                   ("  <i>%s</i>" % when) if when else ""))
    lines.append("\nSource: BBC")
    return "\n".join(lines)


# ---------------------------------------------------------------- daily
WIKI = "https://api.wikimedia.org/feed/v1/wikipedia/en/"

QUOTES = [
    ("The only thing we have to fear is fear itself.", "Franklin D. Roosevelt"),
    ("Injustice anywhere is a threat to justice everywhere.", "Martin Luther King Jr."),
    ("The journey of a thousand miles begins with a single step.", "Lao Tzu"),
    ("Education is the most powerful weapon which you can use to change the world.", "Nelson Mandela"),
    ("The unexamined life is not worth living.", "Socrates"),
    ("Imagination is more important than knowledge.", "Albert Einstein"),
    ("I think, therefore I am.", "René Descartes"),
    ("The only way to do great work is to love what you do.", "Steve Jobs"),
    ("Float like a butterfly, sting like a bee.", "Muhammad Ali"),
    ("I've failed over and over and over again in my life. And that is why I succeed.", "Michael Jordan"),
    ("Well done is better than well said.", "Benjamin Franklin"),
    ("The best way to predict the future is to invent it.", "Alan Kay"),
    ("We are what we repeatedly do. Excellence, then, is not an act, but a habit.", "Will Durant"),
    ("That which does not kill us makes us stronger.", "Friedrich Nietzsche"),
    ("Fall seven times, stand up eight.", "Japanese proverb"),
    ("A smooth sea never made a skilled sailor.", "Proverb"),
    ("Slow and steady wins the race.", "Aesop"),
    ("If you want to go fast, go alone. If you want to go far, go together.", "African proverb"),
    ("Many hands make light work.", "Proverb"),
    ("Actions speak louder than words.", "Proverb"),
    ("Rome wasn't built in a day.", "Proverb"),
    ("Practice makes perfect.", "Proverb"),
    ("A journey is best measured in friends, rather than miles.", "Tim Cahill"),
    ("The harder I work, the luckier I get.", "Samuel Goldwyn"),
    ("Knowledge is power.", "Francis Bacon"),
    ("To be, or not to be, that is the question.", "William Shakespeare"),
    ("All that glitters is not gold.", "William Shakespeare"),
    ("The pen is mightier than the sword.", "Edward Bulwer-Lytton"),
    ("Do not go where the path may lead; go instead where there is no path and leave a trail.", "Ralph Waldo Emerson"),
    ("Nothing in life is to be feared, it is only to be understood.", "Marie Curie"),
]


def quote_html(day):
    text, who = QUOTES[day.toordinal() % len(QUOTES)]
    return "💬 <b>Quote of the day</b>\n\n<i>“%s”</i>\n— %s" % (esc(text), esc(who))


def onthisday_html(day):
    data = cached("%sonthisday/selected/%02d/%02d" % (WIKI, day.month, day.day), None, ttl=3600)
    events = [e for e in (data.get("selected") or []) if e.get("text") and e.get("year") is not None]
    if not events:
        return "📜 <b>On this day</b>\n\nNo events found for today."
    events.sort(key=lambda e: e["year"])
    step = max(1, len(events) // 6)
    picked = events[::step][:6]
    lines = ["📜 <b>On this day - %s</b>\n" % day.strftime("%d %B")]
    lines += ["• <b>%s</b> - %s" % (esc(e["year"]), esc(e["text"])) for e in picked]
    lines.append("\nSource: Wikipedia")
    return "\n".join(lines)


def featured_html(day):
    data = cached("%sfeatured/%d/%02d/%02d" % (WIKI, day.year, day.month, day.day), None, ttl=3600)
    tfa = data.get("tfa")
    if not tfa or not tfa.get("title"):
        return "⭐ <b>Featured article</b>\n\nNo featured article is available today."
    extract = (tfa.get("extract") or "").strip()
    if len(extract) > 650:
        cut = extract[:650]
        extract = cut[:cut.rfind(". ") + 1] if ". " in cut else cut.rstrip() + "…"
    url = ((tfa.get("content_urls") or {}).get("desktop") or {}).get("page", "")
    link = '\n\n<a href="%s">Read the full article</a>' % html.escape(url, quote=True) if url else ""
    return "⭐ <b>Today's featured article</b>\n<b>%s</b>\n\n%s%s\n\nSource: Wikipedia" % (
        esc(tfa["title"]), esc(extract), link)


def digest_html(day):
    parts = ["☀️ <b>Your daily digest - %s</b>" % day.strftime("%A %d %B"), "", quote_html(day), ""]
    try:
        label, items = headlines("top", 3)
        parts.append("📰 <b>Top headlines</b>")
        parts += ['• <a href="%s">%s</a>' % (html.escape(l, quote=True), esc(t)) for t, l, _ in items]
        parts.append("")
    except Exception:
        pass
    try:
        data = cached("%sonthisday/selected/%02d/%02d" % (WIKI, day.month, day.day), None, ttl=3600)
        events = sorted([e for e in (data.get("selected") or []) if e.get("text") and e.get("year") is not None],
                        key=lambda e: e["year"])
        if events:
            parts.append("📜 <b>On this day</b>")
            step = max(1, len(events) // 3)
            parts += ["• <b>%s</b> - %s" % (esc(e["year"]), esc(e["text"][:160])) for e in events[::step][:3]]
    except Exception:
        pass
    return "\n".join(parts).strip()


# ---------------------------------------------------------------- weather
WMO = {0: "Clear sky ☀️", 1: "Mostly clear 🌤", 2: "Partly cloudy ⛅", 3: "Overcast ☁️", 45: "Fog 🌫", 48: "Fog 🌫",
       51: "Light drizzle 🌦", 53: "Drizzle 🌦", 55: "Heavy drizzle 🌧", 61: "Light rain 🌦", 63: "Rain 🌧",
       65: "Heavy rain 🌧", 71: "Light snow 🌨", 73: "Snow 🌨", 75: "Heavy snow ❄️", 80: "Rain showers 🌦",
       81: "Rain showers 🌧", 82: "Violent showers ⛈", 95: "Thunderstorm ⛈", 96: "Thunderstorm with hail ⛈",
       99: "Thunderstorm with hail ⛈"}


def weather_html(city):
    city = city.strip()
    if not city or len(city) > 60:
        raise ToolError("Send a city name, like Lagos or London.")
    geo = cached("https://geocoding-api.open-meteo.com/v1/search",
                 {"name": city, "count": 1, "language": "en", "format": "json"}, ttl=86400)
    results = geo.get("results") or []
    if not results:
        raise ToolError("I couldn't find a place called '%s'. Check the spelling or try a bigger nearby city." % city[:40])
    p = results[0]
    data = cached("https://api.open-meteo.com/v1/forecast", {
        "latitude": p["latitude"], "longitude": p["longitude"], "timezone": "auto", "forecast_days": 3,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
    }, ttl=600)
    cur, daily = data.get("current") or {}, data.get("daily") or {}
    if "temperature_2m" not in cur:
        raise DataError("no weather data")
    place = ", ".join(x for x in (p.get("name"), p.get("admin1"), p.get("country")) if x)
    lines = ["🌦 <b>%s</b>" % esc(place), "",
             "<b>Now:</b> %s" % esc(WMO.get(cur.get("weather_code"), "Weather")),
             "Temperature %.0f°C (feels like %.0f°C)" % (cur["temperature_2m"], cur.get("apparent_temperature", cur["temperature_2m"])),
             "Humidity %s%%  |  Wind %.0f km/h" % (cur.get("relative_humidity_2m", "-"), cur.get("wind_speed_10m", 0)), "",
             "<b>Next days</b>"]
    for i, day in enumerate(daily.get("time") or []):
        try:
            name = datetime.strptime(day, "%Y-%m-%d").strftime("%a %d %b")
            rain = (daily.get("precipitation_probability_max") or [None] * 9)[i]
            lines.append("%s: %s, %.0f° / %.0f°%s" % (
                name, esc(WMO.get(daily["weather_code"][i], "Weather")), daily["temperature_2m_max"][i],
                daily["temperature_2m_min"][i], (", rain %s%%" % rain) if rain is not None else ""))
        except (KeyError, IndexError, ValueError, TypeError):
            continue
    lines.append("\nSource: Open-Meteo")
    return "\n".join(lines)
