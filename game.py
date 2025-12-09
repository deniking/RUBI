import random
import json
import os
from datetime import datetime, timedelta
from aiogram import types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from stats import get_tenor_gif

DATA_DIR = "data"
GAME_STATE_FILE = os.path.join(DATA_DIR, "game_state.json")
LEADERBOARD_FILE = os.path.join(DATA_DIR, "game_leaderboard.json")
os.makedirs(DATA_DIR, exist_ok=True)


def save_json(file_path, data):
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_json(file_path, default=None):
    import os
    return json.load(open(file_path, encoding="utf-8")) if os.path.exists(file_path) else (default or {})


def load_game_state() -> dict:
    if os.path.exists(GAME_STATE_FILE):
        with open(GAME_STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_game_state(state: dict):
    with open(GAME_STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


# Загружаем состояние при старте
game_state = load_game_state()


def build_game_keyboard(chat_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardMarkup(row_width=2)
    kb.add(
        InlineKeyboardButton("🆕 Новая игра", callback_data=f"game_new_{chat_id}"),
        InlineKeyboardButton("🏳️ Сдаться", callback_data=f"game_giveup_{chat_id}")
    )
    return kb


async def start_game(bot, message: types.Message):
    chat_id = message.chat.id
    if str(chat_id) in game_state:
        await bot.send_message(
            chat_id,
            "🤖 Игра уже идёт! Угадывайте число от 0 до 100.",
            reply_markup=build_game_keyboard(chat_id)
        )
        return

    number = random.randint(0, 100)
    print(f"🎲 Загаданное число: {number}")  # показываем в консоли
    game_state[str(chat_id)] = {
        "number": number,
        "players": {},
        "start_time": datetime.utcnow().isoformat()
    }
    save_game_state(game_state)

    text = (
        "🎲 Я загадал число от <b>0 до 100</b>!\n"
        "🤔 Пишите свои варианты <b>числом</b>, я подскажу «горячо/холодно».\n"
        "🏆 Кто угадает <b>первым</b> — получит приз-гифку!\n"
        "👇 Можно сдаться или начать заново."
    )
    await bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=build_game_keyboard(chat_id))


async def process_guess(bot, message: types.Message):
    chat_id = str(message.chat.id)
    if chat_id not in game_state:
        return  # игры нет

    text = message.text.strip()
    if not text.isdigit():
        return

    guess = int(text)
    if not (0 <= guess <= 100):
        await bot.send_message(message.chat.id, "😅 Число должно быть от 0 до 100!")
        return

    user_id = str(message.from_user.id)
    username = message.from_user.username or message.from_user.first_name
    state = game_state[chat_id]

    if user_id not in state["players"]:
        state["players"][user_id] = {"name": username, "moves": 0, "personal": 0}
    state["players"][user_id]["moves"] += 1
    state["players"][user_id]["personal"] = guess
    save_game_state(game_state)

    number = state["number"]
    moves = state["players"][user_id]["moves"]

    if guess == number:
        delta = datetime.utcnow() - datetime.fromisoformat(state["start_time"])
        time_str = f"{int(delta.total_seconds())} сек"
        congrats = (
            f"🎉 @{username} угадал(а) число <b>{number}</b> за {moves} ход(ов)!\n"
            f"⏱️ Время игры: {time_str}"
        )
        await bot.send_message(message.chat.id, congrats, parse_mode="HTML")

        gif_url = await get_tenor_gif("winner")
        if gif_url:
            await bot.send_animation(message.chat.id, gif_url, caption=f"@{username}, вот твой приз! 🎊")

        # Лидер-таблица
        add_leaderboard_entry(username, moves, delta.total_seconds())

        del game_state[chat_id]
        save_game_state(game_state)
    else:
        diff = abs(guess - number)
        if diff <= 5:
            hint = "🔥 Очень горячо!"
        elif diff <= 15:
            hint = "🥵 Горячо!"
        elif diff <= 30:
            hint = "🌡️ Тепло"
        elif diff <= 50:
            hint = "❄️ Холодно"
        else:
            hint = "🧊 Очень холодно!"

        await bot.send_message(
            message.chat.id,
            f"@{username}, {hint} ({moves} ход)",
            reply_markup=build_game_keyboard(message.chat.id)
        )


# --- Лидер-таблица ---
def get_week_range(now: datetime):
    # Находим начало недели (понедельник)
    start_of_week = now - timedelta(days=now.weekday())
    start_of_week = start_of_week.replace(hour=0, minute=0, second=0, microsecond=0)
    # Конец недели (воскресенье)
    end_of_week = start_of_week + timedelta(days=6, hours=23, minutes=59, seconds=59)
    return start_of_week, end_of_week


def add_leaderboard_entry(name: str, moves: int, seconds: float):
    board = load_leaderboard()

    # Ищем игрока по имени
    for entry in board:
        if entry["name"] == name:
            # Если новый результат лучше (меньше ходов или равное количество ходов, но быстрее)
            if moves < entry["moves"] or (moves == entry["moves"] and seconds < entry["seconds"]):
                entry["moves"] = moves
                entry["seconds"] = round(seconds, 1)
                entry["date"] = datetime.utcnow().isoformat()
            break
    else:
        # Игрока ещё нет — добавляем
        board.append(
            {"name": name, "moves": moves, "seconds": round(seconds, 1), "date": datetime.utcnow().isoformat()})

    # Сортируем и оставляем топ-5
    board.sort(key=lambda x: (x["moves"], x["seconds"]))
    board = board[:5]
    save_json(LEADERBOARD_FILE, board)


def load_leaderboard():
    if os.path.exists(LEADERBOARD_FILE):
        with open(LEADERBOARD_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def reset_leaderboard():
    save_json(LEADERBOARD_FILE, [])
    print("Лидер-таблица игры сброшена")


async def show_leaderboard(bot, message: types.Message):
    board = load_leaderboard()
    now = datetime.utcnow()
    start_of_week, end_of_week = get_week_range(now)
    week_str = f"{start_of_week.strftime('%d.%m')} по {end_of_week.strftime('%d.%m')}"

    if not board:
        text = f"📋 Пока нет рекордов за {week_str}. Будь первым!"
    else:
        text = f"🏆 ТОП-5 самых быстрых победителей за {week_str}:\n"
        for i, r in enumerate(board, 1):
            text += f"{i}. <b>{r['name']}</b> — {r['moves']} ход(ов) за {r['seconds']} сек\n"
    await bot.send_message(message.chat.id, text, parse_mode="HTML")


# --- Обработчик callback-ов ---
async def process_game_callback(bot, callback_query: types.CallbackQuery):
    data_parts = callback_query.data.split("_")
    action, chat_id = data_parts[1], int(data_parts[2])

    if action == "new":
        await start_game(bot, types.Message(chat=types.Chat(id=chat_id),
                                            from_user=callback_query.from_user,
                                            message_id=callback_query.message.message_id))
    elif action == "giveup":
        chat_id_str = str(chat_id)
        if chat_id_str in game_state:
            number = game_state[chat_id_str]["number"]
            await bot.send_message(chat_id, f"😔 Загаданное число было: <b>{number}</b>", parse_mode="HTML")
            del game_state[chat_id_str]
            save_game_state(game_state)
    await bot.answer_callback_query(callback_query.id)