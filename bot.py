"""DailyHub - a free all-in-one Telegram bot: sports, news, daily reads, weather and games.
Python standard library only. No API keys, no database: nothing you send is saved.
Required environment variable: BOT_TOKEN
"""
import json
import logging
import os
import random
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import games
import info
import sports
from common import UTC, DataError, ToolError, esc, parse_tz, split_message

logging.basicConfig(
    level=logging.INFO, stream=sys.stdout, format="%(asctime)s %(levelname)s %(message)s"
)

TOKEN = os.environ.get("BOT_TOKEN", "").strip()
BOT_NAME = os.environ.get("BOT_NAME", "DailyHub")
CONTACT = os.environ.get("CONTACT", "").strip()  # optional, e.g. @yourname - shown in /about

USER_TZ = {}   # user_id -> (tzinfo, label); memory only
STATE = {}     # user_id -> dict with "mode" and per-game state; memory only
DATA_ERROR = "⚠️ I couldn't load that right now. Please try again in a minute."


# =====================================================================
#  TELEGRAM API
# =====================================================================
def api(method, **params):
    req = urllib.request.Request(
        "https://api.telegram.org/bot%s/%s" % (TOKEN, method),
        data=json.dumps(params).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8")).get("result")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "ignore")
        if "message is not modified" not in body:
            logging.error("Telegram error %s on %s: %s", e.code, method, body[:200])
        return None


def btn(text, data):
    return {"text": text, "callback_data": data}


def markup(rows):
    return {"inline_keyboard": rows}


HOME = [btn("🏠 Menu", "home")]


def send(chat_id, text, kb=None, html_mode=True):
    params = {"chat_id": chat_id, "text": text[:4096], "link_preview_options": {"is_disabled": True}}
    if kb:
        params["reply_markup"] = kb
    if html_mode:
        params["parse_mode"] = "HTML"
    return api("sendMessage", **params)


def show(chat_id, mid, text, kb=None):
    """Edit the menu message in place when possible, otherwise send a new one."""
    if mid:
        params = {"chat_id": chat_id, "message_id": mid, "text": text[:4096], "parse_mode": "HTML",
                  "link_preview_options": {"is_disabled": True}}
        if kb:
            params["reply_markup"] = kb
        api("editMessageText", **params)
    else:
        send(chat_id, text, kb)


def send_plain_long(chat_id, text, kb=None):
    parts = split_message(text)
    for i, part in enumerate(parts):
        send(chat_id, part, kb if i == len(parts) - 1 else None, html_mode=False)


def user_state(uid):
    return STATE.setdefault(uid, {})


def user_tz(uid):
    return USER_TZ.get(uid, (UTC, "UTC"))


def today_for(uid):
    return datetime.now(UTC).astimezone(user_tz(uid)[0]).date()


def grid(buttons, per_row=2):
    return [buttons[i:i + per_row] for i in range(0, len(buttons), per_row)]


# =====================================================================
#  MENUS
# =====================================================================
def welcome_text():
    return ("👋 <b>Welcome to %s!</b>\n\nSports scores, news, daily reads, weather and games - all in one free bot.\n"
            "No sign-up, nothing saved.\n\n👇 Pick a section:" % esc(BOT_NAME))


MAIN_KB = markup([
    [btn("⚽ Sports", "m:sports"), btn("📰 News", "m:news")],
    [btn("☀️ Daily", "m:daily"), btn("🎮 Games", "m:games")],
    [btn("🌦 Weather", "m:weather"), btn("⚙️ Time zone", "m:tz")],
    [btn("ℹ️ Help", "m:help")],
])

SPORTS_KB = markup([
    [btn("🔴 Live now", "sp:live"), btn("📋 Today", "sp:today")],
    [btn("📅 Fixtures", "sp:fixtures"), btn("✅ Results", "sp:results")],
    [btn("📊 Tables", "sp:table"), btn("📰 Sports news", "sp:news")],
    HOME,
])
DAILY_KB = markup([
    [btn("☀️ Daily digest", "dl:digest"), btn("📜 On this day", "dl:history")],
    [btn("⭐ Featured article", "dl:featured"), btn("💬 Quote of the day", "dl:quote")],
    HOME,
])
GAMES_KB = markup([
    [btn("🧠 Trivia", "g:trivia"), btn("🔢 Guess the number", "g:guess")],
    [btn("✊ Rock Paper Scissors", "g:rps"), btn("🎲 Dice", "g:dice")],
    [btn("🔤 Hangman", "g:hang"), btn("❌ Tic-Tac-Toe", "g:ttt")],
    HOME,
])


def news_kb():
    rows = grid([btn(label, "nw:" + k) for k, (label, _) in info.NEWS_TOPICS.items()])
    return markup(rows + [HOME])


def sport_news_kb():
    rows = grid([btn(label, "nw:" + k) for k, (label, _) in info.SPORT_TOPICS.items()])
    return markup(rows + [[btn("⬅️ Sports", "m:sports")], HOME])


def league_kb(action):
    rows = grid([btn("%s %s" % (v[3], v[2]), "lg:%s:%s" % (action, k)) for k, v in sports.LEAGUES.items()])
    return markup(rows + [[btn("⬅️ Sports", "m:sports")], HOME])


HELP_TEXT = (
    "ℹ️ <b>%s - what I can do</b>\n\n"
    "⚽ <b>Sports</b> - live scores, today's matches, fixtures, results, league tables and sports news\n"
    "📰 <b>News</b> - headlines on world, business, tech, science, health and more\n"
    "☀️ <b>Daily</b> - daily digest, on this day, featured article, quote of the day\n"
    "🌦 <b>Weather</b> - forecast for any city\n"
    "🎮 <b>Games</b> - trivia, guess the number, rock paper scissors, dice, hangman, tic-tac-toe\n\n"
    "<b>Shortcuts</b>\n/scores  /live  /fixtures pl  /results laliga  /table ucl  /news  /daily  /history  /quote\n"
    "/weather Lagos  /tz Lagos  /trivia  /guess  /hangman  /ttt  /rps  /dice\n\n"
    "Leagues: pl, laliga, bundesliga, seriea, ligue1, ucl, uel, mls, nba, nfl, mlb, nhl\n\n"
    "Other: /privacy  /about  /status  /cancel" % esc(BOT_NAME)
)
PRIVACY_TEXT = (
    "🔒 <b>Privacy</b>\n\n"
    "• I only use what you send to answer you, then forget it.\n"
    "• Nothing is saved to a database. No accounts, no analytics, nothing sold or shared.\n"
    "• Your time zone and game progress are kept in memory only and disappear when the bot restarts.\n"
    "• I don't write your messages to my logs.\n"
    "• To fetch scores, news, weather and daily content I ask public data services; I never send them your "
    "messages or your identity (a city name for weather is the only thing passed on).\n"
    "• Telegram stores your chat as usual. Please don't send passwords or other secrets to any bot."
)


# =====================================================================
#  SPORTS / NEWS / DAILY / WEATHER ACTIONS
# =====================================================================
def do_sports(chat_id, uid, action, key=None):
    tz, label = user_tz(uid)
    api("sendChatAction", chat_id=chat_id, action="typing")
    try:
        if action in ("live", "today"):
            text = sports.scores_text(tz, label, key, live_only=(action == "live"))
            send_plain_long(chat_id, text, markup([[btn("🔄 Refresh", "sp:" + action)],
                                                   [btn("⬅️ Sports", "m:sports")]]))
        elif action in ("fixtures", "results"):
            fn = sports.fixtures_text if action == "fixtures" else sports.results_text
            send_plain_long(chat_id, fn(tz, label, key), markup([[btn("⬅️ Leagues", "sp:" + action)], HOME]))
        elif action == "table":
            blocks = sports.table_blocks(key)
            for i, block in enumerate(blocks):
                send(chat_id, block, markup([[btn("⬅️ Leagues", "sp:table")], HOME]) if i == len(blocks) - 1 else None)
    except DataError as e:
        logging.warning("Sports %s failed: %s", action, e)
        send(chat_id, DATA_ERROR, markup([HOME]))


def do_news(chat_id, topic):
    api("sendChatAction", chat_id=chat_id, action="typing")
    back = "sp:news" if topic in info.SPORT_TOPICS else "m:news"
    try:
        send(chat_id, info.news_html(topic), markup([[btn("⬅️ Topics", back)], HOME]))
    except DataError as e:
        logging.warning("News %s failed: %s", topic, e)
        send(chat_id, DATA_ERROR, markup([HOME]))


def do_daily(chat_id, uid, what):
    day = today_for(uid)
    api("sendChatAction", chat_id=chat_id, action="typing")
    try:
        text = {"digest": info.digest_html, "history": info.onthisday_html,
                "featured": info.featured_html, "quote": info.quote_html}[what](day)
    except DataError as e:
        logging.warning("Daily %s failed: %s", what, e)
        send(chat_id, DATA_ERROR, markup([HOME]))
        return
    send(chat_id, text, markup([[btn("⬅️ Daily", "m:daily")], HOME]))


def do_weather(chat_id, city):
    api("sendChatAction", chat_id=chat_id, action="typing")
    try:
        text = info.weather_html(city)
    except ToolError as e:
        send(chat_id, "⚠️ %s" % e, markup([HOME]))
        return
    except DataError as e:
        logging.warning("Weather failed: %s", e)
        send(chat_id, DATA_ERROR, markup([HOME]))
        return
    send(chat_id, text + "\n\n<i>Send another city, or tap Menu.</i>", markup([HOME]))


def start_mode(chat_id, uid, mid, mode):
    user_state(uid)["mode"] = mode
    if mode == "weather":
        show(chat_id, mid, "🌦 <b>Weather</b>\n\nSend me a city name, like <code>Lagos</code> or <code>London</code>.", markup([HOME]))
    elif mode == "tz":
        tz, label = user_tz(uid)
        show(chat_id, mid, "⚙️ <b>Time zone</b>\n\nYour time zone: <b>%s</b>\n\nSend your city or UTC offset to change it, "
                           "for example <code>Lagos</code>, <code>London</code> or <code>+1</code>. "
                           "It's used for kick-off times." % esc(label), markup([HOME]))


# =====================================================================
#  GAMES
# =====================================================================
def trivia_menu(chat_id, mid):
    rows = grid([btn(label, "tv:" + k) for k, (label, _) in games.TRIVIA.items()] + [btn("🎲 Mixed", "tv:mixed")])
    show(chat_id, mid, "🧠 <b>Trivia</b>\n\n5 questions per round. Pick a category:",
         markup(rows + [[btn("⬅️ Games", "m:games")], HOME]))


def trivia_view(chat_id, mid, uid):
    t = user_state(uid)["trivia"]
    q = t["qs"][t["i"]]
    rows = [[btn("%s. %s" % ("ABCD"[j], opt), "ta:%d" % j)] for j, opt in enumerate(q["opts"])]
    show(chat_id, mid, "🧠 <b>Trivia - %s</b>\nQuestion %d of %d\n\n%s" % (
        esc(t["label"]), t["i"] + 1, len(t["qs"]), esc(q["q"])), markup(rows + [HOME]))


def trivia_answer(chat_id, mid, uid, choice):
    t = user_state(uid).get("trivia")
    if not t or t["answered"] or not (0 <= choice < 4):
        return
    q = t["qs"][t["i"]]
    t["answered"] = True
    right = choice == q["answer"]
    t["score"] += 1 if right else 0
    last = t["i"] == len(t["qs"]) - 1
    verdict = "✅ <b>Correct!</b>" if right else "❌ <b>Not quite.</b> The answer is <b>%s</b>." % esc(q["opts"][q["answer"]])
    show(chat_id, mid, "🧠 <b>Trivia - %s</b>\nQuestion %d of %d\n\n%s\n\n%s\n\nScore: %d" % (
        esc(t["label"]), t["i"] + 1, len(t["qs"]), esc(q["q"]), verdict, t["score"]),
         markup([[btn("🏁 See my score" if last else "Next question ➡️", "tn")], HOME]))


def trivia_next(chat_id, mid, uid):
    t = user_state(uid).get("trivia")
    if not t or not t["answered"]:
        return
    t["i"] += 1
    t["answered"] = False
    if t["i"] >= len(t["qs"]):
        total = len(t["qs"])
        show(chat_id, mid, "🏁 <b>Trivia finished!</b>\n\nYou scored <b>%d / %d</b>\n%s" % (
            t["score"], total, games.trivia_verdict(t["score"], total)),
             markup([[btn("🔄 Play again", "g:trivia")], [btn("⬅️ Games", "m:games")], HOME]))
        user_state(uid).pop("trivia", None)
    else:
        trivia_view(chat_id, mid, uid)


def start_guess(chat_id, mid, uid):
    st = user_state(uid)
    st["mode"] = "guess"
    st["guess"] = {"n": random.randint(1, 100), "tries": 0, "lo": 1, "hi": 100}
    show(chat_id, mid, "🔢 <b>Guess the number</b>\n\nI'm thinking of a number between <b>1</b> and <b>100</b>.\n"
                       "Send your guess!", markup([[btn("🏳️ Give up", "gv")], HOME]))


def guess_input(chat_id, uid, text):
    st = user_state(uid)
    g = st.get("guess")
    if not g:
        st["mode"] = None
        return
    if not re.fullmatch(r"\s*\d{1,4}\s*", text):
        send(chat_id, "Send a whole number between 1 and 100.", markup([[btn("🏳️ Give up", "gv")], HOME]))
        return
    n = int(text)
    if not 1 <= n <= 100:
        send(chat_id, "Pick a number between 1 and 100.", markup([[btn("🏳️ Give up", "gv")], HOME]))
        return
    g["tries"] += 1
    if n == g["n"]:
        st["mode"] = None
        st.pop("guess")
        send(chat_id, "🎉 <b>Correct!</b> It was <b>%d</b>. You got it in <b>%d</b> %s." % (
            n, g["tries"], "try" if g["tries"] == 1 else "tries"),
             markup([[btn("🔄 Play again", "g:guess")], [btn("⬅️ Games", "m:games")], HOME]))
        return
    if n < g["n"]:
        g["lo"] = max(g["lo"], n + 1)
        hint = "⬆️ Higher!"
    else:
        g["hi"] = min(g["hi"], n - 1)
        hint = "⬇️ Lower!"
    send(chat_id, "%s  The number is between <b>%d</b> and <b>%d</b>. (Tries: %d)" % (hint, g["lo"], g["hi"], g["tries"]),
         markup([[btn("🏳️ Give up", "gv")], HOME]))


def give_up(chat_id, mid, uid):
    st = user_state(uid)
    g = st.pop("guess", None)
    st["mode"] = None
    if g:
        show(chat_id, mid, "🏳️ The number was <b>%d</b>. Better luck next time!" % g["n"],
             markup([[btn("🔄 Play again", "g:guess")], [btn("⬅️ Games", "m:games")], HOME]))


def rps_view(chat_id, mid, uid, note=""):
    s = user_state(uid).setdefault("rps", {"win": 0, "lose": 0, "tie": 0})
    rows = [[btn(label, "rp:" + k) for k, label in games.RPS.items()], [btn("⬅️ Games", "m:games"), HOME[0]]]
    show(chat_id, mid, "✊✋✌️ <b>Rock Paper Scissors</b>\n\n%sScore - You: %d | Me: %d | Ties: %d\n\nChoose your move:" % (
        note, s["win"], s["lose"], s["tie"]), markup(rows))


def rps_move(chat_id, mid, uid, move):
    if move not in games.RPS:
        return
    s = user_state(uid).setdefault("rps", {"win": 0, "lose": 0, "tie": 0})
    bot_move, result = games.rps_play(move)
    s[result] += 1
    text = {"win": "🎉 You win!", "lose": "😎 I win!", "tie": "🤝 It's a tie!"}[result]
    rps_view(chat_id, mid, uid, "You: %s\nMe: %s\n<b>%s</b>\n\n" % (games.RPS[move], games.RPS[bot_move], text))


DICE = {"dice": "🎲", "dart": "🎯", "ball": "🏀", "foot": "⚽", "bowl": "🎳"}


def dice_kb():
    return markup([[btn(e, "dc:" + k) for k, e in DICE.items()], [btn("⬅️ Games", "m:games"), HOME[0]]])


def start_hangman(chat_id, mid, uid):
    user_state(uid)["hang"] = games.new_hangman()
    hang_view(chat_id, mid, uid)


def hang_view(chat_id, mid, uid):
    h = user_state(uid)["hang"]
    status = games.hangman_status(h)
    wrong = sorted(l for l in h["guessed"] if l not in h["word"])
    text = "🔤 <b>Hangman</b> - category: %s\n\n<pre>%s</pre>\n<code>%s</code>\n\nWrong letters: %s  (%d/%d)" % (
        esc(h["cat"]), games.HANG_ART[h["wrong"]], games.hangman_masked(h, reveal=(status != "playing")),
        " ".join(l.upper() for l in wrong) or "-", h["wrong"], games.MAX_WRONG)
    if status == "playing":
        letters = [btn(c.upper(), "hm:" + c) for c in "abcdefghijklmnopqrstuvwxyz" if c not in h["guessed"]]
        show(chat_id, mid, text + "\n\nPick a letter:", markup(grid(letters, 7) + [HOME]))
    else:
        text += "\n\n🎉 <b>You won!</b>" if status == "won" else "\n\n💀 <b>Game over.</b> The word was <b>%s</b>." % esc(h["word"].upper())
        show(chat_id, mid, text, markup([[btn("🔄 Play again", "g:hang")], [btn("⬅️ Games", "m:games")], HOME]))


def ttt_view(chat_id, mid, uid, note="Your move - you are ❌"):
    ttt = user_state(uid)["ttt"]
    b = ttt["board"]
    over = ttt["over"]
    rows = []
    for r in range(3):
        row = []
        for c in range(3):
            i = r * 3 + c
            label = {"X": "❌", "O": "⭕", "": "▫️"}[b[i]]
            row.append(btn(label, "tt:%d" % i if (not b[i] and not over) else "noop"))
        rows.append(row)
    rows.append([btn("🔄 New game", "g:ttt")] if over else [btn("⬅️ Games", "m:games")])
    rows.append(HOME)
    show(chat_id, mid, "❌⭕ <b>Tic-Tac-Toe</b>\n\n%s" % note, markup(rows))


def ttt_move(chat_id, mid, uid, i):
    ttt = user_state(uid).get("ttt")
    if not ttt or ttt["over"] or not (0 <= i < 9) or ttt["board"][i]:
        return
    b = ttt["board"]
    b[i] = "X"
    if games.ttt_winner(b) == "X":
        ttt["over"] = True
        return ttt_view(chat_id, mid, uid, "🎉 <b>You win!</b>")
    if games.ttt_full(b):
        ttt["over"] = True
        return ttt_view(chat_id, mid, uid, "🤝 <b>It's a draw!</b>")
    b[games.ttt_bot_move(b)] = "O"
    if games.ttt_winner(b) == "O":
        ttt["over"] = True
        return ttt_view(chat_id, mid, uid, "😎 <b>I win this one!</b>")
    if games.ttt_full(b):
        ttt["over"] = True
        return ttt_view(chat_id, mid, uid, "🤝 <b>It's a draw!</b>")
    ttt_view(chat_id, mid, uid)


def start_game(chat_id, mid, uid, game):
    user_state(uid)["mode"] = None
    if game == "trivia":
        trivia_menu(chat_id, mid)
    elif game == "guess":
        start_guess(chat_id, mid, uid)
    elif game == "rps":
        rps_view(chat_id, mid, uid)
    elif game == "dice":
        show(chat_id, mid, "🎲 <b>Dice</b>\n\nTap an emoji to roll it:", dice_kb())
    elif game == "hang":
        start_hangman(chat_id, mid, uid)
    elif game == "ttt":
        user_state(uid)["ttt"] = {"board": [""] * 9, "over": False}
        ttt_view(chat_id, mid, uid)


# =====================================================================
#  STATUS + COMMANDS
# =====================================================================
def do_status(chat_id):
    api("sendChatAction", chat_id=chat_id, action="typing")
    today = datetime.now(UTC).date()
    checks = [
        ("Sports scores (ESPN)", lambda: "%d matches in a 7-day window" % len(
            sports.fetch_events("pl", today - timedelta(days=3), today + timedelta(days=3)))),
        ("League tables (ESPN)", lambda: "%d table(s)" % len(sports.table_blocks("pl"))),
        ("News (BBC)", lambda: "%d headlines" % len(info.headlines("top", 50)[1])),
        ("Daily - on this day (Wikipedia)", lambda: "%d chars" % len(info.onthisday_html(today))),
        ("Weather (Open-Meteo)", lambda: "%d chars" % len(info.weather_html("London"))),
    ]
    lines = ["🔧 <b>Feed status</b>", ""]
    for name, fn in checks:
        try:
            lines.append("✅ %s: %s" % (esc(name), esc(fn())))
        except TypeError:
            lines.append("❌ %s: no data returned" % esc(name))
        except Exception as e:
            lines.append("❌ %s: %s" % (esc(name), esc(str(e)[:80])))
    send(chat_id, "\n".join(lines), markup([HOME]))


def league_arg(chat_id, arg):
    key = sports.find_league(arg)
    if not key:
        send(chat_id, "I don't know the league '%s'. Leagues: %s" % (esc(arg[:30]), ", ".join(sports.LEAGUES)), markup([HOME]))
    return key


def on_command(chat_id, uid, cmd, arg):
    st = user_state(uid)
    if cmd in ("start", "menu"):
        st["mode"] = None
        send(chat_id, welcome_text() if cmd == "start" else "👇 Pick a section:", MAIN_KB)
    elif cmd in ("help", "tools"):
        send(chat_id, HELP_TEXT, MAIN_KB)
    elif cmd == "privacy":
        send(chat_id, PRIVACY_TEXT, markup([HOME]))
    elif cmd == "about":
        text = "%s - a free all-in-one bot: sports, news, daily reads, weather and games. No sign-up, nothing saved." % esc(BOT_NAME)
        send(chat_id, text + ("\nContact: %s" % esc(CONTACT) if CONTACT else ""), markup([HOME]))
    elif cmd == "cancel":
        st.clear()
        send(chat_id, "Okay, cancelled. 👇 Pick a section:", MAIN_KB)
    elif cmd == "status":
        do_status(chat_id)
    elif cmd == "sports":
        send(chat_id, "⚽ <b>Sports</b>", SPORTS_KB)
    elif cmd == "games":
        send(chat_id, "🎮 <b>Games</b>", GAMES_KB)
    elif cmd in ("scores", "today", "live"):
        key = league_arg(chat_id, arg) if arg else None
        if not arg or key:
            do_sports(chat_id, uid, "live" if cmd == "live" else "today", key)
    elif cmd in ("fixtures", "results", "table", "standings"):
        action = "table" if cmd == "standings" else cmd
        if not arg:
            send(chat_id, "Choose a league:", league_kb(action))
        else:
            key = league_arg(chat_id, arg)
            if key:
                do_sports(chat_id, uid, action, key)
    elif cmd == "news":
        if not arg:
            send(chat_id, "📰 <b>Choose a topic:</b>", news_kb())
        else:
            topic = next((k for k in info.ALL_TOPICS if k == re.sub(r"[^a-z0-9]", "", arg.lower())), None)
            topic = topic or {"soccer": "football", "formula1": "f1", "tech": "technology"}.get(arg.lower())
            if topic:
                do_news(chat_id, topic)
            else:
                send(chat_id, "I don't have that topic. Pick one:", news_kb())
    elif cmd in ("daily", "digest"):
        do_daily(chat_id, uid, "digest")
    elif cmd in ("history", "onthisday"):
        do_daily(chat_id, uid, "history")
    elif cmd == "quote":
        do_daily(chat_id, uid, "quote")
    elif cmd == "featured":
        do_daily(chat_id, uid, "featured")
    elif cmd == "weather":
        if arg:
            st["mode"] = "weather"
            do_weather(chat_id, arg)
        else:
            start_mode(chat_id, uid, None, "weather")
    elif cmd in ("tz", "timezone"):
        if arg:
            try:
                USER_TZ[uid] = parse_tz(arg)
                tz, label = USER_TZ[uid]
                send(chat_id, "✅ Time zone set to <b>%s</b>. It's %s there now." % (
                    esc(label), datetime.now(UTC).astimezone(tz).strftime("%H:%M")), markup([HOME]))
            except ToolError as e:
                send(chat_id, "⚠️ %s" % esc(e), markup([HOME]))
        else:
            start_mode(chat_id, uid, None, "tz")
    elif cmd in ("trivia", "guess", "rps", "dice", "hangman", "ttt", "tictactoe"):
        start_game(chat_id, None, uid, {"hangman": "hang", "tictactoe": "ttt"}.get(cmd, cmd))


# =====================================================================
#  CALLBACKS + MESSAGES
# =====================================================================
def on_callback(cb):
    api("answerCallbackQuery", callback_query_id=cb["id"])
    data = cb.get("data", "")
    message = cb.get("message")
    if not message or data == "noop":
        return
    chat_id = message["chat"]["id"]
    mid = message["message_id"]
    uid = cb["from"]["id"]
    kind, _, arg = data.partition(":")
    st = user_state(uid)

    if data == "home":
        st["mode"] = None
        show(chat_id, mid, "👇 <b>Pick a section:</b>", MAIN_KB)
    elif kind == "m":
        st["mode"] = None
        if arg == "sports":
            show(chat_id, mid, "⚽ <b>Sports</b>\n\nScores, fixtures, results, tables and sports news.", SPORTS_KB)
        elif arg == "news":
            show(chat_id, mid, "📰 <b>News</b>\n\nChoose a topic:", news_kb())
        elif arg == "daily":
            show(chat_id, mid, "☀️ <b>Daily</b>\n\nYour daily reads:", DAILY_KB)
        elif arg == "games":
            show(chat_id, mid, "🎮 <b>Games</b>\n\nPick a game:", GAMES_KB)
        elif arg in ("weather", "tz"):
            start_mode(chat_id, uid, mid, arg)
        elif arg == "help":
            show(chat_id, mid, HELP_TEXT, MAIN_KB)
    elif kind == "sp":
        if arg in ("live", "today"):
            do_sports(chat_id, uid, arg)
        elif arg in ("fixtures", "results", "table"):
            show(chat_id, mid, "%s - choose a league:" % {"fixtures": "📅 Fixtures", "results": "✅ Results",
                                                          "table": "📊 Tables"}[arg], league_kb(arg))
        elif arg == "news":
            show(chat_id, mid, "📰 <b>Sports news</b>\n\nChoose a topic:", sport_news_kb())
    elif kind == "lg":
        action, _, key = arg.partition(":")
        if action in ("fixtures", "results", "table") and key in sports.LEAGUES:
            do_sports(chat_id, uid, action, key)
    elif kind == "nw" and arg in info.ALL_TOPICS:
        do_news(chat_id, arg)
    elif kind == "dl" and arg in ("digest", "history", "featured", "quote"):
        do_daily(chat_id, uid, arg)
    elif kind == "g":
        start_game(chat_id, mid, uid, arg)
    elif kind == "tv" and (arg in games.TRIVIA or arg == "mixed"):
        st["trivia"] = games.new_trivia(arg)
        trivia_view(chat_id, mid, uid)
    elif kind == "ta" and arg.isdigit():
        trivia_answer(chat_id, mid, uid, int(arg))
    elif data == "tn":
        trivia_next(chat_id, mid, uid)
    elif data == "gv":
        give_up(chat_id, mid, uid)
    elif kind == "rp":
        rps_move(chat_id, mid, uid, arg)
    elif kind == "dc" and arg in DICE:
        api("sendDice", chat_id=chat_id, emoji=DICE[arg], reply_markup=dice_kb())
    elif kind == "hm" and len(arg) == 1 and arg.isalpha() and st.get("hang"):
        h = st["hang"]
        if games.hangman_status(h) == "playing":
            games.hangman_guess(h, arg.lower())
            hang_view(chat_id, mid, uid)
    elif kind == "tt" and arg.isdigit():
        ttt_move(chat_id, mid, uid, int(arg))


def on_message(msg):
    if "from" not in msg or msg["from"].get("is_bot"):
        return
    chat = msg["chat"]
    chat_id = chat["id"]
    uid = msg["from"]["id"]
    private = chat.get("type") == "private"
    text = (msg.get("text") or "").strip()
    if text.startswith("/"):
        parts = text.split(None, 1)
        cmd = parts[0][1:].split("@")[0].lower()
        on_command(chat_id, uid, cmd, parts[1].strip() if len(parts) > 1 else "")
        return
    if not private:
        return  # in groups only commands are handled
    if not text:
        send(chat_id, "I work with text messages. 👇 Pick a section:", MAIN_KB)
        return
    mode = user_state(uid).get("mode")
    if mode == "guess":
        guess_input(chat_id, uid, text)
    elif mode == "weather":
        do_weather(chat_id, text)
    elif mode == "tz":
        try:
            USER_TZ[uid] = parse_tz(text)
            tz, label = USER_TZ[uid]
            user_state(uid)["mode"] = None
            send(chat_id, "✅ Time zone set to <b>%s</b>. It's %s there now." % (
                esc(label), datetime.now(UTC).astimezone(tz).strftime("%H:%M")), markup([HOME]))
        except ToolError as e:
            send(chat_id, "⚠️ %s" % esc(e), markup([HOME]))
    else:
        send(chat_id, "👇 Pick a section:", MAIN_KB)


USER_LOCKS = defaultdict(threading.Lock)


def handle_update(update):
    try:
        if "message" in update:
            uid = update["message"].get("from", {}).get("id", 0)
            with USER_LOCKS[uid]:
                on_message(update["message"])
        elif "callback_query" in update:
            uid = update["callback_query"]["from"]["id"]
            with USER_LOCKS[uid]:
                on_callback(update["callback_query"])
    except Exception:
        logging.exception("Error while handling update")


DESCRIPTION = ("🌟 Your daily hub on Telegram: sports scores, fixtures and tables, news headlines, daily reads, "
               "weather forecasts and fun games like trivia, hangman and tic-tac-toe.\n\n"
               "Free, no sign-up, nothing saved. Tap Start!")
SHORT_DESCRIPTION = "Sports scores, news, daily reads, weather & games in one free bot. No sign-up."
COMMANDS = [
    ("menu", "Open the main menu"), ("scores", "Today's matches and live scores"), ("live", "Matches in play now"),
    ("fixtures", "Upcoming matches"), ("results", "Latest results"), ("table", "League tables"),
    ("news", "News headlines"), ("daily", "Your daily digest"), ("history", "On this day in history"),
    ("quote", "Quote of the day"), ("weather", "Weather forecast for a city"), ("trivia", "Play a trivia round"),
    ("guess", "Guess the number"), ("hangman", "Play hangman"), ("ttt", "Play tic-tac-toe"),
    ("games", "All games"), ("tz", "Set your time zone"), ("help", "What I can do"), ("privacy", "How your data is handled"),
]


def main():
    logging.info("%s starting (standard library only, no pip needed)", BOT_NAME)
    if not TOKEN:
        sys.exit("Set the BOT_TOKEN environment variable first.")
    api("deleteWebhook")
    me = api("getMe")
    if me:
        logging.info("Logged in as @%s", me.get("username"))
    else:
        logging.error("Could not log in. Check that BOT_TOKEN is correct.")
    api("setMyCommands", commands=[{"command": c, "description": d} for c, d in COMMANDS])
    api("setMyDescription", description=DESCRIPTION)
    api("setMyShortDescription", short_description=SHORT_DESCRIPTION)
    logging.info("%s is running...", BOT_NAME)

    pool = ThreadPoolExecutor(max_workers=8)
    offset = None
    while True:
        params = {"timeout": 30, "allowed_updates": ["message", "callback_query"]}
        if offset is not None:
            params["offset"] = offset
        try:
            updates = api("getUpdates", **params)
        except Exception as e:
            logging.error("Network error: %s", e)
            time.sleep(5)
            continue
        if updates is None:
            time.sleep(5)
            continue
        for update in updates:
            offset = update["update_id"] + 1
            pool.submit(handle_update, update)


if __name__ == "__main__":
    main()
