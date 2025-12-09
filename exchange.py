import json
import asyncio
import random
import uuid
from datetime import datetime
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
import logging

MARKET_FILE = "market.json"
CHATCOIN_FILE = "chatcoin.json"
BANK_FILE = "bank.json"

NEWS_POSITIVE = "market_news/news_positive.json"
NEWS_NEUTRAL = "market_news/news_neutral.json"
NEWS_NEGATIVE = "market_news/news_negative.json"

logger = logging.getLogger(__name__)

market_data = {}
positive_news = []
neutral_news = []
negative_news = []

KEYBOARD_LIFETIME = 60


# -----------------------------
# ФАЙЛЫ
# -----------------------------
def load_market():
    global market_data
    try:
        with open(MARKET_FILE, "r", encoding="utf-8") as f:
            market_data = json.load(f)
    except Exception as e:
        logger.error(f"Ошибка загрузки market.json: {e}")
        market_data = {
            "current_price": 1.0,
            "history": [1.0] * 6,
            "last_update": datetime.utcnow().isoformat(),
            "last_event": "Биржа Империона запущена.",
        }
        save_market()
        return

    if "current_price" not in market_data:
        market_data["current_price"] = 1.0
    if "history" not in market_data or not isinstance(market_data["history"], list):
        market_data["history"] = [market_data["current_price"]] * 6
    if len(market_data["history"]) < 6:
        while len(market_data["history"]) < 6:
            market_data["history"].insert(0, market_data["current_price"])
    if "last_event" not in market_data:
        market_data["last_event"] = "Биржа Империона запущена."
    if "last_update" not in market_data:
        market_data["last_update"] = datetime.utcnow().isoformat()

    save_market()


def save_market():
    with open(MARKET_FILE, "w", encoding="utf-8") as f:
        json.dump(market_data, f, indent=2, ensure_ascii=False)


def load_chatcoin():
    try:
        with open(CHATCOIN_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_chatcoin(data):
    with open(CHATCOIN_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def load_bank():
    try:
        with open(BANK_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_bank(data):
    with open(BANK_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


# -----------------------------
# НОВОСТИ
# -----------------------------
def _safe_load_news_file(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
    except Exception as e:
        logger.error(f"Ошибка загрузки новостей {path}: {e}")
    return []


def load_news():
    global positive_news, neutral_news, negative_news
    positive_news = _safe_load_news_file(NEWS_POSITIVE)
    neutral_news = _safe_load_news_file(NEWS_NEUTRAL)
    negative_news = _safe_load_news_file(NEWS_NEGATIVE)


def pick_news(delta: float) -> str:
    if delta > 0.15:
        if positive_news:
            return random.choice(positive_news)
        return "Империон растёт, быки ликованы! 💠"
    elif delta < -0.15:
        if negative_news:
            return random.choice(negative_news)
        return "Империон падает — волатильность на максимуме. 💠"
    else:
        if neutral_news:
            return random.choice(neutral_news)
        return "Империон двигается в боковике, рынок наблюдает. 💠"


# -----------------------------
# ГРАФИК (вариант A)
# -----------------------------
def build_small_graph(history):
    if not history or len(history) < 2:
        return ""

    mn = min(history)
    mx = max(history)
    rng = mx - mn if mx != mn else 1

    blocks = "▁▂▃▄▅▆▇█"
    graph = ""

    for value in history:
        pos = int((value - mn) / rng * (len(blocks) - 1))
        graph += blocks[pos]

    return graph


# -----------------------------
# ОБНОВЛЕНИЕ ЦЕНЫ
# -----------------------------
def update_price():
    old = market_data.get("current_price", 1.0)

    if random.random() < 0.10:
        big = random.uniform(0.50, 0.80)
        direction = random.choice([1, -1])
        delta = round(big * direction, 2)
        new = old * (1 + delta)
    else:
        delta = round(random.uniform(-0.15, 0.20), 2)
        new = old * (1 + delta)

    # 🔥 ГЛАВНОЕ ИСПРАВЛЕНИЕ — два знака
    new = max(0.1, min(100.0, round(new, 2)))

    history = market_data.get("history", [])
    history.append(new)
    if len(history) > 6:
        history.pop(0)

    market_data["history"] = history
    market_data["current_price"] = new
    market_data["last_update"] = datetime.utcnow().isoformat()
    market_data["last_event"] = pick_news(delta)

    save_market()
    return old, new, delta



# -----------------------------
# ПЕРЕСЧЁТ ПОЗИЦИЙ
# -----------------------------
def recalc_all_positions():
    chatcoin = load_chatcoin()
    bank = load_bank()

    if not chatcoin or not bank:
        return

    price = market_data.get("current_price", 1.0)

    for chat_id, users in chatcoin.items():
        for user_id, user_data in users.items():
            positions = user_data.get("positions", [])
            if not positions:
                continue

            for pos in positions:
                if pos.get("closed"):
                    continue

                entry = pos["entry_price"]
                amt = pos["amount"]

                if pos["type"] == "long":
                    pnl = (price - entry) * amt
                    hit_sl = pos.get("stop_loss") is not None and price <= pos["stop_loss"]
                    hit_tp = pos.get("take_profit") is not None and price >= pos["take_profit"]
                else:
                    pnl = (entry - price) * amt
                    hit_sl = pos.get("stop_loss") is not None and price >= pos["stop_loss"]
                    hit_tp = pos.get("take_profit") is not None and price <= pos["take_profit"]

                pnl = round(pnl, 2)
                pos["pnl"] = pnl

                closed = False

                if hit_sl or hit_tp:
                    fee = round(abs(pnl) * 0.10, 2)

                    if pnl >= 0:
                        profit = round(pnl - fee, 2)
                        user_data["balance"] += profit
                    else:
                        loss = abs(pnl)
                        user_data["balance"] -= round(loss + fee, 2)

                    bk = list(bank.keys())[0]
                    bank[bk]["bank_balance"] += fee

                    pos["closed"] = True
                    closed = True

                margin = pos["margin"]
                if not closed and (margin + pnl <= margin * 0.25):
                    fee = round(abs(pnl) * 0.10, 2)
                    user_data["balance"] -= round(abs(pnl) + fee, 2)

                    bk = list(bank.keys())[0]
                    bank[bk]["bank_balance"] += fee

                    pos["closed"] = True

            user_data["positions"] = [p for p in positions if not p.get("closed")]

    save_chatcoin(chatcoin)
    save_bank(bank)


# -----------------------------
# ОТКРЫТИЕ ПОЗИЦИИ
# -----------------------------
def open_position(chat_id, user_id, ptype, amount):
    chat_id = str(chat_id)
    user_id = str(user_id)

    try:
        amount = float(amount)
    except:
        return False, "Нужно ввести число. 💠"

    if amount < 0.1 or amount > 100:
        return False, "Вводи объём от 0.1 до 100 Империона 💠"

    chatcoin = load_chatcoin()
    if chat_id not in chatcoin or user_id not in chatcoin[chat_id]:
        return False, "Сначала зайди в Империю 🏰"

    user_data = chatcoin[chat_id][user_id]
    positions = user_data.setdefault("positions", [])

    if len(positions) >= 10:
        return False, "У тебя уже открыто 10 позиций."

    price = market_data.get("current_price", 1.0)

    pos = {
        "id": str(uuid.uuid4()),
        "type": ptype,
        "amount": amount,
        "entry_price": price,
        "margin": round(price * amount, 2),
        "pnl": 0.0,
        "stop_loss": None,
        "take_profit": None,
        "open_time": datetime.utcnow().isoformat(),
        "closed": False,
    }

    positions.append(pos)
    save_chatcoin(chatcoin)

    return True, f"Позиция {ptype.upper()} {amount} открыта по цене {price}."


# -----------------------------
# ЗАКРЫТИЕ ПОЗИЦИИ
# -----------------------------
def close_position(chat_id, user_id, pos_id):
    chat_id = str(chat_id)
    user_id = str(user_id)

    chatcoin = load_chatcoin()
    bank = load_bank()

    if chat_id not in chatcoin or user_id not in chatcoin[chat_id]:
        return False, "Позиция не найдена."

    user_data = chatcoin[chat_id][user_id]
    positions = user_data.get("positions", [])

    pos = next((p for p in positions if p["id"] == pos_id), None)
    if not pos:
        return False, "Позиция не найдена."

    pnl = pos.get("pnl", 0)
    fee = round(abs(pnl) * 0.10, 2)

    if pnl >= 0:
        user_data["balance"] += round(pnl - fee, 2)
    else:
        user_data["balance"] -= round(abs(pnl) + fee, 2)

    bk = list(bank.keys())[0]
    bank[bk]["bank_balance"] += fee

    user_data["positions"] = [p for p in positions if p["id"] != pos_id]

    save_chatcoin(chatcoin)
    save_bank(bank)

    return True, f"Сделка закрыта. Итог: {pnl:+.2f} (комиссия {fee})."


# -----------------------------
# КЛАВИАТУРЫ
# -----------------------------
def _build_exchange_keyboard(user_id):
    kb = InlineKeyboardMarkup(row_width=2)
    kb.add(
        InlineKeyboardButton("Купить LONG 📈", callback_data=f"ex_open_long_{user_id}"),
        InlineKeyboardButton("Продать SHORT 📉", callback_data=f"ex_open_short_{user_id}")
    )
    kb.add(
        InlineKeyboardButton("Мои позиции 📒", callback_data=f"ex_positions_{user_id}")
    )
    return kb


# -----------------------------
# МЕНЮ БИРЖИ
# -----------------------------
async def show_exchange_menu(bot, callback_query, user_id):
    chat_id = str(callback_query.message.chat.id)
    price = market_data.get("current_price", 1.0)
    history = market_data.get("history", [])

    chatcoin = load_chatcoin()
    positions = chatcoin.get(chat_id, {}).get(str(user_id), {}).get("positions", [])
    total_pnl = sum([p.get("pnl", 0) for p in positions if not p.get("closed")])

    graph = build_small_graph(history)

    last = history[-1]
    prev = history[-2] if len(history) > 1 else last
    diff = round(last - prev, 2)
    sign = "📈" if diff > 0 else ("📉" if diff < 0 else "➖")

    text = [
        "<b>Биржа Империона</b>",
        "",
        f"Текущая цена: <b>{price}</b> 💠",
        f"Изменение за последний тик: <b>{diff:+.2f}</b> {sign}",
    ]

    if positions:
        text.append(f"Твои открытые сделки: <b>{total_pnl:+.2f}</b> 💠")

    if graph:
        text.append("\n📈 <b>График цены:</b>")
        text.append(graph)

    if market_data.get("last_event"):
        text.append("")
        text.append(market_data["last_event"])

    text.append("")
    text.append("Выбери действие:")

    kb = _build_exchange_keyboard(str(user_id))

    await callback_query.message.edit_text(
        "\n".join(text),
        reply_markup=kb,
        parse_mode="HTML"
    )


# -----------------------------
# СПИСОК ПОЗИЦИЙ
# -----------------------------
async def show_positions(bot, callback_query, user_id):
    chat_id = str(callback_query.message.chat.id)
    chatcoin = load_chatcoin()

    positions = chatcoin.get(chat_id, {}).get(str(user_id), {}).get("positions", [])
    positions = [p for p in positions if not p.get("closed")]

    if not positions:
        await callback_query.answer("У тебя нет открытых позиций.", show_alert=True)
        return

    kb = InlineKeyboardMarkup(row_width=1)
    lines = ["<b>Твои открытые позиции:</b>", ""]

    for pos in positions:
        pos_id = pos["id"]
        ptype = pos["type"]
        amount = pos["amount"]
        entry = pos["entry_price"]
        pnl = pos.get("pnl", 0)

        lines.append(f"{ptype.upper()} {amount} @ {entry} | PnL: {pnl:+.2f}")

        kb.add(
            InlineKeyboardButton(
                f"{ptype.upper()} {amount} @ {entry} ({pnl:+.2f})",
                callback_data=f"ex_pos_{pos_id}_{user_id}"
            )
        )

    kb.add(
        InlineKeyboardButton(
            "⬅ Назад",
            callback_data=f"ex_back_{user_id}"
        )
    )

    await callback_query.message.edit_text(
        "\n".join(lines),
        reply_markup=kb,
        parse_mode="HTML"
    )


# -----------------------------
# ДЕТАЛИ ПОЗИЦИИ
# -----------------------------
async def show_position_detail(bot, callback_query, user_id, pos_id):
    chat_id = str(callback_query.message.chat.id)
    chatcoin = load_chatcoin()

    user_data = chatcoin.get(chat_id, {}).get(str(user_id), {})
    positions = user_data.get("positions", [])
    pos = next((p for p in positions if p["id"] == pos_id), None)

    if not pos:
        await callback_query.answer("Позиция не найдена.", show_alert=True)
        return

    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(InlineKeyboardButton("Закрыть позицию ❌", callback_data=f"ex_close_{pos_id}_{user_id}"))
    kb.add(InlineKeyboardButton("⬅ Назад", callback_data=f"ex_positions_{user_id}"))

    text = [
        "<b>Позиция:</b>",
        f"Тип: {pos['type'].upper()}",
        f"Объём: {pos['amount']}",
        f"Цена входа: {pos['entry_price']}",
        f"Текущий PnL: {pos.get('pnl', 0):+0.2f}",
        f"SL: {pos.get('stop_loss')}",
        f"TP: {pos.get('take_profit')}",
        "",
        "Выбери действие:"
    ]

    await callback_query.message.edit_text(
        "\n".join(text),
        reply_markup=kb,
        parse_mode="HTML"
    )


# -----------------------------
# ФОНОВАЯ ЗАДАЧА (исправленная)
# -----------------------------
async def exchange_task(bot):
    load_market()
    load_news()

    while True:
        try:
            # --- обновление цены ---
            try:
                update_price()
            except Exception as e:
                logger.error(f"Ошибка обновления цены: {e}")

            # --- пересчёт всех позиций ---
            try:
                recalc_all_positions()
            except Exception as e:
                logger.error(f"Ошибка пересчёта позиций: {e}")

            # --- подготовка сообщения ---
            msg = (
                "💠 <b>Обновление Империона</b>\n"
                f"Текущая цена: {market_data['current_price']}\n\n"
                f"{market_data.get('last_event', '')}"
            )

            # --- загрузка списка чатов ---
            chatcoin = load_chatcoin()
            chat_ids = list(chatcoin.keys())

            # --- отправляем ОБЯЗАТЕЛЬНО в каждый чат ---
            for chat_id in chat_ids:
                try:
                    await bot.send_message(int(chat_id), msg, parse_mode="HTML")
                except Exception as e:
                    # логируем, но НЕ прерываем работу
                    logger.warning(f"Не удалось отправить новости в чат {chat_id}: {e}")

        except Exception as e:
            # глобальная ошибка в бирже — логируем, но продолжаем работу
            logger.exception(f"Критическая ошибка биржи: {e}")

        # ждём следующий тик
        await asyncio.sleep(3600)
