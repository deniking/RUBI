import json
import os
import random
import asyncio
from datetime import datetime, timedelta
from aiogram import Bot, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from stats import get_tenor_gif, load_stats, save_stats

DATA_DIR = "data"
CHATCOIN_FILE = os.path.join(DATA_DIR, "chatcoin.json")
RANKS_FILE = os.path.join(DATA_DIR, "ranks.json")
DAILY_LIMIT = 5  # Максимум RubiCoin в день на пользователя


def load_ranks():
    if os.path.exists(RANKS_FILE):
        with open(RANKS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "Новичок": {"cost": 10, "emoji": "🌱"},
        "Стажер": {"cost": 20, "emoji": "📝"},
        "Ученик": {"cost": 30, "emoji": "📚"},
        "Подмастерье": {"cost": 40, "emoji": "🔧"}
    }


def load_chatcoin():
    if os.path.exists(CHATCOIN_FILE):
        with open(CHATCOIN_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_chatcoin(chatcoin):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(CHATCOIN_FILE, "w", encoding="utf-8") as f:
        json.dump(chatcoin, f, ensure_ascii=False, indent=4)


async def update_chatcoin(chat_id, user_id, username, telegram_username, amount):
    chatcoin = load_chatcoin()
    chat_id = str(chat_id)
    user_id = str(user_id)

    if chat_id not in chatcoin:
        chatcoin[chat_id] = {}
    if user_id not in chatcoin[chat_id]:
        chatcoin[chat_id][user_id] = {
            "username": username or f"ID{user_id}",
            "telegram_username": telegram_username or "none",
            "balance": 0.0,
            "daily_earned": 0.0,
            "last_reset": datetime.utcnow().date().isoformat(),
            "rank": None
        }

    # Проверяем сброс дневного лимита
    last_reset = datetime.fromisoformat(chatcoin[chat_id][user_id]["last_reset"]).date()
    today = datetime.utcnow().date()
    if last_reset != today:
        chatcoin[chat_id][user_id]["daily_earned"] = 0.0
        chatcoin[chat_id][user_id]["last_reset"] = today.isoformat()

    # Проверяем лимит
    if amount > 0 and chatcoin[chat_id][user_id]["daily_earned"] >= DAILY_LIMIT:
        return False, None

    # Обновляем баланс и дневной заработок с округлением до 2 знаков
    chatcoin[chat_id][user_id]["balance"] = round(chatcoin[chat_id][user_id]["balance"] + amount, 2)
    if amount > 0:
        chatcoin[chat_id][user_id]["daily_earned"] = round(chatcoin[chat_id][user_id]["daily_earned"] + amount, 2)
    save_chatcoin(chatcoin)
    return True, chatcoin[chat_id][user_id]


async def start_mining(bot: Bot, chat_id: int):
    gif_url = await get_tenor_gif("money")
    if not gif_url:
        gif_url = "https://media.tenor.com/default.gif"  # Резервная гифка
    caption = "💰 Нажми кнопку, чтобы получить 0.1 RubiCoin! 🤑"
    keyboard = InlineKeyboardMarkup()
    keyboard.add(InlineKeyboardButton("Получить RubiCoin", callback_data=f"mine_{chat_id}"))

    message = await bot.send_animation(chat_id, gif_url, caption=caption, reply_markup=keyboard)

    chatcoin = load_chatcoin()
    chat_id_str = str(chat_id)
    if chat_id_str not in chatcoin:
        chatcoin[chat_id_str] = {}
    chatcoin[chat_id_str]["mining_message"] = {
        "message_id": message.message_id,
        "likers": [],
        "created_at": datetime.utcnow().isoformat()
    }
    save_chatcoin(chatcoin)

    # Удаляем гифку через случайный интервал (30–120 секунд)
    delete_after = random.randint(30, 120)
    print(f"Гифка в чате {chat_id} будет удалена через {delete_after} секунд")
    await asyncio.sleep(delete_after)
    await process_mining_end(bot, chat_id)


async def process_mining_end(bot: Bot, chat_id: int):
    chat_id_str = str(chat_id)
    chatcoin = load_chatcoin()
    if chat_id_str not in chatcoin or "mining_message" not in chatcoin[chat_id_str]:
        return

    mining_data = chatcoin[chat_id_str]["mining_message"]

    try:
        await bot.delete_message(chat_id, mining_data["message_id"])
    except Exception as e:
        print(f"Ошибка удаления сообщения в чате {chat_id}: {e}")

    del chatcoin[chat_id_str]["mining_message"]
    save_chatcoin(chatcoin)


async def handle_rubicoin(bot: Bot, message: types.Message):
    # Обработчик команды /rubicoin для вывода баланса пользователя
    chat_id = message.chat.id
    user_id = str(message.from_user.id)
    chatcoin = load_chatcoin()
    chat_id_str = str(chat_id)

    user_data = chatcoin.get(chat_id_str, {}).get(user_id, {})
    balance = user_data.get("balance", 0)
    rank = user_data.get("rank")
    ranks = load_ranks()
    rank_display = f" {ranks[rank]['emoji']} {rank}" if rank and rank in ranks else ""

    await bot.send_message(
        chat_id,
        f"💰 @{message.from_user.username or message.from_user.first_name}{rank_display} — {balance} RubiCoin",
        parse_mode="HTML"
    )


async def handle_send(bot: Bot, message: types.Message):
    args = message.text.split()
    if len(args) != 3 or not args[1].startswith("@"):
        print(f"Ошибка в формате команды /send от {message.from_user.id}: {message.text}")
        await bot.send_message(message.chat.id, "Используй: /send @username amount")
        return

    target_username = args[1][1:]
    try:
        amount = float(args[2])
        if amount <= 0:
            raise ValueError
    except ValueError:
        print(f"Ошибка в сумме команды /send от {message.from_user.id}: {args[2]} не является числом больше 0")
        await bot.send_message(message.chat.id, "Сумма должна быть числом больше 0!")
        return

    chat_id = str(message.chat.id)
    sender_id = str(message.from_user.id)
    chatcoin = load_chatcoin()

    target_user_id = None
    for uid, data in chatcoin.get(chat_id, {}).items():
        if data.get("telegram_username") == target_username:
            target_user_id = uid
            break

    if not target_user_id:
        print(f"Пользователь @{target_username} не найден в чате {chat_id} для команды /send от {sender_id}")
        await bot.send_message(message.chat.id, f"Пользователь @{target_username} не найден!")
        return

    sender_balance = chatcoin.get(chat_id, {}).get(sender_id, {}).get("balance", 0)
    if sender_balance < amount:
        print(f"Недостаточно RubiCoin у {sender_id} для перевода {amount} пользователю @{target_username}")
        await bot.send_message(message.chat.id, "Недостаточно RubiCoin!")
        return

    await update_chatcoin(chat_id, sender_id, message.from_user.first_name, message.from_user.username, -amount)
    await update_chatcoin(chat_id, target_user_id, "", target_username, amount)
    print(
        f"Перевод успешен: {amount} RubiCoin от @{message.from_user.username or message.from_user.first_name} (ID {sender_id}) пользователю @{target_username} (ID {target_user_id})")
    await bot.send_message(
        message.chat.id,
        f"💸 @{message.from_user.username or message.from_user.first_name} перевел(а) {amount} RubiCoin пользователю @{target_username}!",
        parse_mode="HTML"
    )