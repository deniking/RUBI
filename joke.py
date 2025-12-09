# joke.py
import json
import random
import os
from aiogram import types

DATA_DIR = "data"
FACTS_FILE = os.path.join(DATA_DIR, "facts.json")

def load_facts() -> list:
    if os.path.exists(FACTS_FILE):
        with open(FACTS_FILE, encoding="utf-8") as f:
            return json.load(f)
    return ["🤷‍♂️ Факты пока не загружены."]

async def fetch_fact():
    facts = load_facts()
    return random.choice(facts)

async def handle_joke(bot, message: types.Message):
    chat_id = message.chat.id
    user_name = message.from_user.first_name or "друг"

    await bot.send_message(chat_id, f"📋 Держи факт, {user_name}!", reply_to_message_id=message.message_id)
    fact = await fetch_fact()
    await bot.send_message(chat_id, f"✨ <b>{fact}</b>", parse_mode="HTML")