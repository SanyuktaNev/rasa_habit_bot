import json
import os
from datetime import date, timedelta
from typing import Any, Text, Dict, List

from rasa_sdk import Action, Tracker
from rasa_sdk.executor import CollectingDispatcher
from rasa_sdk.events import SlotSet

DB_PATH = os.path.join(os.path.dirname(__file__), "../db/users.json")

HABIT_XP = {
    "workout": 50, "exercise": 50, "exercised": 50,
    "run": 50, "ran": 50, "yoga": 40,
    "pushups": 30, "stretched": 20, "stretch": 20,
    "read": 30, "reading": 30,
    "meditation": 35, "meditated": 35,
    "water": 20, "sleep": 25, "slept": 25,
    "journaling": 30, "journaled": 30,
}

BADGES = [
    {"id": "first_step",   "name": "🥇 First Step",    "desc": "Log your first habit",       "condition": lambda u: u["total_logs"] >= 1},
    {"id": "on_a_roll",    "name": "🔥 On a Roll",      "desc": "3-day streak",               "condition": lambda u: u["streak"] >= 3},
    {"id": "week_warrior", "name": "⚔️ Week Warrior",   "desc": "7-day streak",               "condition": lambda u: u["streak"] >= 7},
    {"id": "centurion",    "name": "💯 Centurion",      "desc": "Reach 100 XP",               "condition": lambda u: u["xp"] >= 100},
    {"id": "legend",       "name": "🏆 Legend",         "desc": "Reach 500 XP",               "condition": lambda u: u["xp"] >= 500},
    {"id": "habit_master", "name": "🎯 Habit Master",   "desc": "Log 20 habits total",        "condition": lambda u: u["total_logs"] >= 20},
]

LEVELS = [
    (0,    "🌱 Seedling"),
    (100,  "🌿 Sprout"),
    (250,  "🌳 Grower"),
    (500,  "⚡ Achiever"),
    (1000, "🔥 Champion"),
    (2000, "🏆 Legend"),
]

def get_level(xp):
    level_name = LEVELS[0][1]
    for threshold, name in LEVELS:
        if xp >= threshold:
            level_name = name
    return level_name

def load_db():
    if not os.path.exists(DB_PATH):
        return {}
    with open(DB_PATH, "r") as f:
        return json.load(f)

def save_db(data):
    with open(DB_PATH, "w") as f:
        json.dump(data, f, indent=2)

def get_or_create_user(db, username):
    if username not in db:
        db[username] = {
            "xp": 0,
            "streak": 0,
            "total_logs": 0,
            "last_log_date": None,
            "badges": [],
            "habit_counts": {}
        }
    return db[username]

def update_streak(user):
    today = str(date.today())
    yesterday = str(date.today() - timedelta(days=1))
    last = user.get("last_log_date")
    if last == today:
        pass
    elif last == yesterday:
        user["streak"] += 1
    else:
        user["streak"] = 1
    user["last_log_date"] = today

def check_and_award_badges(user):
    new_badges = []
    for badge in BADGES:
        if badge["id"] not in user["badges"] and badge["condition"](user):
            user["badges"].append(badge["id"])
            new_badges.append(badge["name"])
    return new_badges

def get_username(tracker):
    username = tracker.get_slot("username")
    if not username:
        username = tracker.sender_id
    return username


class ActionGreetUser(Action):
    def name(self): return "action_greet_user"

    def run(self, dispatcher, tracker, domain):
        username = get_username(tracker)
        db = load_db()
        user = get_or_create_user(db, username)
        save_db(db)
        level = get_level(user["xp"])
        dispatcher.utter_message(
            text=f"Hey {username}! 👋 You're a {level} with {user['xp']} XP.\n"
                 f"Log a habit like 'I did my workout' or say 'show my score'!"
        )
        return [SlotSet("username", username)]


class ActionLogHabit(Action):
    def name(self): return "action_log_habit"

    def run(self, dispatcher, tracker, domain):
        username = get_username(tracker)
        habit = tracker.get_slot("habit")

        if not habit:
            dispatcher.utter_message(text="I couldn't detect which habit you did! Try 'I did my workout'.")
            return []

        habit_lower = habit.lower()
        xp_earned = HABIT_XP.get(habit_lower, 25)

        db = load_db()
        user = get_or_create_user(db, username)
        user["xp"] += xp_earned
        user["total_logs"] += 1
        user["habit_counts"][habit_lower] = user["habit_counts"].get(habit_lower, 0) + 1
        update_streak(user)
        new_badges = check_and_award_badges(user)
        level = get_level(user["xp"])
        save_db(db)

        msg = (f"✅ Logged {habit}! +{xp_earned} XP\n"
               f"📊 Total XP: {user['xp']} | Level: {level} | 🔥 Streak: {user['streak']} days")
        if new_badges:
            msg += f"\n🎉 New badge(s) unlocked: {', '.join(new_badges)}!"

        dispatcher.utter_message(text=msg)
        return []


class ActionCheckScore(Action):
    def name(self): return "action_check_score"

    def run(self, dispatcher, tracker, domain):
        username = get_username(tracker)
        db = load_db()
        user = get_or_create_user(db, username)
        level = get_level(user["xp"])

        next_level_xp = None
        for threshold, name in LEVELS:
            if user["xp"] < threshold:
                next_level_xp = threshold
                break

        msg = (f"📊 {username}'s Stats\n"
               f"⭐ XP: {user['xp']}\n"
               f"🏅 Level: {level}\n"
               f"🔥 Streak: {user['streak']} days\n"
               f"📝 Total habits logged: {user['total_logs']}\n")
        if next_level_xp:
            msg += f"⏫ Next level in: {next_level_xp - user['xp']} XP"

        dispatcher.utter_message(text=msg)
        return []


class ActionCheckLeaderboard(Action):
    def name(self): return "action_check_leaderboard"

    def run(self, dispatcher, tracker, domain):
        db = load_db()
        if not db:
            dispatcher.utter_message(text="No one's on the leaderboard yet! Log a habit to be first 🏆")
            return []

        sorted_users = sorted(db.items(), key=lambda x: x[1]["xp"], reverse=True)
        medals = ["🥇", "🥈", "🥉"]
        msg = "🏆 Leaderboard\n"
        for i, (name, data) in enumerate(sorted_users[:10]):
            medal = medals[i] if i < 3 else f"{i+1}."
            level = get_level(data["xp"])
            msg += f"{medal} {name} — {data['xp']} XP ({level})\n"

        dispatcher.utter_message(text=msg)
        return []


class ActionCheckBadges(Action):
    def name(self): return "action_check_badges"

    def run(self, dispatcher, tracker, domain):
        username = get_username(tracker)
        db = load_db()
        user = get_or_create_user(db, username)

        earned = [b for b in BADGES if b["id"] in user["badges"]]
        locked  = [b for b in BADGES if b["id"] not in user["badges"]]

        msg = f"🎖️ {username}'s Badges\n\n"
        if earned:
            msg += "Earned:\n"
            for b in earned:
                msg += f"  {b['name']} — {b['desc']}\n"
        else:
            msg += "No badges yet! Start logging habits.\n"
        if locked:
            msg += "\n🔒 Locked:\n"
            for b in locked:
                msg += f"  ❓ {b['desc']}\n"

        dispatcher.utter_message(text=msg)
        return []
