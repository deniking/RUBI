import asyncio
import random
import json
import requests
import re
import os
import pytz
import logging
from datetime import datetime

from aiogram import Bot, Dispatcher, types
from aiogram.utils import executor

# --- внутренние модули ---
import stats
from weather import handle_weather, process_weather_callback
from horoscope import handle_horoscope, process_horoscope_callback
from joke import handle_joke
from game import (
    start_game as handle_game,
    process_guess,
    process_game_callback,
    show_leaderboard,
    reset_leaderboard
)
from currency import handle_currency, process_currency_callback
from miner import handle_mine_callback, mining_task, load_chatcoin, save_chatcoin
from transfer import handle_transfer, process_transfer_amount, process_transfer_callback
from empire import handle_empire, handle_balance_callback, handle_transfer_callback
from ranks import show_ranks
from businesses import show_businesses
from buy_rank import show_buy_ranks, process_buy_rank
from buy_business import show_buy_businesses, process_buy_business
from empire_ranking import show_empire_ranking, show_empire_ranking_callback
from business_manager import business_task
from utils import keyboard_tasks, delete_keyboard_after_timeout
# >>> BIRZHA: импорт биржи
from exchange import (
    exchange_task,
    show_exchange_menu,
    open_position,
    show_positions,
    show_position_detail,
    close_position
)
# <<< BIRZHA

# --- Банк и Лотерея ---
import bank
import lottery

# --- Логирование ---
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# --- Токены ---
TELEGRAM_TOKEN = "5507838809:AAG8V6HzPIr2xVT5ToVtLsuIbD79iExz0E4"  # <= оставь свой
OPENROUTER_API_KEY = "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" # <= оставь свой

bot = Bot(token=TELEGRAM_TOKEN)
dp = Dispatcher(bot)

STYLES = [
    "приколист", "студент", "шутник", "мент", "пацан с улицы",
    "айтишник", "доктор", "стриптизер", "директор цирка",
    "бизнесмен", "мэр Харькова", "главный шутник на районе"
]

# ожидаем ввод имени империи: {(chat_id, user_id): message_id}
awaiting_empire_name = {}
# >>> BIRZHA: ожидаем ввод объёма для LONG/SHORT
# {(chat_id, user_id): {"type": "long"|"short"}}
awaiting_exchange_amount = {}
# <<< BIRZHA

# ========================= helpers =========================
async def load_triggers():
    try:
        with open("triggers.json", "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Ошибка загрузки triggers.json: {e}")
        return {}

async def generate_response(user_input: str) -> str:
    style = random.choice(STYLES)
    prompt = (
        "Ты — Руби, живёшь в Харькове. Отвечай коротко, с юмором и смайликами, "
        f"в стиле '{style}'. Пользователь написал: {user_input}"
    )
    try:
        resp = requests.post(
            url="https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json",
                "HTTP-Referer": "http://localhost",
                "X-Title": "RubiBot",
            },
            json={"model": "x-ai/grok-3-mini-beta", "messages": [{"role": "user", "content": prompt}]},
            timeout=10
        ).json()
        bot_response = resp["choices"][0]["message"]["content"].strip()
        if bot_response and bot_response[-1] not in ".!?":
            bot_response += random.choice(["!", " 😂", " 😉"])
    except Exception as e:
        logger.error(f"Ошибка в generate_response: {e}")
        bot_response = random.choice([
            "Та шо ты мелешь? 😅",
            "Хай, шо за фигня? 😂",
            "Ну ты жжёшь, братан! 😉"
        ])
    logger.info(f"Пользователь: {user_input} | Бот: {bot_response}")
    return bot_response

# ========================= message handler =========================
@dp.message_handler(content_types=[types.ContentType.TEXT])
async def handle_message(message: types.Message):
    chat_id = str(message.chat.id)
    user_id = str(message.from_user.id)
    try:
        if message.from_user.id == bot.id:
            return

        triggers = await load_triggers()
        username = message.from_user.first_name or message.from_user.username or f"User_{message.from_user.id}"
        telegram_username = message.from_user.username or "none"
        text = (message.text or "").lower().strip()

        await stats.update_stats(int(chat_id), message.from_user.id, username, telegram_username, message=True)

        # ===== Имя Империи: ввод =====
        if (chat_id, user_id) in awaiting_empire_name:
            empire_name = message.text.strip()
            logger.info(f"Пользователь {user_id} ({username}) ввёл имя империи: '{empire_name}'")
            if len(empire_name) > 50:
                await message.reply("Имя империи слишком длинное! Максимум 50 символов. 😢", parse_mode="Markdown")
                return
            try:
                chatcoin = await load_chatcoin()
                chatcoin.setdefault(chat_id, {}).setdefault(user_id, {
                    "username": username,
                    "telegram_username": telegram_username,
                    "balance": 0.0,
                    "daily_earned": 0.0,
                    "last_reset": datetime.now().strftime("%Y-%m-%d"),
                    "rank": None,
                    "businesses": {},
                    "empire_name": None
                })
                chatcoin[chat_id][user_id]["empire_name"] = empire_name
                await save_chatcoin(chatcoin)
                try:
                    await bot.delete_message(chat_id, awaiting_empire_name[(chat_id, user_id)])
                except Exception:
                    pass
                awaiting_empire_name.pop((chat_id, user_id), None)
                await message.reply(f"{username}, ваша империя с именем **{empire_name}** создана! 🏰", parse_mode="Markdown")
                await handle_empire(bot, message)
            except Exception as e:
                logger.error(f"Ошибка сохранения имени империи: {e}")
                await message.reply("Ошибка при сохранении имени империи! 😢", parse_mode="Markdown")
            return

        # >>> BIRZHA: ввод объёма по LONG/SHORT
        if (chat_id, user_id) in awaiting_exchange_amount:
            pos_info = awaiting_exchange_amount.get((chat_id, user_id), {})
            pos_type = pos_info.get("type")  # "long" или "short"
            amount_text = message.text.replace(",", ".").strip()

            try:
                amount = float(amount_text)
            except ValueError:
                await message.reply("Нужно ввести число, например: 1.5 или 0.3 💠", parse_mode="Markdown")
                return

            if amount < 0.1 or amount > 100:
                await message.reply("Объём должен быть от 0.1 до 100 Империона 💠.", parse_mode="Markdown")
                return

            ok, msg = open_position(chat_id, user_id, pos_type, amount)
            awaiting_exchange_amount.pop((chat_id, user_id), None)

            if not ok:
                await message.reply(msg, parse_mode="Markdown")
                return

            # пытаемся найти только что открытую позицию, чтобы предложить SL/TP
            last_pos_id = None
            try:
                chatcoin = await load_chatcoin()
                positions = chatcoin.get(chat_id, {}).get(user_id, {}).get("positions", [])
                if positions:
                    last_pos_id = positions[-1].get("id")
            except Exception as e:
                logger.error(f"Ошибка при получении позиции для SL/TP: {e}")

            if not last_pos_id:
                await message.reply(msg, parse_mode="Markdown")
                return

            kb = types.InlineKeyboardMarkup()
            kb.add(
                types.InlineKeyboardButton(
                    "Установить SL/TP",
                    callback_data=f"ex_slsetup_{last_pos_id}_{user_id}"
                )
            )
            kb.add(
                types.InlineKeyboardButton(
                    "Пропустить",
                    callback_data=f"ex_slskip_{last_pos_id}_{user_id}"
                )
            )

            sent = await message.reply(
                msg + "\n\nХочешь сразу настроить стоп и профит? 😉",
                parse_mode="Markdown",
                reply_markup=kb
            )

            # таймер на первую клавиатуру (SL/TP или пропустить)
            key = (chat_id, user_id, sent.message_id)
            keyboard_tasks[key] = asyncio.create_task(
                delete_keyboard_after_timeout(bot, chat_id, sent.message_id, key)
            )
            return
        # <<< BIRZHA

        # ===== ввод суммы перевода =====
        if await process_transfer_amount(bot, message):
            return

        # ===== ввод ставок лотереи =====
        if await lottery.process_lottery_amount_message(bot, message):
            return

        # ===== ввод сумм банка =====
        if await bank.process_bank_amount_message(bot, message):
            return

        cmd = text.strip()
        clean_cmd = cmd.split('@')[0].strip()

        if clean_cmd in ["империя", "/empire"]:
            # убираем старые клавиатуры
            for key in list(keyboard_tasks.keys()):
                if key[0] == chat_id and key[1] == user_id:
                    try:
                        await bot.delete_message(chat_id, key[2])
                    except Exception:
                        pass
                    try:
                        keyboard_tasks[key].cancel()
                    except Exception:
                        pass
                    keyboard_tasks.pop(key, None)

            chatcoin = await load_chatcoin()
            chatcoin.setdefault(chat_id, {}).setdefault(user_id, {
                "username": username,
                "telegram_username": telegram_username,
                "balance": 0.0,
                "daily_earned": 0.0,
                "last_reset": datetime.now().strftime("%Y-%m-%d"),
                "rank": None,
                "businesses": {},
                "empire_name": None
            })
            await save_chatcoin(chatcoin)
            await handle_empire(bot, message)
            return

        if clean_cmd in ["погода", "/weather"]:
            await handle_weather(bot, message); return
        if clean_cmd in ["гороскоп", "/horoscope"]:
            await handle_horoscope(bot, message); return
        if clean_cmd in ["факт", "/fact"]:
            await handle_joke(bot, message); return
        if clean_cmd in ["игра", "/games"]:
            await handle_game(bot, message); return
        if clean_cmd in ["курс", "/currency"]:
            await handle_currency(bot, message); return
        if clean_cmd in ["топ", "/topgame"]:
            await show_leaderboard(bot, message); return
        if clean_cmd in ["ежедневный_рейтинг", "/force_daily_rating"]:
            await stats.show_daily_stats(bot, message.chat.id)
            await bot.send_message(chat_id, "Текущий ежедневный рейтинг отправлен! 🏆", parse_mode="Markdown")
            return
        if clean_cmd in ["недельный_рейтинг", "/force_weekly_rating"]:
            await stats.show_weekly_stats(bot, message.chat.id)
            await bot.send_message(chat_id, "Текущий недельный рейтинг отправлен! 🏆", parse_mode="Markdown")
            return
        if clean_cmd in ["баланс", "/balance"]:
            chatcoin = await load_chatcoin()
            balance = chatcoin.get(chat_id, {}).get(user_id, {}).get("balance", 0.0)
            await message.reply(f"{username}, твой баланс: {balance:.1f} рубикойн 💰", parse_mode="Markdown")
            return
        if clean_cmd in ["отправить", "/send"]:
            await handle_transfer(bot, message); return

        # игра угадываний
        await process_guess(bot, message)

        cleaned_text = re.sub(r'[^\w\s]', '', text)
        words = cleaned_text.split()

        for trigger, data in (triggers or {}).items():
            aliases = [a.lower() for a in data.get("aliases", [])]
            if trigger.lower() in cleaned_text or any(a in cleaned_text for a in aliases):
                if trigger.lower() == "привет":
                    return
                resp = await generate_response(message.text)
                gif_query = data.get("gif")
                if gif_query:
                    gif_url = await stats.get_tenor_gif(gif_query)
                    if gif_url:
                        await bot.send_animation(chat_id, gif_url, caption=resp, reply_to_message_id=message.message_id, parse_mode="Markdown")
                    else:
                        await bot.send_message(chat_id, resp, reply_to_message_id=message.message_id, parse_mode="Markdown")
                else:
                    await bot.send_message(chat_id, resp, reply_to_message_id=message.message_id, parse_mode="Markdown")
                return

        if "руби" in words or "рубік" in words or \
                (message.reply_to_message and message.reply_to_message.from_user.id == bot.id):
            resp = await generate_response(message.text)
            await bot.send_message(chat_id, resp, reply_to_message_id=message.message_id, parse_mode="Markdown")

    except Exception as e:
        logger.error(f"Ошибка в handle_message для user_id={user_id} chat_id={chat_id}: {e}")

# ========================= callback handlers =========================
@dp.callback_query_handler(lambda c: c.data.startswith("weather_"))
async def weather_callback_handler(callback_query: types.CallbackQuery):
    try:
        await process_weather_callback(bot, callback_query)
    except Exception as e:
        logger.error(f"Ошибка в weather_callback_handler: {e}")

@dp.callback_query_handler(lambda c: c.data.startswith("horo_"))
async def horoscope_callback_handler(callback_query: types.CallbackQuery):
    try:
        await process_horoscope_callback(bot, callback_query)
    except Exception as e:
        logger.error(f"Ошибка в horoscope_callback_handler: {e}")

@dp.callback_query_handler(lambda c: c.data.startswith("currency_"))
async def currency_callback_handler(callback_query: types.CallbackQuery):
    try:
        await process_currency_callback(bot, callback_query)
    except Exception as e:
        logger.error(f"Ошибка в currency_callback_handler: {e}")

@dp.callback_query_handler(lambda c: c.data.startswith("game_"))
async def game_callback_handler(callback_query: types.CallbackQuery):
    try:
        await process_game_callback(bot, callback_query)
    except Exception as e:
        logger.error(f"Ошибка в game_callback_handler: {e}")

@dp.callback_query_handler(lambda c: c.data.startswith("mine_"))
async def mine_callback_handler(callback_query: types.CallbackQuery):
    try:
        await handle_mine_callback(bot, callback_query)
    except Exception as e:
        logger.error(f"Ошибка в mine_callback_handler: {e}")

@dp.callback_query_handler(lambda c: c.data.startswith("transfer_"))
async def transfer_callback_handler(callback_query: types.CallbackQuery):
    try:
        await process_transfer_callback(bot, callback_query)
    except Exception as e:
        logger.error(f"Ошибка в transfer_callback_handler: {e}")

@dp.callback_query_handler(lambda c: c.data.startswith("empire_ranking_page_"))
async def handle_empire_ranking_pagination(callback_query: types.CallbackQuery):
    try:
        await show_empire_ranking_callback(bot, callback_query)
    except Exception as e:
        logger.error(f"Ошибка пагинации рейтинга империй: {e}")
        await callback_query.answer("Ошибка показа рейтинга!", show_alert=True)

# >>> BIRZHA: обработка коллбеков биржи
@dp.callback_query_handler(lambda c: c.data.startswith("ex_"))
async def exchange_callback_handler(callback_query: types.CallbackQuery):
    try:
        chat_id = str(callback_query.message.chat.id)
        user_id = str(callback_query.from_user.id)
        data = callback_query.data

        # если была задача автоудаления клавиатуры — отменяем её при любом действии
        key = (chat_id, user_id, callback_query.message.message_id)
        if key in keyboard_tasks:
            try:
                keyboard_tasks[key].cancel()
            except Exception:
                pass
            keyboard_tasks.pop(key, None)

        parts = data.split("_")
        if len(parts) < 2:
            await callback_query.answer()
            return

        action = parts[1]

        # ------------------------------------------------------------------
        # ex_slsetup_<pos_id>_<uid> — первая клавиатура SL после открытия
        # ------------------------------------------------------------------
        if action == "slsetup":
            if len(parts) < 4:
                await callback_query.answer("Ошибка данных SL.", show_alert=True)
                return

            pos_id = parts[2]
            target_user_id = parts[3]

            if user_id != target_user_id:
                await callback_query.answer("Это не твоя биржа! 😠", show_alert=True)
                return

            chatcoin = await load_chatcoin()
            user_data = chatcoin.get(chat_id, {}).get(user_id)
            if not user_data:
                await callback_query.answer("Позиция не найдена!", show_alert=True)
                return

            positions = user_data.get("positions", [])
            pos = next(
                (p for p in positions if p.get("id") == pos_id and not p.get("closed")),
                None
            )
            if not pos:
                await callback_query.answer("Позиция не найдена или уже закрыта.", show_alert=True)
                return

            kb = types.InlineKeyboardMarkup()
            for pct in [2, 5, 10, 20, 30]:
                kb.add(
                    types.InlineKeyboardButton(
                        f"SL {pct}%",
                        callback_data=f"ex_setsl_{pos_id}_{pct}_{user_id}"
                    )
                )
            # ПРОПУСТИТЬ SL (но не завершить процесс — перейдём к TP)
            kb.add(
                types.InlineKeyboardButton(
                    "Пропустить",
                    callback_data=f"ex_setsl_skip_{pos_id}_{user_id}"
                )
            )

            await callback_query.message.edit_text(
                f"Выбери уровень Stop Loss для позиции {pos_id[:8]}…",
                reply_markup=kb
            )
            await callback_query.answer()

            # таймер для клавиатуры SL (60 секунд)
            key = (chat_id, user_id, callback_query.message.message_id)
            keyboard_tasks[key] = asyncio.create_task(
                delete_keyboard_after_timeout(bot, chat_id, callback_query.message.message_id, key)
            )
            return

        # ------------------------------------------------------------------
        # ex_slskip_<pos_id>_<uid> — полностью пропустить SL/TP (первая клавиатура)
        # ------------------------------------------------------------------
        if action == "slskip":
            if len(parts) < 4:
                await callback_query.answer("Ошибка данных SL.", show_alert=True)
                return

            pos_id = parts[2]
            target_user_id = parts[3]

            if user_id != target_user_id:
                await callback_query.answer("Это не твоя биржа! 😠", show_alert=True)
                return

            # просто удаляем сообщение с кнопками
            try:
                await callback_query.message.delete()
            except Exception:
                pass

            await callback_query.answer("Позиция оставлена без SL/TP.")
            return

        # ------------------------------------------------------------------
        # ex_setsl_...
        # два варианта:
        #   ex_setsl_<pos_id>_<percent>_<uid>
        #   ex_setsl_skip_<pos_id>_<uid>
        # ------------------------------------------------------------------
        if action == "setsl":
            # Вариант 1: ex_setsl_skip_<pos_id>_<uid>
            if len(parts) == 5 and parts[2] == "skip":
                pos_id = parts[3]
                target_user_id = parts[4]

                if user_id != target_user_id:
                    await callback_query.answer("Это не твоя биржа! 😠", show_alert=True)
                    return

                chatcoin = await load_chatcoin()
                user_data = chatcoin.get(chat_id, {}).get(user_id)
                if not user_data:
                    await callback_query.answer("Позиция не найдена!", show_alert=True)
                    return

                positions = user_data.get("positions", [])
                pos = next(
                    (p for p in positions if p.get("id") == pos_id and not p.get("closed")),
                    None
                )
                if not pos:
                    await callback_query.answer("Позиция не найдена или уже закрыта.", show_alert=True)
                    return

                # пропустили установку SL
                pos["stop_loss"] = None
                await save_chatcoin(chatcoin)

                # теперь предлагаем TP
                kb = types.InlineKeyboardMarkup()
                for pct in [5, 10, 20, 50, 100]:
                    kb.add(
                        types.InlineKeyboardButton(
                            f"TP {pct}%",
                            callback_data=f"ex_settp_{pos_id}_{pct}_{user_id}"
                        )
                    )
                kb.add(
                    types.InlineKeyboardButton(
                        "Пропустить",
                        callback_data=f"ex_settp_skip_{pos_id}_{user_id}"
                    )
                )

                await callback_query.message.edit_text(
                    f"Stop Loss не установлен.\nТеперь выбери уровень Take Profit:",
                    reply_markup=kb
                )
                await callback_query.answer()

                # таймер для клавиатуры TP
                key = (chat_id, user_id, callback_query.message.message_id)
                keyboard_tasks[key] = asyncio.create_task(
                    delete_keyboard_after_timeout(bot, chat_id, callback_query.message.message_id, key)
                )
                return

            # Вариант 2: ex_setsl_<pos_id>_<percent>_<uid>
            if len(parts) < 5:
                await callback_query.answer("Ошибка данных SL.", show_alert=True)
                return

            pos_id = parts[2]
            perc_str = parts[3]
            target_user_id = parts[4]

            if user_id != target_user_id:
                await callback_query.answer("Это не твоя биржа! 😠", show_alert=True)
                return

            try:
                p = int(perc_str)
            except Exception:
                await callback_query.answer("Некорректное значение SL.", show_alert=True)
                return

            chatcoin = await load_chatcoin()
            user_data = chatcoin.get(chat_id, {}).get(user_id)
            if not user_data:
                await callback_query.answer("Позиция не найдена!", show_alert=True)
                return

            positions = user_data.get("positions", [])
            pos = next(
                (p for p in positions if p.get("id") == pos_id and not p.get("closed")),
                None
            )
            if not pos:
                await callback_query.answer("Позиция не найдена или уже закрыта.", show_alert=True)
                return

            entry = float(pos.get("entry_price", 1.0))
            p_dec = p / 100.0
            if pos.get("type") == "long":
                sl_price = round(max(0.1, entry * (1 - p_dec)), 1)
            else:
                sl_price = round(min(100.0, entry * (1 + p_dec)), 1)
            pos["stop_loss"] = sl_price

            await save_chatcoin(chatcoin)

            kb = types.InlineKeyboardMarkup()
            for pct in [5, 10, 20, 50, 100]:
                kb.add(
                    types.InlineKeyboardButton(
                        f"TP {pct}%",
                        callback_data=f"ex_settp_{pos_id}_{pct}_{user_id}"
                    )
                )
            kb.add(
                types.InlineKeyboardButton(
                    "Пропустить",
                    callback_data=f"ex_settp_skip_{pos_id}_{user_id}"
                )
            )

            sl_text = pos.get("stop_loss", "нет")
            await callback_query.message.edit_text(
                f"Stop Loss установлен: {sl_text}.\nТеперь выбери уровень Take Profit:",
                reply_markup=kb
            )
            await callback_query.answer()

            # таймер для клавиатуры TP
            key = (chat_id, user_id, callback_query.message.message_id)
            keyboard_tasks[key] = asyncio.create_task(
                delete_keyboard_after_timeout(bot, chat_id, callback_query.message.message_id, key)
            )
            return

        # ------------------------------------------------------------------
        # ex_settp_...
        # два варианта:
        #   ex_settp_<pos_id>_<percent>_<uid>
        #   ex_settp_skip_<pos_id>_<uid>
        # ------------------------------------------------------------------
        if action == "settp":
            # Вариант 1: ex_settp_skip_<pos_id>_<uid>
            if len(parts) == 5 and parts[2] == "skip":
                pos_id = parts[3]
                target_user_id = parts[4]

                if user_id != target_user_id:
                    await callback_query.answer("Это не твоя биржа! 😠", show_alert=True)
                    return

                chatcoin = await load_chatcoin()
                user_data = chatcoin.get(chat_id, {}).get(user_id)
                if not user_data:
                    await callback_query.answer("Позиция не найдена!", show_alert=True)
                    return

                positions = user_data.get("positions", [])
                pos = next(
                    (p for p in positions if p.get("id") == pos_id and not p.get("closed")),
                    None
                )
                if not pos:
                    await callback_query.answer("Позиция не найдена или уже закрыта.", show_alert=True)
                    return

                pos["take_profit"] = None
                await save_chatcoin(chatcoin)

                # завершаем: просто удаляем клавиатуру
                try:
                    await callback_query.message.delete()
                except Exception:
                    pass

                await callback_query.answer("Параметры позиции обновлены.")
                return

            # Вариант 2: ex_settp_<pos_id>_<percent>_<uid>
            if len(parts) < 5:
                await callback_query.answer("Ошибка данных TP.", show_alert=True)
                return

            pos_id = parts[2]
            perc_str = parts[3]
            target_user_id = parts[4]

            if user_id != target_user_id:
                await callback_query.answer("Это не твоя биржа! 😠", show_alert=True)
                return

            try:
                p = int(perc_str)
            except Exception:
                await callback_query.answer("Некорректное значение TP.", show_alert=True)
                return

            chatcoin = await load_chatcoin()
            user_data = chatcoin.get(chat_id, {}).get(user_id)
            if not user_data:
                await callback_query.answer("Позиция не найдена!", show_alert=True)
                return

            positions = user_data.get("positions", [])
            pos = next(
                (p for p in positions if p.get("id") == pos_id and not p.get("closed")),
                None
            )
            if not pos:
                await callback_query.answer("Позиция не найдена или уже закрыта.", show_alert=True)
                return

            entry = float(pos.get("entry_price", 1.0))
            p_dec = p / 100.0
            if pos.get("type") == "long":
                tp_price = round(min(100.0, entry * (1 + p_dec)), 1)
            else:
                tp_price = round(max(0.1, entry * (1 - p_dec)), 1)
            pos["take_profit"] = tp_price

            await save_chatcoin(chatcoin)

            # завершаем: просто удаляем клавиатуру
            try:
                await callback_query.message.delete()
            except Exception:
                pass

            await callback_query.answer("Параметры позиции обновлены.")
            return

        # ------------------------------------------------------------------
        # ex_open_long_<uid> или ex_open_short_<uid>
        # ------------------------------------------------------------------
        if action == "open":
            if len(parts) < 4:
                await callback_query.answer("Ошибка открытия позиции.", show_alert=True)
                return

            pos_type = parts[2]  # long / short
            target_user_id = parts[3]
            if user_id != target_user_id:
                await callback_query.answer("Это не твоя биржа! 😠", show_alert=True)
                return

            # удаляем сообщение с меню биржи (и клавиатуру)
            try:
                await callback_query.message.delete()
            except Exception:
                pass

            # запоминаем, что ждём ввод объёма
            awaiting_exchange_amount[(chat_id, user_id)] = {"type": pos_type}

            nice_type = "LONG" if pos_type == "long" else "SHORT"
            await bot.send_message(
                chat_id,
                f"Введи объём (0.1–100) 💠 для открытия позиции {nice_type}.",
                parse_mode="Markdown"
            )
            await callback_query.answer()
            return

        # ------------------------------------------------------------------
        # ex_positions_<uid> — список открытых позиций
        # ------------------------------------------------------------------
        if action == "positions":
            if len(parts) < 3:
                await callback_query.answer("Ошибка данных позиций.", show_alert=True)
                return

            target_user_id = parts[2]
            if user_id != target_user_id:
                await callback_query.answer("Это не твоя биржа! 😠", show_alert=True)
                return

            await show_positions(bot, callback_query, target_user_id)

            # запускаем таймер удаления клавиатуры «Мои сделки» через 60 секунд
            key = (chat_id, user_id, callback_query.message.message_id)
            keyboard_tasks[key] = asyncio.create_task(
                delete_keyboard_after_timeout(bot, chat_id, callback_query.message.message_id, key)
            )

            await callback_query.answer()
            return

        # ------------------------------------------------------------------
        # ex_back_<uid> — назад в меню биржи
        # ------------------------------------------------------------------
        if action == "back":
            if len(parts) < 3:
                await callback_query.answer("Ошибка возврата.", show_alert=True)
                return

            target_user_id = parts[2]
            if user_id != target_user_id:
                await callback_query.answer("Это не твоя биржа! 😠", show_alert=True)
                return

            await show_exchange_menu(bot, callback_query, target_user_id)

            # снова запускаем таймер удаления клавиатуры биржи
            key = (chat_id, user_id, callback_query.message.message_id)
            keyboard_tasks[key] = asyncio.create_task(
                delete_keyboard_after_timeout(bot, chat_id, callback_query.message.message_id, key)
            )

            await callback_query.answer()
            return

        # ------------------------------------------------------------------
        # ex_pos_<pos_id>_<uid> — детали позиции
        # ------------------------------------------------------------------
        if action == "pos":
            if len(parts) < 4:
                await callback_query.answer("Ошибка данных позиции.", show_alert=True)
                return

            pos_id = parts[2]
            target_user_id = parts[3]
            if user_id != target_user_id:
                await callback_query.answer("Это не твоя биржа! 😠", show_alert=True)
                return

            # порядок аргументов — сначала user_id, потом pos_id
            await show_position_detail(bot, callback_query, target_user_id, pos_id)
            await callback_query.answer()
            return

        # ------------------------------------------------------------------
        # ex_close_<pos_id>_<uid> — закрытие позиции вручную
        # ------------------------------------------------------------------
        if action == "close":
            if len(parts) < 4:
                await callback_query.answer("Ошибка закрытия позиции.", show_alert=True)
                return

            pos_id = parts[2]
            target_user_id = parts[3]
            if user_id != target_user_id:
                await callback_query.answer("Это не твоя биржа! 😠", show_alert=True)
                return

            ok, msg = close_position(chat_id, target_user_id, pos_id)
            await callback_query.answer(msg, show_alert=True)
            await show_positions(bot, callback_query, target_user_id)

            # после обновления списка сделок — снова таймер на удаление
            key = (chat_id, user_id, callback_query.message.message_id)
            keyboard_tasks[key] = asyncio.create_task(
                delete_keyboard_after_timeout(bot, chat_id, callback_query.message.message_id, key)
            )
            return

        # на всякий случай
        await callback_query.answer()

    except Exception:
        logger.exception("Ошибка в exchange_callback_handler:")
        try:
            await callback_query.answer("Ошибка работы биржи! 😢", show_alert=True)
        except Exception:
            pass

# <<< BIRZHA

@dp.callback_query_handler(lambda c: c.data.startswith('empire_'))
async def empire_callback_handler(callback_query: types.CallbackQuery):
    try:
        chat_id = str(callback_query.message.chat.id)
        user_id = str(callback_query.from_user.id)
        data = callback_query.data

        if user_id == str(bot.id):
            await callback_query.answer("Бот не может выполнять действия в Империи!", show_alert=True)
            return

        parts = data.split("_")
        if len(parts) < 3:
            await callback_query.answer("Ошибка обработки запроса!", show_alert=True)
            return

        if parts[1] in ["set", "buy"]:
            action = f"{parts[1]}_{parts[2]}"
            if action in ["buy_rank", "buy_business"]:
                target_user_id = parts[3]
                page = int(parts[4]) if len(parts) > 4 and parts[4].isdigit() else 0
                category = parts[5] if len(parts) > 5 else None
            else:
                target_user_id = parts[-1]
                page, category = 0, None
        else:
            action = parts[1]
            if action in ["ranks", "businesses"]:
                target_user_id = parts[2]
                page = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
                category = None
            else:
                target_user_id = parts[-1]
                page, category = 0, None

        if user_id != target_user_id:
            await callback_query.answer("Это не твоя клавиатура! 😠", show_alert=True)
            return

        # отменяем текущий таймер автоудаления клавиатуры (если был)
        key = (chat_id, user_id, callback_query.message.message_id)
        if key in keyboard_tasks:
            try:
                keyboard_tasks[key].cancel()
            except Exception:
                pass
            keyboard_tasks.pop(key, None)

        if action == "set_name":
            chatcoin = await load_chatcoin()
            existing = (chatcoin.get(chat_id, {}).get(user_id, {}).get("empire_name") or "").strip()
            if existing:
                await callback_query.answer("Имя империи уже задано 🏰", show_alert=True)
                return
            sent = await callback_query.message.answer("Введи имя своей империи (до 50 символов):", parse_mode="Markdown")
            awaiting_empire_name[(chat_id, user_id)] = sent.message_id
            try:
                await callback_query.message.delete()
            except Exception:
                pass
            asyncio.create_task(delete_keyboard_after_timeout(bot, chat_id, sent.message_id, (chat_id, user_id)))
            await callback_query.answer()

        elif action == "balance":
            await handle_balance_callback(bot, callback_query, target_user_id)

        elif action == "transfer":
            await handle_transfer_callback(bot, callback_query, target_user_id)

        elif action == "ranks":
            await show_ranks(bot, callback_query, target_user_id, page); await callback_query.answer()

        elif action == "businesses":
            await show_businesses(bot, callback_query, target_user_id, page); await callback_query.answer()

        elif action == "buy_rank":
            await show_buy_ranks(bot, callback_query, target_user_id, page); await callback_query.answer()

        elif action == "buy_business":
            await show_buy_businesses(bot, callback_query, target_user_id, page, category); await callback_query.answer()

        elif action == "bank":
            await bank.show_bank_menu(bot, callback_query, target_user_id); await callback_query.answer()

        elif action == "lottery":
            await lottery.show_lottery_menu(bot, callback_query, target_user_id); await callback_query.answer()

        # >>> BIRZHA: вызов биржи из Империи
        elif action == "exchange":
            await show_exchange_menu(bot, callback_query, target_user_id)

            # запускаем таймер удаления клавиатуры биржи через 60 секунд
            key = (chat_id, user_id, callback_query.message.message_id)
            keyboard_tasks[key] = asyncio.create_task(
                delete_keyboard_after_timeout(bot, chat_id, callback_query.message.message_id, key)
            )

            await callback_query.answer()
        # <<< BIRZHA

        elif action == "ranking":
            try:
                await callback_query.message.delete()
            except Exception:
                pass
            await show_empire_ranking(bot, callback_query.message, page=0, edit=False)
            await callback_query.answer()

        elif action == "back":
            try:
                await callback_query.message.delete()
            except Exception:
                pass
            await handle_empire(bot, callback_query.message)
            await callback_query.answer()

        else:
            await callback_query.answer("Функционал пока в разработке! 🚧", show_alert=True)

    except Exception as e:
        try:
            _uid = str(getattr(callback_query.from_user, "id", "?"))
            _cid = str(getattr(getattr(callback_query.message, "chat", None), "id", "?"))
            logger.error(f"Ошибка в empire_callback_handler для {_uid} в чате {_cid}: {e}")
        except Exception:
            logger.exception("Ошибка в empire_callback_handler")
        try:
            await callback_query.answer("Ошибка! 😢", show_alert=True)
        except Exception:
            pass

@dp.callback_query_handler(lambda c: c.data.startswith("buy_rank_"))
async def buy_rank_callback_handler(callback_query: types.CallbackQuery):
    try:
        user_id = str(callback_query.from_user.id)
        parts = callback_query.data.split("_")
        target_user_id = parts[2]
        rank_name = "_".join(parts[3:])

        if user_id != target_user_id:
            await callback_query.answer("Это не твоя клавиатура! 😠", show_alert=True)
            return

        await process_buy_rank(bot, callback_query, target_user_id, rank_name)
    except Exception as e:
        logger.error(f"Ошибка в buy_rank_callback_handler: {e}")
        await callback_query.answer("Ошибка при покупке ранга! 😢", show_alert=True)

@dp.callback_query_handler(lambda c: c.data.startswith("buybiz:"))
async def buy_business_callback_handler(callback_query: types.CallbackQuery):
    try:
        # формат: buybiz:<uid>:<biz_id>:<level_index>
        _, target_user_id, business_id, level_index = callback_query.data.split(":")

        user_id = str(callback_query.from_user.id)
        if user_id != target_user_id:
            await callback_query.answer("Это не твоя клавиатура! 😠", show_alert=True)
            return

        # вызываем процесс покупки бизнеса в ПРАВИЛЬНОМ формате
        await process_buy_business(
            bot,
            callback_query,
            target_user_id,        # user_id
            business_id,           # business_id (biz0, biz1, ...)
            int(level_index)       # level_index (0,1,2,...)
        )

    except Exception as e:
        logger.error(f"Ошибка в buy_business_callback_handler: {e}")
        await callback_query.answer("Ошибка при покупке бизнеса! 😢", show_alert=True)



# --- коллбеки банка ---
@dp.callback_query_handler(lambda c: c.data.startswith("bank_"))
async def bank_callback_handler(callback_query: types.CallbackQuery):
    try:
        await bank.process_bank_callback(bot, callback_query)
    except Exception as e:
        logger.error(f"Ошибка в bank_callback_handler: {e}")
        try:
            await callback_query.answer("Ошибка работы банка! 😢", show_alert=True)
        except Exception:
            pass

# --- коллбеки лотереи ---
@dp.callback_query_handler(lambda c: c.data.startswith("lottery_"))
async def lottery_callback_handler(callback_query: types.CallbackQuery):
    try:
        await lottery.process_lottery_callback(bot, callback_query)
    except Exception as e:
        logger.error(f"Ошибка в lottery_callback_handler: {e}")
        try:
            await callback_query.answer("Ошибка лотереи! 😢", show_alert=True)
        except Exception:
            pass

# ========================= helpers tasks =========================
async def delete_name_prompt_after_timeout(bot: Bot, chat_id: str, message_id: int, key: tuple):
    try:
        await asyncio.sleep(60)
        await bot.delete_message(chat_id, message_id)
    except Exception:
        pass
    finally:
        awaiting_empire_name.pop(key, None)

async def rating_task():
    try:
        last_daily_rating_time = None
        last_weekly_rating_time = None
        stats_cache = None
        last_stats_load_time = None
        kyiv_tz = pytz.timezone('Europe/Kyiv')

        while True:
            now = datetime.now(kyiv_tz)
            if stats_cache is None or last_stats_load_time is None or (datetime.now(pytz.UTC) - last_stats_load_time).total_seconds() >= 300:
                stats_cache = await stats.load_stats()
                last_stats_load_time = datetime.now(pytz.UTC)

            if now.hour == 23 and 50 <= now.minute <= 51 and (last_daily_rating_time is None or (datetime.now(pytz.UTC) - last_daily_rating_time).total_seconds() >= 24 * 3600):
                for st_chat_id in list(stats_cache.keys()):
                    try:
                        chat_member = await bot.get_chat_member(int(st_chat_id), bot.id)
                        if chat_member.status in ["left", "kicked"]:
                            await stats.remove_chat_from_stats(st_chat_id)
                            stats_cache.pop(st_chat_id, None)
                            continue
                        await stats.daily_stats(bot, int(st_chat_id))
                    except Exception:
                        await stats.remove_chat_from_stats(st_chat_id)
                        stats_cache.pop(st_chat_id, None)
                last_daily_rating_time = datetime.now(pytz.UTC)

            if now.weekday() == 6 and now.hour == 23 and now.minute == 59 and (last_weekly_rating_time is None or (datetime.now(pytz.UTC) - last_weekly_rating_time).total_seconds() >= 7 * 24 * 3600):
                for st_chat_id in list(stats_cache.keys()):
                    try:
                        chat_member = await bot.get_chat_member(int(st_chat_id), bot.id)
                        if chat_member.status in ["left", "kicked"]:
                            await stats.remove_chat_from_stats(st_chat_id)
                            stats_cache.pop(st_chat_id, None)
                            continue
                        await stats.weekly_stats(bot, int(st_chat_id))
                    except Exception:
                        await stats.remove_chat_from_stats(st_chat_id)
                        stats_cache.pop(st_chat_id, None)
                try:
                    reset_leaderboard()
                except Exception:
                    pass
                last_weekly_rating_time = datetime.now(pytz.UTC)

            await asyncio.sleep(10)
    except Exception as e:
        logger.error(f"Критическая ошибка в rating_task: {e}")

async def scheduler():
    try:
        last_reminder_time = None
        stats_cache = None
        last_stats_load_time = None

        while True:
            if stats_cache is None or last_stats_load_time is None or (datetime.now(pytz.UTC) - last_stats_load_time).total_seconds() >= 300:
                stats_cache = await stats.load_stats()
                last_stats_load_time = datetime.now(pytz.UTC)

            if last_reminder_time is None or (datetime.now(pytz.UTC) - last_reminder_time).total_seconds() >= 150 * 60:
                for st_chat_id in list(stats_cache.keys()):
                    try:
                        chat_member = await bot.get_chat_member(int(st_chat_id), bot.id)
                        if chat_member.status in ["left", "kicked"]:
                            await stats.remove_chat_from_stats(st_chat_id)
                            stats_cache.pop(st_chat_id, None)
                            continue
                        reminder_text = (
                            "Привіт, я Рубі! 🤖 Нагадую, що я вмію:\n\n"
                            "- *ИМПЕРИЯ* або */empire* — меню для управління собственной империей.\n"
                            "- *ПОГОДА* або */weather* — прогноз погоди, вибери період.\n"
                            "- *ГОРОСКОП* або */horoscope* — гороскоп, выбери час і знак.\n"
                            "- *ФАКТ* або */fact* — цікавий факт.\n"
                            "- *ИГРА* або */games* — вгадай число від 0 до 100.\n"
                            "- *КУРС* або */currency* — курс валют.\n"
                            "- *ТОП* або */topgame* — топ гравців чату.\n\n"
                            "Пиши 'Рубі', або відповідай мені, щоб побалакати! 😎"
                        )
                        await bot.send_message(int(st_chat_id), reminder_text, parse_mode="Markdown")
                    except Exception:
                        await stats.remove_chat_from_stats(st_chat_id)
                        stats_cache.pop(st_chat_id, None)
                last_reminder_time = datetime.now(pytz.UTC)

            await asyncio.sleep(10)
    except Exception as e:
        logger.error(f"Критическая ошибка в scheduler: {e}")

# ========================= startup =========================
async def on_startup(_):
    try:
        logger.info("Рубік запускается...")
        if not os.path.exists("data"):
            os.makedirs("data")

        # гарантируем, что lottery.json существует
        if not os.path.exists("lottery.json"):
            with open("lottery.json", "w", encoding="utf-8") as f:
                f.write("{}")

        # фоновые задачи
        asyncio.create_task(scheduler())
        asyncio.create_task(rating_task())
        asyncio.create_task(mining_task(bot))
        asyncio.create_task(business_task(bot))
        asyncio.create_task(bank.bank_task(bot))
        asyncio.create_task(lottery.lottery_task(bot))
        # >>> BIRZHA: фоновая задача биржи
        asyncio.create_task(exchange_task(bot))
        # <<< BIRZHA
        logger.info("Рубік успешно запущен! Ожидаю события…")
    except Exception as e:
        logger.error(f"Ошибка при запуске бота: {e}")
        raise

if __name__ == "__main__":
    try:
        logger.info("Запускаем polling…")
        executor.start_polling(dp, skip_updates=True, on_startup=on_startup)
    except Exception as e:
        logger.error(f"Критическая ошибка в start_polling: {e}")
