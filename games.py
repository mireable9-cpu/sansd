"""Game logic for DailyHub. Pure Python, no Telegram code, no network."""
import random
from collections import OrderedDict

# ---------------------------------------------------------------- trivia
# category -> (label, [(question, [options], index of correct option)])
TRIVIA = OrderedDict([
    ("general", ("🌟 General knowledge", [
        ("How many continents are there?", ["5", "6", "7", "8"], 2),
        ("Who painted the Mona Lisa?", ["Michelangelo", "Leonardo da Vinci", "Raphael", "Van Gogh"], 1),
        ("Which language has the most native speakers?", ["English", "Spanish", "Mandarin Chinese", "Hindi"], 2),
        ("How many days are there in a leap year?", ["365", "364", "366", "367"], 2),
        ("What is the smallest prime number?", ["0", "1", "2", "3"], 2),
        ("What is the currency of Japan?", ["Yuan", "Won", "Yen", "Ringgit"], 2),
        ("What is the largest mammal in the world?", ["African elephant", "Blue whale", "Giraffe", "Great white shark"], 1),
        ("Who wrote Romeo and Juliet?", ["Charles Dickens", "Jane Austen", "William Shakespeare", "Mark Twain"], 2),
    ])),
    ("geography", ("🌍 Geography", [
        ("What is the capital of Australia?", ["Sydney", "Melbourne", "Canberra", "Perth"], 2),
        ("Which is the longest river in Africa?", ["Congo", "Niger", "Nile", "Zambezi"], 2),
        ("Which is the largest country in the world by area?", ["Canada", "China", "United States", "Russia"], 3),
        ("Mount Everest sits on the border of Nepal and which country?", ["India", "China", "Bhutan", "Pakistan"], 1),
        ("Which is the largest ocean?", ["Atlantic", "Indian", "Arctic", "Pacific"], 3),
        ("What is the capital of Canada?", ["Toronto", "Ottawa", "Vancouver", "Montreal"], 1),
        ("Which is the largest hot desert in the world?", ["Gobi", "Kalahari", "Sahara", "Arabian"], 2),
        ("In which country is the city of Lagos?", ["Ghana", "Kenya", "Nigeria", "Senegal"], 2),
    ])),
    ("science", ("🔬 Science", [
        ("What is the chemical symbol for gold?", ["Ag", "Au", "Gd", "Go"], 1),
        ("Which planet is known as the Red Planet?", ["Venus", "Mars", "Jupiter", "Mercury"], 1),
        ("What is the hardest natural substance?", ["Gold", "Iron", "Diamond", "Quartz"], 2),
        ("Which gas makes up most of Earth's atmosphere?", ["Oxygen", "Carbon dioxide", "Nitrogen", "Hydrogen"], 2),
        ("How many bones are in the adult human body?", ["186", "206", "226", "256"], 1),
        ("Which part of the cell is called its powerhouse?", ["Nucleus", "Ribosome", "Mitochondria", "Membrane"], 2),
        ("Roughly how fast does light travel?", ["300 km/s", "3,000 km/s", "300,000 km/s", "3,000,000 km/s"], 2),
        ("Which planet is closest to the Sun?", ["Venus", "Earth", "Mercury", "Mars"], 2),
    ])),
    ("sports", ("🏆 Sports", [
        ("How many players per team are on the court in basketball?", ["4", "5", "6", "7"], 1),
        ("Which country won the 2022 FIFA World Cup?", ["France", "Brazil", "Argentina", "Croatia"], 2),
        ("Which sport uses a shuttlecock?", ["Tennis", "Squash", "Badminton", "Golf"], 2),
        ("In which sport would you perform a slam dunk?", ["Volleyball", "Basketball", "Handball", "Netball"], 1),
        ("Where were the first modern Olympic Games held in 1896?", ["Paris", "London", "Athens", "Rome"], 2),
        ("How long is a marathon?", ["26.2 miles (42.195 km)", "20 miles", "30 km", "50 km"], 0),
        ("Which country has won the most men's football World Cups?", ["Germany", "Italy", "Argentina", "Brazil"], 3),
        ("How many holes are played in a standard round of golf?", ["9", "12", "18", "24"], 2),
    ])),
])
TRIVIA_ROUNDS = 5


def new_trivia(category):
    """Pick 5 questions (mixed = from every category) and shuffle each question's options."""
    if category == "mixed":
        pool = [q for _, qs in TRIVIA.values() for q in qs]
        label = "🎲 Mixed"
    else:
        label, pool = TRIVIA[category]
    picked = random.sample(pool, min(TRIVIA_ROUNDS, len(pool)))
    questions = []
    for text, options, correct in picked:
        order = list(range(len(options)))
        random.shuffle(order)
        questions.append({"q": text, "opts": [options[i] for i in order], "answer": order.index(correct)})
    return {"label": label, "qs": questions, "i": 0, "score": 0, "answered": False}


def trivia_verdict(score, total):
    if score == total:
        return "🏆 Perfect score!"
    if score >= total - 1:
        return "🔥 Excellent!"
    if score >= total // 2 + 1:
        return "👏 Nice work!"
    return "💪 Keep practising - try again!"


# ---------------------------------------------------------------- hangman
HANG_WORDS = OrderedDict([
    ("animals", ["elephant", "giraffe", "penguin", "dolphin", "kangaroo", "crocodile", "butterfly", "squirrel",
                 "hedgehog", "flamingo", "cheetah", "octopus"]),
    ("countries", ["nigeria", "brazil", "germany", "australia", "argentina", "portugal", "thailand", "morocco",
                   "canada", "japan", "kenya", "egypt"]),
    ("food", ["pizza", "spaghetti", "pancake", "avocado", "sandwich", "chocolate", "pineapple", "broccoli",
              "dumpling", "noodles", "burrito", "cinnamon"]),
    ("sports", ["football", "basketball", "tennis", "swimming", "cricket", "volleyball", "marathon", "badminton",
                "rugby", "gymnastics", "athletics", "baseball"]),
])
MAX_WRONG = 6
HANG_ART = [
    "  +---+\n  |   |\n      |\n      |\n      |\n      |\n=========",
    "  +---+\n  |   |\n  O   |\n      |\n      |\n      |\n=========",
    "  +---+\n  |   |\n  O   |\n  |   |\n      |\n      |\n=========",
    "  +---+\n  |   |\n  O   |\n /|   |\n      |\n      |\n=========",
    "  +---+\n  |   |\n  O   |\n /|\\  |\n      |\n      |\n=========",
    "  +---+\n  |   |\n  O   |\n /|\\  |\n /    |\n      |\n=========",
    "  +---+\n  |   |\n  O   |\n /|\\  |\n / \\  |\n      |\n=========",
]


def new_hangman():
    cat = random.choice(list(HANG_WORDS))
    return {"word": random.choice(HANG_WORDS[cat]), "cat": cat, "guessed": set(), "wrong": 0}


def hangman_guess(game, letter):
    """Apply a letter. Returns 'hit', 'miss' or 'repeat'."""
    if letter in game["guessed"]:
        return "repeat"
    game["guessed"].add(letter)
    if letter in game["word"]:
        return "hit"
    game["wrong"] += 1
    return "miss"


def hangman_masked(game, reveal=False):
    return " ".join(c.upper() if (reveal or c in game["guessed"]) else "_" for c in game["word"])


def hangman_status(game):
    if all(c in game["guessed"] for c in game["word"]):
        return "won"
    return "lost" if game["wrong"] >= MAX_WRONG else "playing"


# ---------------------------------------------------------------- tic-tac-toe
LINES = [(0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6)]


def ttt_winner(board):
    for a, b, c in LINES:
        if board[a] and board[a] == board[b] == board[c]:
            return board[a]
    return None


def ttt_full(board):
    return all(board)


def _find_win(board, mark):
    for a, b, c in LINES:
        cells = [board[a], board[b], board[c]]
        if cells.count(mark) == 2 and cells.count("") == 1:
            return (a, b, c)[cells.index("")]
    return None


def ttt_bot_move(board, mistake_rate=0.2):
    """Bot plays O. Wins, blocks, then centre/corners/edges. Occasionally plays randomly so it can be beaten."""
    free = [i for i, v in enumerate(board) if not v]
    if not free:
        return None
    if random.random() < mistake_rate:
        return random.choice(free)
    for mark in ("O", "X"):
        m = _find_win(board, mark)
        if m is not None:
            return m
    if 4 in free:
        return 4
    corners = [i for i in (0, 2, 6, 8) if i in free]
    if corners:
        return random.choice(corners)
    return random.choice(free)


# ---------------------------------------------------------------- rock paper scissors
RPS = OrderedDict([("r", "✊ Rock"), ("p", "✋ Paper"), ("s", "✌️ Scissors")])
_BEATS = {"r": "s", "p": "r", "s": "p"}


def rps_play(you):
    bot = random.choice(list(RPS))
    if you == bot:
        return bot, "tie"
    return bot, ("win" if _BEATS[you] == bot else "lose")
