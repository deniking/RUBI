# lottery.py
import asyncio
import json
import os
import random
import string
from datetime import datetime
from typing import Optional

import logging
import pytz
from aiogram import Bot, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from miner import load_chatcoin, save_chatcoin
from utils import keyboard_tasks, delete_keyboard_after_timeout
import stats  # для get_tenor_gif

# ============================ константы / логирование ============================

LOTTERY_FILE = "lottery.json"
BANK_FILE = "bank.json"
KYIV_TZ = pytz.timezone("Europe/Kyiv")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# временное состояние ввода ставки: {user_id: {chat_id, qty, step}}
lottery_state = {}

# ============================ helpers для json ============================

async def _load_json(path: str):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


async def _save_json(path: str, data: dict):
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)
    os.replace(tmp, path)


async def load_lottery():
    return await _load_json(LOTTERY_FILE)


async def save_lottery(data):
    await _save_json(LOTTERY_FILE, data)
    logger.info("lottery.json сохранён")


async def load_bank():
    return await _load_json(BANK_FILE)


async def save_bank(data):
    await _save_json(BANK_FILE, data)
    logger.info("bank.json сохранён")


# ============================ общие утилиты ============================

def _now_kyiv():
    return datetime.now(KYIV_TZ)


def _draw_ids(now: Optional[datetime] = None):
    if now is None:
        now = _now_kyiv()
    year = now.year
    doy = now.timetuple().tm_yday
    return year, doy


def _current_draw_key(now: Optional[datetime] = None) -> str:
    year, doy = _draw_ids(now)
    return f"{year}-{doy}"


def _format_money(x: float) -> float:
    return float(f"{x:.2f}")


def _get_username(user: types.User) -> str:
    if user.username:
        return f"@{user.username}"
    parts = [user.first_name or "", user.last_name or ""]
    name = " ".join(p for p in parts if p).strip()
    return name or f"id{user.id}"


def _tickets_for_user(draw: dict, user_id: str):
    """
    Возвращает список (ticket_id, bet) для указанного пользователя в розыгрыше.
    ticket_id — теперь строка типа 'A3F9K2' (буквы+цифры).
    """
    tickets = draw.get("tickets", {})
    result = []
    for tnum, info in tickets.items():
        if str(info.get("user_id")) == user_id:
            result.append((tnum, float(info.get("bet", 0.0))))
    return result


def _generate_ticket_code(existing: set, length: int = 6) -> str:
    """
    Генерирует случайный код билета: латинские буквы + цифры, например 'A3F9K2'.
    Гарантирует уникальность внутри одного тиража.
    """
    alphabet = string.ascii_uppercase + string.digits
    while True:
        code = "".join(random.choice(alphabet) for _ in range(length))
        if code not in existing:
            return code


async def _auto_delete_message(bot: Bot, chat_id: str, message_id: int, delay_sec: int = 60):
    """
    Автоудаление обычного сообщения (без клавиатуры) через delay_sec секунд.
    """
    try:
        await asyncio.sleep(delay_sec)
        await bot.delete_message(int(chat_id), message_id)
    except Exception:
        pass


# ============================ клавиатуры / отображение ============================

def _lottery_menu_kb(user_id: str) -> InlineKeyboardMarkup:
    """
    Главное меню лотереи — без выбора количества, только "Купить билет".
    """
    kb = InlineKeyboardMarkup(row_width=2)
    kb.add(InlineKeyboardButton("Купить билет 🎫", callback_data=f"lottery_buy_{user_id}"))
    kb.add(
        InlineKeyboardButton("Мой билет 🎫", callback_data=f"lottery_my_{user_id}"),
        InlineKeyboardButton("Правила ℹ️", callback_data=f"lottery_rules_{user_id}")
    )
    kb.add(InlineKeyboardButton("Назад в Империю ↩️", callback_data=f"empire_back_{user_id}"))
    return kb


async def _send_ephemeral(bot: Bot, chat_id: str, user_id: str, text: str, kb: InlineKeyboardMarkup):
    """
    Сообщение с клавиатурой, которая через время снимается задачей delete_keyboard_after_timeout.
    """
    sent = await bot.send_message(int(chat_id), text, reply_markup=kb, parse_mode="HTML")
    key = (chat_id, user_id, sent.message_id)
    if key in keyboard_tasks:
        try:
            keyboard_tasks[key].cancel()
        except Exception:
            pass
        keyboard_tasks.pop(key, None)

    keyboard_tasks[key] = asyncio.create_task(
        delete_keyboard_after_timeout(bot, chat_id, sent.message_id, key)
    )
    return sent


# ============================ публичный API (меню / callbacks) ============================

async def show_lottery_menu(bot: Bot, callback_query: types.CallbackQuery, target_user_id: str):
    """
    Открытие главного меню лотереи из Империи.
    """
    try:
        chat_id = str(callback_query.message.chat.id)
        user_id = str(callback_query.from_user.id)

        if user_id != target_user_id:
            await callback_query.answer("Это не твоя клавиатура! 😠", show_alert=True)
            return

        _, doy = _draw_ids()
        header = (
            f"🎟️ <b>ЛОТЕРЕЯ</b>\n"
            f"Тираж №<b>{doy}</b> (розыгрыш сегодня в 23:00)\n\n"
            f"• Каждый участник может купить <b>ТОЛЬКО 1 билет</b> на текущий тираж.\n"
            f"• Покупка билета доступна с <b>09:00 до 21:00</b> по Киеву.\n"
            f"• Ставка за 1 билет — любая от 0.1 (кратно 0.1).\n\n"
            f"Нажми «Купить билет 🎫», чтобы участвовать."
        )

        try:
            await callback_query.message.delete()
        except Exception:
            pass

        kb = _lottery_menu_kb(target_user_id)
        await _send_ephemeral(bot, chat_id, user_id, header, kb)
        await callback_query.answer()
    except Exception as e:
        logger.error(f"Ошибка show_lottery_menu: {e}")
        await callback_query.answer("Ошибка лотереи! 😢", show_alert=True)


async def process_lottery_callback(bot: Bot, callback_query: types.CallbackQuery):
    """
    Обработка callback-кнопок лотереи:
    lottery_buy_<user_id>
    lottery_my_<user_id>
    lottery_rules_<user_id>
    """
    chat_id = str(callback_query.message.chat.id)
    user_id = str(callback_query.from_user.id)
    data = callback_query.data

    try:
        parts = data.split("_")
        # ["lottery", "buy|my|rules", "<user_id>"]
        if len(parts) < 3:
            await callback_query.answer()
            return

        action = parts[1]
        target_user_id = parts[2]

        if user_id != target_user_id:
            await callback_query.answer("Это не твоя клавиатура! 😠", show_alert=True)
            return

        # отменяем автоудаление старой клавы
        key = (chat_id, user_id, callback_query.message.message_id)
        if key in keyboard_tasks:
            try:
                keyboard_tasks[key].cancel()
            except Exception:
                pass
            keyboard_tasks.pop(key, None)

        # ---------- покупка билета ----------
        if action == "buy":
            # Проверка времени
            now = _now_kyiv()
            if not (9 <= now.hour < 21):
                await callback_query.answer(
                    "🕒 Покупка билетов доступна только с 09:00 до 21:00 по киевскому времени!",
                    show_alert=True
                )
                return

            # Проверка, что у пользователя ещё нет билета на текущий тираж
            lot = await load_lottery()
            draw_key = _current_draw_key()
            draw = lot.get(chat_id, {}).get(draw_key, {})
            user_tickets = _tickets_for_user(draw, user_id)

            if user_tickets:
                await callback_query.answer(
                    "У тебя уже есть билет на сегодняшний тираж. Второй купить нельзя. 😊",
                    show_alert=True
                )
                return

            try:
                await callback_query.message.delete()
            except Exception:
                pass

            # Сохраняем состояние запроса ставки
            lottery_state[user_id] = {
                "chat_id": chat_id,
                "qty": 1,          # всегда 1 билет
                "step": "bet"
            }

            await bot.send_message(
                int(chat_id),
                "Введи ставку за <b>1 билет</b> (от 0.1, кратно 0.1).",
                parse_mode="HTML"
            )
            await callback_query.answer()
            return

        # ---------- мои билеты ----------
        if action == "my":
            try:
                await callback_query.message.delete()
            except Exception:
                pass

            lot = await load_lottery()
            draw_key = _current_draw_key()
            draw = lot.get(chat_id, {}).get(draw_key, {})
            tickets = _tickets_for_user(draw, user_id)
            await callback_query.answer()

            if not tickets:
                sent = await bot.send_message(
                    int(chat_id),
                    "У тебя пока нет билета на текущий тираж. 😴"
                )
                asyncio.create_task(_auto_delete_message(bot, chat_id, sent.message_id, 60))
                return

            total_sum = sum(b for _, b in tickets)
            _, doy = _draw_ids()
            msg = [f"🎫 Твои билеты на тираж №<b>{doy}</b>:"]  # по идее тут всегда 1
            # сортировка по коду билета (алфавитно)
            for t, b in sorted(tickets, key=lambda x: x[0]):
                msg.append(f"• #{t} — ставка {b:.1f}")

            msg.append(
                f"\nВсего билетов: <b>{len(tickets)}</b>, "
                f"суммарная ставка: <b>{_format_money(total_sum):.1f}</b>"
            )

            sent = await bot.send_message(int(chat_id), "\n".join(msg), parse_mode="HTML")
            asyncio.create_task(_auto_delete_message(bot, chat_id, sent.message_id, 60))
            return

        # ---------- правила ----------
        if action == "rules":
            try:
                await callback_query.message.delete()
            except Exception:
                pass

            text = (
                "📜 <b>Правила лотереи</b>\n"
                "• Каждый день — новый тираж (номер = день в году).\n"
                "• Каждый участник может купить <b>только 1 билет</b> на тираж.\n"
                "• Покупка билета: с <b>09:00 до 21:00</b> по Киеву.\n"
                "• Ставка за билет: от <b>0.1</b>, кратно <b>0.1</b>.\n"
                "• Ставка списывается с баланса и уходит в банк чата.\n"
                "• В розыгрыше 3 призовых места, но один человек может занять только <b>одно</b> место.\n"
                "• В 23:00 — старт розыгрыша, 23:01 — статистика, 23:02 — объявление победителей.\n"
                "• После розыгрыша билеты текущего тиража очищаются.\n\n"
                "Номер билета теперь случайный: латинские буквы + цифры (например: <b>AB3F9K</b>).\n"
                "Удачи! 🍀"
            )
            sent = await bot.send_message(int(chat_id), text, parse_mode="HTML")
            asyncio.create_task(_auto_delete_message(bot, chat_id, sent.message_id, 120))
            await callback_query.answer()
            return

    except Exception as e:
        logger.error(f"Ошибка process_lottery_callback: {e}")
        try:
            await callback_query.answer("Ошибка лотереи! 😢", show_alert=True)
        except Exception:
            pass


# ============================ ввод ставки ============================

async def process_lottery_amount_message(bot: Bot, message: types.Message):
    """
    Обработка сообщения пользователя с суммой ставки.
    """
    user_id = str(message.from_user.id)
    chat_id = str(message.chat.id)

    if user_id not in lottery_state:
        return False

    state = lottery_state.get(user_id)
    if not state or state.get("chat_id") != chat_id or state.get("step") != "bet":
        return False

    # парсим сумму
    text = message.text.replace(",", ".").strip()
    try:
        bet = float(text)
    except ValueError:
        await message.reply("❌ Неверный формат суммы. Введи число, например: 1.5")
        return True

    if bet < 0.1:
        await message.reply("❌ Минимальная ставка за 1 билет — 0.1 рубикойн.")
        return True

    # проверка кратности 0.1
    if round(bet * 10) != bet * 10:
        await message.reply("❌ Ставка должна быть кратна 0.1 (например: 0.1, 0.5, 1.0, 1.3).")
        return True

    qty = int(state["qty"])  # всегда 1, но оставим на будущее
    total = _format_money(bet * qty)

    # проверяем баланс пользователя
    chatcoin = await load_chatcoin()
    user_balance = float(chatcoin.get(chat_id, {}).get(user_id, {}).get("balance", 0.0))
    if user_balance < total:
        await message.reply(
            f"❌ У тебя недостаточно средств. Нужно <b>{total:.1f}</b>, "
            f"а у тебя только <b>{user_balance:.1f}</b>.",
            parse_mode="HTML"
        )
        return True

    # ещё раз проверяем, что у пользователя нет билета на текущий тираж
    lot = await load_lottery()
    draw_key = _current_draw_key()
    draw = lot.get(chat_id, {}).get(draw_key, {})
    if _tickets_for_user(draw, user_id):
        await message.reply(
            "У тебя уже есть билет на сегодняшний тираж. Второй купить нельзя. 😊",
            parse_mode="HTML"
        )
        lottery_state.pop(user_id, None)
        return True

    username = _get_username(message.from_user)
    telegram_username = message.from_user.username or ""

    year, doy = _draw_ids()
    now_iso = _now_kyiv().isoformat()

    chat_draws = lot.setdefault(chat_id, {})
    draw = chat_draws.setdefault(draw_key, {
        "year": year,
        "doy": doy,
        "created_ts": now_iso,
        "users": {},
        "tickets": {},
        "announce_sent": False,
        "stats_posted": False,
        "draw_done": False
    })

    # обновляем банк
    bank = await load_bank()
    bank_chat = bank.setdefault(chat_id, {})
    bank_chat["lottery_bank"] = _format_money(float(bank_chat.get("lottery_bank", 0.0)) + total)
    await save_bank(bank)

    # списываем деньги
    chatcoin.setdefault(chat_id, {}).setdefault(user_id, {})
    chatcoin[chat_id][user_id]["balance"] = _format_money(user_balance - total)
    new_balance = float(chatcoin[chat_id][user_id]["balance"])
    await save_chatcoin(chatcoin)

    # создаём один новый билет с СЛУЧАЙНЫМ КОДОМ (буквы+цифры)
    tickets = draw.setdefault("tickets", {})
    existing_codes = set(tickets.keys())
    ticket_code = _generate_ticket_code(existing_codes, length=6)

    tickets[ticket_code] = {
        "user_id": user_id,
        "username": username,
        "tusername": telegram_username,
        "bet": float(bet),
        "ts": _now_kyiv().isoformat()
    }
    draw["users"].setdefault(user_id, {"tickets": []})
    draw["users"][user_id]["tickets"].append(ticket_code)

    await save_lottery(lot)
    lottery_state.pop(user_id, None)

    # подтверждение покупки
    lines = [
        f"🎉 {username}, ты успешно купил билет на сегодняшний тираж!",
        f"Номер билета: <b>#{ticket_code}</b>",
        f"Ставка за билет: <b>{bet:.1f}</b> рубикойн.",
        f"Сумма списания: <b>{total:.1f}</b> рубикойн.",
        f"Текущий баланс: <b>{new_balance:.1f}</b> 💰",
        "\nРозыгрыш состоится сегодня в 23:00. Удачи! 🍀"
    ]
    await message.reply("\n".join(lines), parse_mode="HTML")

    return True


# ============================ задачи 23:00 / 23:01 / 23:02 ============================

async def _announce_2300(bot: Bot, chat_id: str, draw_key: str, title: str):
    try:
        doy = draw_key.split("-")[1]
        text = (
            f"🔔🔔🔔\n"
            f"<b>ВНИМАНИЕ, УЧАСТНИКИ {title}!</b>\n"
            f"Сейчас начнётся розыгрыш тиража №<b>{doy}</b>!"
        )
        await bot.send_message(int(chat_id), text, parse_mode="HTML")
    except Exception as e:
        logger.error(f"announce 23:00 error for chat {chat_id}: {e}")


async def _post_stats_2301(bot: Bot, chat_id: str, draw: dict, draw_key: str, title: str):
    try:
        users = draw.get("users", {})
        tickets = draw.get("tickets", {})
        participants = len([u for u, d in users.items() if d.get("tickets")])
        total_tickets = len(tickets)
        total_sum = sum(float(info.get("bet", 0.0)) for info in tickets.values())

        text = (
            f"ℹ️ <b>Статистика розыгрыша {title}</b>\n"
            f"Тираж №<b>{draw_key.split('-')[1]}</b>\n\n"
            f"Всего участников: <b>{participants}</b>\n"
            f"Всего билетов: <b>{total_tickets}</b>\n"
            f"Всего потрачено: <b>{_format_money(total_sum):.1f}</b> рубикойн"
        )
        await bot.send_message(int(chat_id), text, parse_mode="HTML")
    except Exception as e:
        logger.error(f"post stats 23:01 error for chat {chat_id}: {e}")


async def _draw_2302(bot: Bot, chat_id: str, draw: dict, draw_key: str):
    """
    Сам розыгрыш:
    • максимум 3 победителя
    • один пользователь может выиграть только один приз
    """
    try:
        tickets = draw.get("tickets", {})
        if not tickets:
            await bot.send_message(
                int(chat_id),
                "Сегодня билетов не было — розыгрыш отменён. Завтра повезёт! 😊"
            )
            return

        all_codes = list(tickets.keys())
        random.shuffle(all_codes)

        winners = []
        used_users = set()

        for code in all_codes:
            if len(winners) >= 3:
                break
            info = tickets.get(code, {})
            u_id = info.get("user_id")
            if not u_id or u_id in used_users:
                continue
            winners.append(code)
            used_users.add(u_id)

        if not winners:
            await bot.send_message(
                int(chat_id),
                "Сегодня билетов не было — розыгрыш отменён. Завтра повезёт! 😊"
            )
            return

        multipliers = [50, 25, 10]
        place_labels = ["🥇 Первое место", "🥈 Второе место", "🥉 Третье место"]

        for i, code in enumerate(winners):
            info = tickets[code]
            u_id = info["user_id"]
            bet = float(info.get("bet", 0.0))
            prize = _format_money(bet * multipliers[i])

            chatcoin = await load_chatcoin()
            cur = float(chatcoin.get(chat_id, {}).get(u_id, {}).get("balance", 0.0))
            chatcoin.setdefault(chat_id, {}).setdefault(u_id, {})
            chatcoin[chat_id][u_id]["balance"] = _format_money(cur + prize)
            await save_chatcoin(chatcoin)

            username = info.get("username", f"id{u_id}")
            place = place_labels[i]
            coef = multipliers[i]

            gif = None
            try:
                if i == 0:
                    gif = await stats.get_tenor_gif("winner first place lottery")
                elif i == 1:
                    gif = await stats.get_tenor_gif("winner second place lottery")
                else:
                    gif = await stats.get_tenor_gif("winner third place lottery")
            except Exception:
                gif = None

            caption = (
                f"{place} — {username}!\n"
                f"Билет <b>#{code}</b>, ставка: <b>{bet:.1f}</b>, коэффициент: ×{coef}.\n"
                f"Ставка: <b>{bet:.1f}</b> → Выигрыш: <b>{prize:.1f}</b> 💰"
            )
            if gif:
                try:
                    await bot.send_animation(int(chat_id), gif, caption=caption, parse_mode="HTML")
                except Exception:
                    await bot.send_message(int(chat_id), caption, parse_mode="HTML")
            else:
                await bot.send_message(int(chat_id), caption, parse_mode="HTML")

        await bot.send_message(
            int(chat_id),
            "Спасибо за игру! 🎉 Поздравляем победителей! Завтра — новый тираж. Не пропусти! 🍀",
            parse_mode="HTML"
        )

    except Exception as e:
        logger.error(f"draw 23:02 error for chat {chat_id}: {e}")


# ============================ фоновая задача лотереи ============================

async def lottery_task(bot: Bot):
    """
    Фоновая задача, которую нужно запускать в main.py.
    Каждые 10 секунд проверяет текущее время и
    в 23:00 / 23:01 / 23:02 выполняет этапы розыгрыша.
    """
    await asyncio.sleep(5)
    while True:
        try:
            now = _now_kyiv()
            draw_key = _current_draw_key(now)

            lot = await load_lottery()
            for chat_id, draws in list(lot.items()):
                draw = draws.get(draw_key)
                if not draw:
                    continue

                try:
                    chat = await bot.get_chat(int(chat_id))
                    title = chat.title or "чата"
                except Exception:
                    title = "чата"

                hour = now.hour
                minute = now.minute

                # 23:00 — объявление о начале розыгрыша
                if not draw.get("announce_sent") and hour == 23 and minute == 0:
                    await _announce_2300(bot, chat_id, draw_key, title)
                    draw["announce_sent"] = True
                    await save_lottery(lot)

                # 23:01 — пост статистики
                if not draw.get("stats_posted") and hour == 23 and minute == 1:
                    await _post_stats_2301(bot, chat_id, draw, draw_key, title)
                    draw["stats_posted"] = True
                    await save_lottery(lot)

                # 23:02 — сам розыгрыш и очистка
                if not draw.get("draw_done") and hour == 23 and minute == 2:
                    await _draw_2302(bot, chat_id, draw, draw_key)
                    draw["draw_done"] = True
                    await save_lottery(lot)

                    # очищаем тираж из lottery.json
                    try:
                        draws.pop(draw_key, None)
                        if not draws:
                            lot.pop(chat_id, None)
                        await save_lottery(lot)
                    except Exception as e:
                        logger.error(f"Не удалось очистить lottery.json после розыгрыша: {e}")

        except Exception as e:
            logger.error(f"Критическая ошибка в lottery_task: {e}")

        await asyncio.sleep(10)
