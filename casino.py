# casino.py
import asyncio
import json
import logging
from datetime import datetime
from typing import Dict, Tuple

from aiogram import Bot, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from miner import load_chatcoin, save_chatcoin
from utils import keyboard_tasks, delete_keyboard_after_timeout

logger = logging.getLogger(__name__)

# ===================== КОНФИГ =====================
# Суточный лимит запусков игр на пользователя (любой вид игры)
DAILY_TOTAL_LIMIT = 10

# ===================== ВНУТРЕННЕЕ СОСТОЯНИЕ =====================
# Активные игровые сессии: ключ (chat_id, user_id)
# step: "await_bet" -> ждём ввода базовой ставки
#       "panel"     -> показана панель игры
casino_sessions: Dict[Tuple[str, str], dict] = {}

# ===================== ВСПОМОГАТЕЛЬНЫЕ =====================
def _round01(x: float) -> float:
    return round(round(x * 10) / 10, 1)

def _today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")

async def _ensure_user(chat_id: str, user_id: str, username: str, tusername: str) -> dict:
    chatcoin = await load_chatcoin()
    if chat_id not in chatcoin:
        chatcoin[chat_id] = {}
    if user_id not in chatcoin[chat_id]:
        chatcoin[chat_id][user_id] = {
            "username": username,
            "telegram_username": tusername or "none",
            "balance": 0.0,
            "daily_earned": 0.0,
            "last_reset": _today_str(),
            "rank": None,
            "businesses": {},
            "empire_name": None
        }
        await save_chatcoin(chatcoin)
    return chatcoin[chat_id][user_id]

async def _get_balance(chat_id: str, user_id: str) -> float:
    chatcoin = await load_chatcoin()
    return float(chatcoin.get(chat_id, {}).get(user_id, {}).get("balance", 0.0))

async def _change_balance(chat_id: str, user_id: str, delta: float):
    chatcoin = await load_chatcoin()
    chatcoin.setdefault(chat_id, {}).setdefault(user_id, {
        "username": f"ID{user_id}",
        "telegram_username": "none",
        "balance": 0.0,
        "daily_earned": 0.0,
        "last_reset": _today_str(),
        "rank": None,
        "businesses": {},
        "empire_name": None
    })
    chatcoin[chat_id][user_id]["balance"] = _round01(chatcoin[chat_id][user_id]["balance"] + delta)
    await save_chatcoin(chatcoin)

# ---------- банк ----------
async def _load_bank():
    try:
        with open("bank.json", "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except Exception as e:
        logger.error(f"Ошибка чтения bank.json: {e}")
        return {}

async def _save_bank(data):
    try:
        with open("bank.json", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
        logger.info("bank.json сохранён")
    except Exception as e:
        logger.error(f"Ошибка сохранения bank.json: {e}")

async def _bank_add(chat_id: str, amount: float):
    amount = _round01(amount)
    bank = await _load_bank()
    bank.setdefault(chat_id, {}).setdefault("bank_balance", 0.0)
    bank.setdefault(chat_id, {}).setdefault("deposits", {})
    bank.setdefault(chat_id, {}).setdefault("loans", {})
    bank[chat_id]["bank_balance"] = _round01(bank[chat_id]["bank_balance"] + amount)
    await _save_bank(bank)

async def _bank_sub(chat_id: str, amount: float) -> float:
    """Списать из банка (если не хватает, спишем сколько есть). Возвращаем фактически списанное."""
    amount = _round01(amount)
    bank = await _load_bank()
    bank.setdefault(chat_id, {}).setdefault("bank_balance", 0.0)
    bank.setdefault(chat_id, {}).setdefault("deposits", {})
    bank.setdefault(chat_id, {}).setdefault("loans", {})
    have = float(bank[chat_id]["bank_balance"])
    take = min(have, amount)
    bank[chat_id]["bank_balance"] = _round01(have - take)
    await _save_bank(bank)
    return take

# ---------- статистика казино (лимиты) ----------
async def _get_casino_stats(chat_id: str, user_id: str) -> dict:
    chatcoin = await load_chatcoin()
    chatcoin.setdefault(chat_id, {}).setdefault(user_id, {})
    stats = chatcoin[chat_id][user_id].get("casino_stats")
    today = _today_str()
    if not stats or stats.get("date") != today:
        stats = {"date": today, "total_played": 0}
        chatcoin[chat_id][user_id]["casino_stats"] = stats
        await save_chatcoin(chatcoin)
    return stats

async def _inc_casino_plays(chat_id: str, user_id: str, add: int = 1) -> dict:
    chatcoin = await load_chatcoin()
    today = _today_str()
    chatcoin.setdefault(chat_id, {}).setdefault(user_id, {})
    stats = chatcoin[chat_id][user_id].get("casino_stats")
    if not stats or stats.get("date") != today:
        stats = {"date": today, "total_played": 0}
    stats["total_played"] = int(stats.get("total_played", 0)) + add
    chatcoin[chat_id][user_id]["casino_stats"] = stats
    await save_chatcoin(chatcoin)
    return stats

# ===================== ПРАВИЛА И ЭМОДЗИ =====================
EMOJI_MAP = {
    "dice": "🎲",      # 1..6
    "darts": "🎯",     # 1..6
    "bowling": "🎳",   # 1..6
    "basket": "🏀",    # 1..5
    "football": "⚽",  # 1..5
    "slots": "🎰",     # 1..64
}

# сколько длится анимация, чтобы результат не пришёл раньше визуала
ANIM_DELAY = {
    "dice": 3.5,      # 🎲
    "darts": 3.5,     # 🎯
    "bowling": 3.5,   # 🎳
    "basket": 3.2,    # 🏀
    "football": 3.2,  # ⚽
    "slots": 6.2,     # 🎰 крутится дольше
}

def _payout_multiplier(game: str, value: int) -> int:
    """Возвращает множитель выплаты (0=проигрыш, 1=возврат, 2=х2, 5=х5, ...)."""
    if game in ("dice", "darts", "bowling"):  # 1..6
        if value in (1, 2, 3): return 0
        if value == 4: return 1
        if value == 5: return 2
        if value == 6: return 5
        return 0
    if game in ("basket", "football"):  # 1..5
        if value in (1, 2): return 0
        if value == 3: return 1
        if value == 4: return 2
        if value == 5: return 5
        return 0
    if game == "slots":  # 1..64 — авторская сетка с джекпотом
        if value == 64: return 100  # джекпот
        if 61 <= value <= 63: return 25
        if 56 <= value <= 60: return 15
        if 51 <= value <= 55: return 10
        if 41 <= value <= 50: return 5
        if 31 <= value <= 40: return 2
        if 21 <= value <= 30: return 1
        return 0
    return 0

def rules_text() -> str:
    return (
        "📜 <b>Правила Казино</b>\n"
        "• Игры: 🎲 Кубик, 🎯 Дартс, 🏀 Баскет, ⚽ Футбол, 🎳 Боулинг, 🎰 Слоты.\n"
        f"• Суточный лимит: <b>{DAILY_TOTAL_LIMIT}</b> игр на пользователя (любой вид).\n"
        "• Ставка — от 0.1 (кратно 0.1). При отрицательном балансе играть нельзя.\n"
        "• Деньги двигаются: игрок → банк чата → игрок.\n"
        "• Кости/Дартс/Боулинг (1..6): 1–3 проигрыш; 4 — возврат; 5 — ×2; 6 — ×5.\n"
        "• Баскет/Футбол (1..5): 1–2 проигрыш; 3 — возврат; 4 — ×2; 5 — ×5.\n"
        "• Слоты (1..64): 1–20 проигрыш; 21–30 возврат; 31–40 ×2; 41–50 ×5; 51–55 ×10; 56–60 ×15; 61–63 ×25; 64 — <b>×100</b>.\n"
        "• Любая игровая клавиатура живёт 1 минуту и действует только для вызвавшего.\n"
        "Удачи! 🍀"
    )

# ===================== ПУБЛИЧНЫЕ ФУНКЦИИ =====================
async def show_casino_menu(bot: Bot, callback_query: types.CallbackQuery, target_user_id: str):
    chat_id = str(callback_query.message.chat.id)
    user_id = str(callback_query.from_user.id)
    if user_id != target_user_id:
        return await callback_query.answer("Это не твоя клавиатура! 😠", show_alert=True)

    # Удаляем старый авто-удалённый планировщик, если был
    key_old = (chat_id, user_id, callback_query.message.message_id)
    if key_old in keyboard_tasks:
        try: keyboard_tasks[key_old].cancel()
        except Exception: pass
        keyboard_tasks.pop(key_old, None)

    # Покажем остаток лимита
    stats = await _get_casino_stats(chat_id, user_id)
    remain = max(0, DAILY_TOTAL_LIMIT - int(stats.get("total_played", 0)))

    kb = InlineKeyboardMarkup(row_width=3)
    kb.add(
        InlineKeyboardButton("🎲 Кубик", callback_data=f"casino_choose_dice_{user_id}"),
        InlineKeyboardButton("🎯 Дартс", callback_data=f"casino_choose_darts_{user_id}"),
        InlineKeyboardButton("🏀 Баскет", callback_data=f"casino_choose_basket_{user_id}"),
    )
    kb.add(
        InlineKeyboardButton("⚽ Футбол", callback_data=f"casino_choose_football_{user_id}"),
        InlineKeyboardButton("🎳 Боулинг", callback_data=f"casino_choose_bowling_{user_id}")
    )
    kb.add(InlineKeyboardButton("🎰 Слоты", callback_data=f"casino_choose_slots_{user_id}"))
    kb.add(InlineKeyboardButton("📜 Правила", callback_data=f"casino_rules_{user_id}"))
    kb.add(InlineKeyboardButton("⬅️ Назад в Империю", callback_data=f"empire_back_{user_id}"))

    text = (
        "🎰 <b>Казино</b>\nВыбери игру:\n\n"
        f"Сегодня осталось игр: <b>{remain}/{DAILY_TOTAL_LIMIT}</b>"
    )
    try:
        sent = await callback_query.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    except Exception:
        sent = await bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")

    # TTL 60 сек
    key = (chat_id, user_id, sent.message_id)
    keyboard_tasks[key] = asyncio.create_task(delete_keyboard_after_timeout(bot, chat_id, sent.message_id, key))
    await callback_query.answer()

async def process_casino_callback(bot: Bot, callback_query: types.CallbackQuery):
    """Единый обработчик для callback_data, начинающихся с 'casino_'"""
    chat_id = str(callback_query.message.chat.id)
    user_id = str(callback_query.from_user.id)
    data = callback_query.data
    parts = data.split("_")  # casino_<action>_<param>_<target_user_id>...
    if len(parts) < 3:
        return await callback_query.answer("Ошибка!", show_alert=True)

    action = parts[1]
    target_user_id = parts[-1]
    if user_id != target_user_id:
        return await callback_query.answer("Это не твоя клавиатура! 😠", show_alert=True)

    # Отключаем старый таймер удаления и убираем клавиатуру при некоторых действиях
    key = (chat_id, user_id, callback_query.message.message_id)
    if key in keyboard_tasks:
        try: keyboard_tasks[key].cancel()
        except Exception: pass
        keyboard_tasks.pop(key, None)

    # ----- Правила -----
    if action == "rules":
        try:
            await callback_query.message.edit_reply_markup()  # убрать клавиатуру
        except Exception:
            pass
        msg = await bot.send_message(chat_id, rules_text(), parse_mode="HTML")
        # удалить через 60 сек
        await asyncio.sleep(60)
        try:
            await bot.delete_message(chat_id, msg.message_id)
        except Exception:
            pass
        return await callback_query.answer()

    # ----- Выбор игры -----
    if action == "choose":
        game = parts[2]  # dice/darts/basket/football/bowling/slots

        # Проверка лимита до запроса ставки: если 0 — нет смысла продолжать диалог
        stats = await _get_casino_stats(chat_id, user_id)
        remain = max(0, DAILY_TOTAL_LIMIT - int(stats.get("total_played", 0)))
        if remain <= 0:
            try:
                await callback_query.message.edit_reply_markup()
            except Exception:
                pass
            await bot.send_message(chat_id, f"Лимит игр на сегодня исчерпан: {DAILY_TOTAL_LIMIT}/{DAILY_TOTAL_LIMIT}. Приходи завтра! 😊")
        else:
            # Проверим баланс: отрицательный — нельзя
            bal = await _get_balance(chat_id, user_id)
            if bal < 0:
                try:
                    await callback_query.message.edit_reply_markup()
                except Exception:
                    pass
                await bot.send_message(chat_id, "У тебя отрицательный баланс. Игра недоступна. 😕")
                return await callback_query.answer()

            # Ставим сессию «ждём базовую ставку»
            casino_sessions[(chat_id, user_id)] = {
                "game": game,
                "step": "await_bet",
                "base_bet": 0.0,
                "current_bet": 0.0,
                "already_paid": False,
                "panel_msg_id": None,
            }

            # Убираем клавиатуру и просим ставку
            try:
                await callback_query.message.edit_text(
                    f"Ты выбрал игру {EMOJI_MAP.get(game, '🎲')}.\n"
                    f"Сегодня осталось игр: <b>{remain}/{DAILY_TOTAL_LIMIT}</b>\n\n"
                    "Введи базовую ставку (от 0.1, кратно 0.1):",
                    parse_mode="HTML"
                )
            except Exception:
                await bot.send_message(
                    chat_id,
                    f"Ты выбрал игру {EMOJI_MAP.get(game, '🎲')}.\n"
                    f"Сегодня осталось игр: <b>{remain}/{DAILY_TOTAL_LIMIT}</b>\n\n"
                    "Введи базовую ставку (от 0.1, кратно 0.1):",
                    parse_mode="HTML"
                )
        return await callback_query.answer()

    # ----- Панель игры: ИГРАТЬ/Базовая/×2/Завершить -----
    sess = casino_sessions.get((chat_id, user_id))
    if not sess or sess.get("step") != "panel":
        try:
            await callback_query.answer()
        except Exception:
            pass
        return

    game = sess["game"]

    # удалить старую панель, чтобы не копить сообщения
    old_msg_id = sess.get("panel_msg_id")
    if old_msg_id:
        try:
            await bot.delete_message(chat_id, old_msg_id)
        except Exception:
            pass
        sess["panel_msg_id"] = None

    if action == "play":
        # Проверка суточного лимита ПЕРЕД раундом
        stats = await _get_casino_stats(chat_id, user_id)
        total_played = int(stats.get("total_played", 0))
        if total_played >= DAILY_TOTAL_LIMIT:
            casino_sessions.pop((chat_id, user_id), None)
            await bot.send_message(chat_id, f"Лимит игр на сегодня исчерпан: {DAILY_TOTAL_LIMIT}/{DAILY_TOTAL_LIMIT}. Приходи завтра! 😊")
            return await callback_query.answer()

        # Ставка
        bet = _round01(sess["current_bet"])
        if bet < 0.1:
            await bot.send_message(chat_id, "Ставка не задана. Заверши игру и начни заново.")
            return await callback_query.answer()

        if not sess.get("already_paid", False):
            # списываем с баланса и кладём в банк
            bal = await _get_balance(chat_id, user_id)
            if bal < bet:
                await bot.send_message(chat_id, f"Недостаточно средств для ставки {bet:.1f}. Игра завершена.")
                casino_sessions.pop((chat_id, user_id), None)
                return await callback_query.answer()
            await _change_balance(chat_id, user_id, -bet)
            await _bank_add(chat_id, bet)

        # бросаем «кость»
        emoji = EMOJI_MAP.get(game, "🎲")
        dice_msg = await bot.send_dice(int(chat_id), emoji=emoji)

        # подождём окончания анимации, чтобы не спойлерить результат
        await asyncio.sleep(ANIM_DELAY.get(game, 3.0))

        value = int(dice_msg.dice.value)
        mult = _payout_multiplier(game, value)

        payout = _round01(bet * mult) if mult > 0 else 0.0
        text_outcome = f"🎮 Результат {emoji}: <b>{value}</b>\nСтавка: <b>{bet:.1f}</b>\n"
        if mult == 0:
            text_outcome += "Итог: проигрыш. 😿"
        elif mult == 1:
            text_outcome += "Итог: возврат ставки. 🙂"
        else:
            text_outcome += f"Итог: выигрыш ×{mult} → <b>{payout:.1f}</b> 🎉"

        # выплата из банка (если > 0)
        if payout > 0:
            paid = await _bank_sub(chat_id, payout)
            if paid < payout:
                payout = paid
                text_outcome += f"\n(В банке не хватило средств, выплачено: {paid:.1f})"
            await _change_balance(chat_id, user_id, payout)

        # следующий раунд снова потребует списать ставку
        sess["already_paid"] = False

        # Инкремент суточного счётчика после раунда
        stats = await _inc_casino_plays(chat_id, user_id, add=1)
        remain = max(0, DAILY_TOTAL_LIMIT - int(stats.get("total_played", 0)))
        text_outcome += f"\n\nСегодня осталось игр: <b>{remain}/{DAILY_TOTAL_LIMIT}</b>"

        # Переотрисуем панель
        await _show_panel(bot, chat_id, user_id, sess, extra_text=text_outcome)
        return await callback_query.answer()

    if action == "double":
        # Удвоить текущую ставку (без списания сейчас)
        base = _round01(sess.get("base_bet", 0.0))
        curr = _round01(sess.get("current_bet", base))
        new_bet = _round01(curr * 2 if curr >= 0.1 else base * 2)
        if new_bet < 0.1:
            new_bet = 0.1
        sess["current_bet"] = new_bet
        await _show_panel(bot, chat_id, user_id, sess, extra_text=f"Ставка увеличена до {new_bet:.1f}.")
        return await callback_query.answer()

    if action == "base":
        # Сброс на базовую ставку (первую ставку пользователя в этой сессии)
        base = _round01(sess.get("base_bet", 0.0))
        if base < 0.1:
            base = 0.1
        sess["current_bet"] = base
        await _show_panel(bot, chat_id, user_id, sess, extra_text=f"Ставка сброшена к базовой: {base:.1f}.")
        return await callback_query.answer()

    if action == "finish":
        casino_sessions.pop((chat_id, user_id), None)
        try:
            await callback_query.message.edit_reply_markup()
        except Exception:
            pass
        await bot.send_message(chat_id, "Игра завершена. Спасибо за участие! 🎩")
        return await callback_query.answer()

    # защита от «пустых» кликов
    await callback_query.answer()

async def process_casino_amount_message(bot: Bot, message: types.Message) -> bool:
    """Обработка текстового ввода базовой ставки. Возвращает True, если сообщение обработано."""
    try:
        chat_id = str(message.chat.id)
        user_id = str(message.from_user.id)
        username = message.from_user.first_name or message.from_user.username or f"User_{user_id}"
        tusername = message.from_user.username or "none"
        sess = casino_sessions.get((chat_id, user_id))
        if not sess or sess.get("step") != "await_bet":
            return False

        # Пытаемся распарсить число
        try:
            amount = float(str(message.text).replace(",", "."))  # поддержка "0,5"
        except Exception:
            await message.reply("Введи сумму числом, кратно 0.1 (например, 0.3 или 1.0).")
            return True
        amount = _round01(amount)

        if amount < 0.1 or abs(amount * 10 - round(amount * 10)) > 1e-9:
            await message.reply("Ставка должна быть ≥ 0.1 и кратна 0.1 (0.1, 0.2, …, 1.0, …).")
            return True

        # Проверим баланс
        await _ensure_user(chat_id, user_id, username, tusername)
        balance = await _get_balance(chat_id, user_id)
        if balance < 0:
            await message.reply("У тебя отрицательный баланс. Игра недоступна. 😕")
            casino_sessions.pop((chat_id, user_id), None)
            return True
        if balance < amount:
            await message.reply(f"Недостаточно средств. Твой баланс: {balance:.1f}.")
            casino_sessions.pop((chat_id, user_id), None)
            return True

        # Доп. проверка лимита перед началом панели (чтобы не держать сессию вхолостую)
        stats = await _get_casino_stats(chat_id, user_id)
        remain = max(0, DAILY_TOTAL_LIMIT - int(stats.get("total_played", 0)))
        if remain <= 0:
            await message.reply(f"Лимит игр на сегодня исчерпан: {DAILY_TOTAL_LIMIT}/{DAILY_TOTAL_LIMIT}. Приходи завтра! 😊")
            casino_sessions.pop((chat_id, user_id), None)
            return True

        # Списываем базовую ставку СРАЗУ и кладем в банк (как у вас было)
        await _change_balance(chat_id, user_id, -amount)
        await _bank_add(chat_id, amount)

        # Заполняем сессию и отрисовываем панель
        sess["base_bet"] = amount
        sess["current_bet"] = amount
        sess["already_paid"] = True  # первый «PLAY» не списывает повторно
        sess["step"] = "panel"
        await _show_panel(
            bot, chat_id, user_id, sess,
            extra_text=f"Базовая ставка установлена: {amount:.1f}. Удачи!\nСегодня осталось игр: <b>{remain}/{DAILY_TOTAL_LIMIT}</b>"
        )
        return True
    except Exception as e:
        logger.error(f"Ошибка в process_casino_amount_message: {e}")
        return False

# ===================== ОТРИСОВКА ПАНЕЛИ =====================
async def _show_panel(bot: Bot, chat_id: str, user_id: str, sess: dict, extra_text: str = ""):
    """Отрисовать панель игры с кнопками ИГРАТЬ / Базовая / ×2 / Завершить, TTL=60s"""
    game = sess["game"]
    base_bet = _round01(sess.get("base_bet", 0.0))
    curr_bet = _round01(sess.get("current_bet", base_bet))

    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(InlineKeyboardButton("🎮 ИГРАТЬ", callback_data=f"casino_play_{user_id}"))
    kb.row(
        InlineKeyboardButton(f"Базовая: {base_bet:.1f}", callback_data=f"casino_base_{user_id}"),
        InlineKeyboardButton("×2", callback_data=f"casino_double_{user_id}"),
        InlineKeyboardButton("Завершить", callback_data=f"casino_finish_{user_id}"),
    )

    text = (
        f"{EMOJI_MAP.get(game, '🎲')} <b>Игра активна</b>\n"
        f"Текущая ставка: <b>{curr_bet:.1f}</b>\n"
    )
    if extra_text:
        text += "\n" + extra_text

    msg = await bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")
    sess["panel_msg_id"] = msg.message_id

    # TTL 60 сек
    key = (chat_id, user_id, msg.message_id)
    keyboard_tasks[key] = asyncio.create_task(delete_keyboard_after_timeout(bot, chat_id, msg.message_id, key))
