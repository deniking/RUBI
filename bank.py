# bank.py
import asyncio
import json
import logging
from datetime import datetime, timedelta
from typing import Dict, Any, Tuple
import pytz
from aiogram import Bot, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from miner import load_chatcoin, save_chatcoin
from utils import keyboard_tasks, delete_keyboard_after_timeout

# ================== ЛОГИРОВАНИЕ ==================
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# ================== НАСТРОЙКИ ==================
KYIV_TZ = pytz.timezone('Europe/Kyiv')

# Линейная сетка процентов: 1д = 2%, 2д = 4%, ... 7д = 14%
DAYS_OPTIONS = [1, 2, 3, 4, 5, 6, 7]
PERCENT_PER_DAY = 2  # %

# Ограничения кредита
MAX_LOAN_AMOUNT = 200.0  # максимум 200 рубикойн

# Хранилище состояния ввода суммы (как в transfer.py)
bank_state: Dict[str, Dict[str, Any]] = {}
# Формат:
# bank_state[user_id] = {
#   "chat_id": str, "username": str, "mode": "deposit"|"loan",
#   "days": int, "rate": float, "step": "amount",
#   "message_id": int, "last_interaction": float
# }

# Где хранить банк (поддержка и абсолютного, и относительного пути)
BANK_PATHS = ["C:/RUBI/bank.json", "bank.json"]

# ================== УТИЛЫ ==================
def _round01(x: float) -> float:
    # округление до одного знака после запятой (шаг 0.1)
    return round(round(x * 10) / 10, 1)

def _now_kyiv() -> datetime:
    return datetime.now(KYIV_TZ)

def _iso(dt: datetime) -> str:
    return dt.astimezone(KYIV_TZ).isoformat()

def _parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(s).astimezone(KYIV_TZ)

def _load_bank() -> Dict[str, Any]:
    for p in BANK_PATHS:
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
                logger.info(f"bank.json загружен из {p}")
                return data
        except FileNotFoundError:
            continue
        except Exception as e:
            logger.error(f"Ошибка чтения {p}: {e}")
    logger.warning("bank.json не найден, возвращаем пустой объект")
    return {}

def _save_bank(bank: Dict[str, Any]):
    last_err = None
    for p in BANK_PATHS:
        try:
            with open(p, "w", encoding="utf-8") as f:
                json.dump(bank, f, ensure_ascii=False, indent=4)
            logger.info(f"bank.json сохранён в {p}")
            return
        except Exception as e:
            last_err = e
            logger.error(f"Ошибка сохранения {p}: {e}")
    if last_err:
        raise last_err

def _ensure_chat(bank: Dict[str, Any], chat_id: str):
    bank.setdefault(chat_id, {
        "bank_balance": 0.0,
        "deposits": {},   # user_id -> [ {amount, rate, start, end, user, tusername} ]
        "loans": {}       # user_id -> [ {amount, rate, start, end, user, tusername} ]
    })

def _rate_for_days(days: int) -> float:
    return days * PERCENT_PER_DAY

def _fmt_user(telegram_username: str, username: str) -> str:
    if telegram_username and telegram_username != "none":
        return f"@{telegram_username}"
    return username or "Пользователь"

def _human_timedelta(end: datetime, now: datetime) -> str:
    if end <= now:
        return "0ч 0м"
    delta = end - now
    h = int(delta.total_seconds() // 3600)
    m = int((delta.total_seconds() % 3600) // 60)
    return f"{h}ч {m}м"

def _has_active_loan(bank: Dict[str, Any], chat_id: str, user_id: str, now: datetime) -> bool:
    """Есть ли у пользователя незакрытый кредит (end > now) в этом чате."""
    try:
        loans = bank.get(chat_id, {}).get("loans", {}).get(user_id, [])
        for l in loans:
            try:
                end = _parse_iso(l.get("end", ""))
            except Exception:
                # в спорных случаях считаем как активный, чтобы не допустить новый
                return True
            if now < end:
                return True
    except Exception:
        return True
    return False

# ================== КЛАВИАТУРЫ ==================
def _bank_root_kb(user_id: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(
        InlineKeyboardButton("Положить под % 📈", callback_data=f"bank_deposit_{user_id}"),
        InlineKeyboardButton("Взять под % 💳", callback_data=f"bank_loan_{user_id}"),
        InlineKeyboardButton("Активные вклады/кредиты 📋", callback_data=f"bank_active_{user_id}"),
    )
    kb.add(InlineKeyboardButton("⬅ В Империю", callback_data=f"empire_back_{user_id}"))
    return kb

def _periods_kb(prefix: str, user_id: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardMarkup(row_width=2)
    for d in DAYS_OPTIONS:
        r = _rate_for_days(d)
        kb.add(InlineKeyboardButton(f"{d} дн • {int(r)}%", callback_data=f"{prefix}_{user_id}_{d}"))
    kb.add(InlineKeyboardButton("⬅ Назад", callback_data=f"bank_menu_{user_id}"))
    return kb

# ================== ПУБЛИЧНЫЕ ВХОДЫ ==================
async def show_bank_menu(bot: Bot, callback_query: types.CallbackQuery, user_id: str):
    """Главное меню Банка"""
    chat_id = str(callback_query.message.chat.id)
    bank = _load_bank()
    _ensure_chat(bank, chat_id)
    bal = bank[chat_id].get("bank_balance", 0.0)

    text = (
        f"🏦 <b>Банк чата</b>\n"
        f"Общий баланс банка: <b>{_round01(bal):.1f}</b> рубикойн.\n\n"
        "Выберите действие:"
    )
    kb = _bank_root_kb(user_id)

    # редактируем / пересылаем
    try:
        await bot.edit_message_text(text, chat_id=chat_id, message_id=callback_query.message.message_id,
                                    reply_markup=kb, parse_mode="HTML")
        message_id = callback_query.message.message_id
    except Exception:
        sent = await bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")
        message_id = sent.message_id
        try:
            await bot.delete_message(chat_id, callback_query.message.message_id)
        except Exception:
            pass

    # таймер удаления клавиатуры
    key = (chat_id, user_id, message_id)
    if key in keyboard_tasks:
        try:
            keyboard_tasks[key].cancel()
        except Exception:
            pass
    keyboard_tasks[key] = asyncio.create_task(delete_keyboard_after_timeout(bot, chat_id, message_id, key))

async def process_bank_amount_message(bot: Bot, message: types.Message) -> bool:
    """
    Обработка пользовательского ввода суммы для депозита/кредита.
    Возвращает True, если сообщение было обработано и дальше по пайплайну его обрабатывать не нужно.
    """
    user_id = str(message.from_user.id)
    chat_id = str(message.chat.id)
    if user_id not in bank_state or bank_state[user_id].get("step") != "amount":
        return False

    username = message.from_user.first_name or message.from_user.username or f"User_{user_id}"
    amount_text = message.text.strip().replace(",", ".")
    try:
        amount = float(amount_text)
        # шаг 0.1 и минимум 0.1
        if amount < 0.1 or (amount * 10) % 1 != 0:
            raise ValueError
        amount = _round01(amount)
    except Exception:
        await message.reply("Введи сумму числом, кратно 0.1 (например, 0.3 или 5.0).")
        return True

    # Контекст
    mode = bank_state[user_id]["mode"]  # "deposit" | "loan"
    days = bank_state[user_id]["days"]
    rate = bank_state[user_id]["rate"]

    if mode == "deposit":
        ok, err = await _create_deposit(chat_id, user_id, username, message.from_user.username or "none", amount, days, rate)
        if not ok:
            await message.reply(err)
            # ❗ на ошибке убираем приглашение и чистим состояние
            try:
                msg_id = bank_state[user_id].get("message_id")
                if msg_id:
                    await bot.delete_message(chat_id, msg_id)
            except Exception:
                pass
            bank_state.pop(user_id, None)
            return True
        await message.reply(
            f"✅ Депозит оформлен: <b>{amount:.1f}</b> на <b>{days} дн</b> под <b>{int(rate)}%</b>.\n"
            f"Выплата через <b>{days * 24}</b> ч.", parse_mode="HTML"
        )
    else:  # loan
        ok, err = await _create_loan(chat_id, user_id, username, message.from_user.username or "none", amount, days, rate)
        if not ok:
            await message.reply(err)
            # ❗ на ошибке убираем приглашение и чистим состояние
            try:
                msg_id = bank_state[user_id].get("message_id")
                if msg_id:
                    await bot.delete_message(chat_id, msg_id)
            except Exception:
                pass
            bank_state.pop(user_id, None)
            return True
        await message.reply(
            f"✅ Кредит выдан: <b>{amount:.1f}</b> на <b>{days} дн</b> под <b>{int(rate)}%</b>.\n"
            f"Списания через <b>{days * 24}</b> ч.", parse_mode="HTML"
        )

    # удаляем приглашение и чистим состояние
    try:
        msg_id = bank_state[user_id].get("message_id")
        if msg_id:
            await bot.delete_message(chat_id, msg_id)
    except Exception:
        pass
    bank_state.pop(user_id, None)
    return True

async def process_bank_callback(bot: Bot, callback_query: types.CallbackQuery):
    """Единый обработчик всех bank_* callback'ов"""
    chat_id = str(callback_query.message.chat.id)
    user_id = str(callback_query.from_user.id)
    username = callback_query.from_user.first_name or callback_query.from_user.username or f"User_{user_id}"
    data = callback_query.data

    # Безопасность: кликает только владелец клавиатуры
    try:
        parts = data.split("_")
        owner_id = parts[-1]
        if parts[1] in ["period"]:
            pass
        else:
            if owner_id != user_id:
                await callback_query.answer("Это не твоя клавиатура! 😠", show_alert=True)
                return
    except Exception:
        pass

    # Снимаем таймер предыдущей клавы
    key = (chat_id, user_id, callback_query.message.message_id)
    if key in keyboard_tasks:
        try:
            keyboard_tasks[key].cancel()
            del keyboard_tasks[key]
        except Exception:
            pass

    if data.startswith("bank_menu_") or data.startswith("empire_bank_"):
        await show_bank_menu(bot, callback_query, user_id)
        await callback_query.answer()
        return

    if data.startswith("bank_deposit_"):
        text = "💰 Выбери срок <b>депозита</b>:"
        kb = _periods_kb("bank_period_deposit", user_id)
        await _edit_or_send(bot, callback_query, text, kb)
        await callback_query.answer()
        return

    if data.startswith("bank_loan_"):
        # ❗ Предварительные проверки ДО показа клавиатуры периодов
        bank = _load_bank()
        _ensure_chat(bank, chat_id)
        now = _now_kyiv()

        # Проверка активного кредита
        if _has_active_loan(bank, chat_id, user_id, now):
            try:
                await bot.delete_message(chat_id, callback_query.message.message_id)
            except Exception:
                pass
            await bot.send_message(
                chat_id,
                "У тебя уже есть активный кредит. Погаси его прежде, чем брать новый.",
                parse_mode="HTML"
            )
            await callback_query.answer()
            return

        # Проверка отрицательного баланса
        chatcoin = await load_chatcoin()
        user_balance = float(chatcoin.get(chat_id, {}).get(user_id, {}).get("balance", 0.0))
        if user_balance < 0:
            try:
                await bot.delete_message(chat_id, callback_query.message.message_id)
            except Exception:
                pass
            await bot.send_message(
                chat_id,
                f"Кредит недоступен: у тебя отрицательный баланс ({user_balance:.1f}). Пополни счёт.",
                parse_mode="HTML"
            )
            await callback_query.answer()
            return

        # Если всё ок — показываем периоды
        text = (
            "💳 Выбери срок <b>кредита</b>:\n"
            "• Максимум: <b>200.0</b>\n"
            "• Если у тебя <b>отрицательный баланс</b> — кредит не выдаётся.\n"
            "• Если у тебя уже <b>есть активный кредит</b> — новый не выдаётся."
        )
        kb = _periods_kb("bank_period_loan", user_id)
        await _edit_or_send(bot, callback_query, text, kb)
        await callback_query.answer()
        return

    if data.startswith("bank_period_"):
        # bank_period_<mode>_<user>_<days>
        try:
            _, _, mode, uid, days_str = data.split("_")
            if uid != user_id:
                await callback_query.answer("Это не твоя клавиатура! 😠", show_alert=True)
                return
            days = int(days_str)
            rate = _rate_for_days(days)
        except Exception:
            await callback_query.answer("Ошибка выбора периода!", show_alert=True)
            return

        # ❗ Доп. защита для кредита (если как-то прошли дальше)
        if mode == "loan":
            bank = _load_bank()
            _ensure_chat(bank, chat_id)
            now = _now_kyiv()
            if _has_active_loan(bank, chat_id, user_id, now):
                try:
                    await bot.delete_message(chat_id, callback_query.message.message_id)
                except Exception:
                    pass
                await bot.send_message(chat_id, "У тебя уже есть активный кредит. Погаси его прежде, чем брать новый.", parse_mode="HTML")
                await callback_query.answer()
                return
            chatcoin = await load_chatcoin()
            user_balance = float(chatcoin.get(chat_id, {}).get(user_id, {}).get("balance", 0.0))
            if user_balance < 0:
                try:
                    await bot.delete_message(chat_id, callback_query.message.message_id)
                except Exception:
                    pass
                await bot.send_message(chat_id, f"Кредит недоступен: у тебя отрицательный баланс ({user_balance:.1f}). Пополни счёт.", parse_mode="HTML")
                await callback_query.answer()
                return

        # Запрашиваем сумму
        bank_state[user_id] = {
            "chat_id": chat_id,
            "username": username,
            "mode": "deposit" if mode == "deposit" else "loan",
            "days": days,
            "rate": rate,
            "step": "amount",
        }
        if mode == "deposit":
            prompt = f"Введи сумму для <b>депозита</b> (кратно 0.1). Срок: <b>{days} дн</b>, ставка: <b>{int(rate)}%</b>."
        else:
            prompt = (
                f"Введи сумму для <b>кредита</b> (кратно 0.1, максимум <b>{MAX_LOAN_AMOUNT:.1f}</b>). "
                f"Срок: <b>{days} дн</b>, ставка: <b>{int(rate)}%</b>.\n"
                f"Важно: при <b>отрицательном балансе</b> или наличии <b>активного кредита</b> кредит не выдаётся."
            )
        sent = await bot.send_message(chat_id, prompt, parse_mode="HTML")
        bank_state[user_id]["message_id"] = sent.message_id
        bank_state[user_id]["last_interaction"] = asyncio.get_event_loop().time()
        # таймер автосноса приглашения через 60с бездействия
        asyncio.create_task(_delete_message_after_timeout(bot, chat_id, user_id, sent.message_id))
        # удаляем старую клаву
        try:
            await bot.delete_message(chat_id, callback_query.message.message_id)
        except Exception:
            pass
        await callback_query.answer()
        return

    if data.startswith("bank_active_"):
        await _show_active(bot, callback_query, user_id)
        await callback_query.answer()
        return

    if data.startswith("empire_back_"):
        await callback_query.answer()
        return

    # fallback
    await callback_query.answer("Функция в разработке 🚧", show_alert=True)

# ================== ЛОГИКА ОПЕРАЦИЙ ==================
async def _create_deposit(chat_id: str, user_id: str, username: str, tusername: str,
                          amount: float, days: int, rate: float) -> Tuple[bool, str]:
    # Проверяем баланс пользователя
    chatcoin = await load_chatcoin()
    user = chatcoin.get(chat_id, {}).get(user_id)
    if not user:
        return False, "Пользователь не найден в chatcoin.json!"
    if user["balance"] < amount:
        return False, f"Недостаточно средств! Баланс: {user['balance']:.1f} 💰"

    # Списываем с пользователя, кладём в банк
    bank = _load_bank()
    _ensure_chat(bank, chat_id)

    user["balance"] = _round01(user["balance"] - amount)
    bank[chat_id]["bank_balance"] = _round01(bank[chat_id].get("bank_balance", 0) + amount)

    start = _now_kyiv()
    end = start + timedelta(days=days)

    dep = {
        "amount": amount,
        "rate": rate,
        "start": _iso(start),
        "end": _iso(end),
        "user": username,
        "tusername": tusername
    }
    bank[chat_id]["deposits"].setdefault(user_id, []).append(dep)

    await save_chatcoin(chatcoin)
    _save_bank(bank)
    return True, ""

async def _create_loan(chat_id: str, user_id: str, username: str, tusername: str,
                       amount: float, days: int, rate: float) -> Tuple[bool, str]:
    # 1) Проверим пользователя и его баланс (кредит не выдаём при отрицательном балансе)
    chatcoin = await load_chatcoin()
    user = chatcoin.get(chat_id, {}).get(user_id)
    if not user:
        return False, "Пользователь не найден в chatcoin.json!"
    user_balance = float(user.get("balance", 0.0))
    if user_balance < 0:
        return False, f"Кредит недоступен: у тебя отрицательный баланс ({user_balance:.1f}). Пополни счёт."

    # 2) Лимит суммы кредита
    if amount > MAX_LOAN_AMOUNT:
        return False, f"Максимальная сумма кредита: {MAX_LOAN_AMOUNT:.1f} рубикойн."

    # 3) Проверка на уже активный кредит
    bank = _load_bank()
    _ensure_chat(bank, chat_id)
    now = _now_kyiv()
    if _has_active_loan(bank, chat_id, user_id, now):
        return False, "У тебя уже есть активный кредит. Погаси его прежде, чем брать новый."

    # 4) Проверяем, хватает ли средств банка
    if bank[chat_id]["bank_balance"] < amount:
        return False, f"В банке недостаточно средств! Доступно: {bank[chat_id]['bank_balance']:.1f} 💰"

    # Даем кредит пользователю
    user["balance"] = _round01(user_balance + amount)
    bank[chat_id]["bank_balance"] = _round01(bank[chat_id]["bank_balance"] - amount)

    start = now
    end = start + timedelta(days=days)
    loan = {
        "amount": amount,
        "rate": rate,
        "start": _iso(start),
        "end": _iso(end),
        "user": username,
        "tusername": tusername
    }
    bank[chat_id]["loans"].setdefault(user_id, []).append(loan)

    await save_chatcoin(chatcoin)
    _save_bank(bank)
    return True, ""

async def _show_active(bot: Bot, callback_query: types.CallbackQuery, user_id: str):
    chat_id = str(callback_query.message.chat.id)
    bank = _load_bank()
    _ensure_chat(bank, chat_id)
    now = _now_kyiv()

    deps = bank[chat_id].get("deposits", {})
    loans = bank[chat_id].get("loans", {})

    # Заголовок и баланс банка
    lines = [
        f"🏦 <b>Активные операции</b>",
        f"Баланс банка: <b>{_round01(bank[chat_id].get('bank_balance', 0)):.1f}</b> 💰",
        ""
    ]

    # Секция МОИ операции
    mine_lines = []
    if user_id in deps and deps[user_id]:
        mine_lines.append("• <u>Мои вклады</u>:")
        for d in deps[user_id]:
            end = _parse_iso(d["end"])
            remain = _human_timedelta(end, now)
            mine_lines.append(f"  — {_round01(d['amount']):.1f} под {int(d['rate'])}% | осталось {remain}")
    if user_id in loans and loans[user_id]:
        mine_lines.append("• <u>Мои кредиты</u>:")
        for l in loans[user_id]:
            end = _parse_iso(l["end"])
            remain = _human_timedelta(end, now)
            mine_lines.append(f"  — {_round01(l['amount']):.1f} под {int(l['rate'])}% | осталось {remain}")
    if not mine_lines:
        mine_lines.append("• У тебя нет активных вкладов или кредитов.")

    lines += mine_lines + ["", "👥 <b>По чату</b>:"]

    # Секция ПО ЧАТУ
    had_any = False
    for uid, items in deps.items():
        for d in items:
            end = _parse_iso(d["end"])
            remain = _human_timedelta(end, now)
            who = _fmt_user(d.get("tusername", "none"), d.get("user", ""))
            lines.append(f"  🟢 Вклад — {who}: {_round01(d['amount']):.1f} под {int(d['rate'])}% | {remain}")
            had_any = True
    for uid, items in loans.items():
        for l in items:
            end = _parse_iso(l["end"])
            remain = _human_timedelta(end, now)
            who = _fmt_user(l.get("tusername", "none"), l.get("user", ""))
            lines.append(f"  🔴 Кредит — {who}: {_round01(l['amount']):.1f} под {int(l['rate'])}% | {remain}")
            had_any = True
    if not had_any:
        lines.append("  — Пока пусто.")

    text = "\n".join(lines)
    kb = InlineKeyboardMarkup().add(
        InlineKeyboardButton("⬅ В Банк", callback_data=f"bank_menu_{user_id}")
    )
    await _edit_or_send(bot, callback_query, text, kb)

async def _edit_or_send(bot: Bot, callback_query: types.CallbackQuery, text: str, kb: InlineKeyboardMarkup):
    chat_id = str(callback_query.message.chat.id)
    user_id = str(callback_query.from_user.id)
    try:
        await bot.edit_message_text(text, chat_id=chat_id, message_id=callback_query.message.message_id,
                                    reply_markup=kb, parse_mode="HTML")
        message_id = callback_query.message.message_id
    except Exception:
        sent = await bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")
        message_id = sent.message_id
        try:
            await bot.delete_message(chat_id, callback_query.message.message_id)
        except Exception:
            pass
    key = (chat_id, user_id, message_id)
    if key in keyboard_tasks:
        try:
            keyboard_tasks[key].cancel()
        except Exception:
            pass
    keyboard_tasks[key] = asyncio.create_task(delete_keyboard_after_timeout(bot, chat_id, message_id, key))

async def _delete_message_after_timeout(bot: Bot, chat_id: str, user_id: str, message_id: int):
    try:
        while user_id in bank_state and bank_state[user_id].get("step") == "amount":
            last = bank_state[user_id].get("last_interaction", 0)
            elapsed = asyncio.get_event_loop().time() - last
            if elapsed >= 60:
                try:
                    await bot.delete_message(chat_id, message_id)
                except Exception:
                    pass
                bank_state.pop(user_id, None)
                return
            await asyncio.sleep(max(1, 60 - elapsed))
    except Exception as e:
        logger.error(f"Ошибка таймера удаления банка: {e}")
        bank_state.pop(user_id, None)

# ================== ФОНОВАЯ ЗАДАЧА ==================
async def bank_task(bot: Bot):
    """
    Периодически проверяет истечение сроков депозитов/кредитов.
    Депозит: выплата (amount * (1 + rate%)) пользователю с банка.
    Кредит: списание (amount * (1 + rate%)) с пользователя в банк (может уйти в минус).
    Округление до 0.1. Сообщения в чат при закрытии.
    """
    while True:
        try:
            bank = _load_bank()
            chatcoin = await load_chatcoin()
            now = _now_kyiv()

            for chat_id, data in list(bank.items()):
                if not isinstance(data, dict):
                    continue
                _ensure_chat(bank, chat_id)

                # Депозиты
                new_deposits: Dict[str, Any] = {}
                for uid, items in bank[chat_id].get("deposits", {}).items():
                    remaining = []
                    for d in items:
                        end = _parse_iso(d["end"])
                        if now >= end:
                            base = _round01(d["amount"])
                            payout = _round01(base * (1 + d["rate"] / 100.0))

                            # списываем из банка, начисляем пользователю
                            bank[chat_id]["bank_balance"] = _round01(bank[chat_id]["bank_balance"] - payout)
                            chatcoin.setdefault(chat_id, {}).setdefault(uid, {
                                "username": d.get("user", f"User_{uid}"),
                                "telegram_username": d.get("tusername", "none"),
                                "balance": 0.0,
                                "daily_earned": 0.0,
                                "last_reset": now.date().isoformat(),
                                "rank": None,
                                "businesses": {},
                                "empire_name": None
                            })
                            chatcoin[chat_id][uid]["balance"] = _round01(chatcoin[chat_id][uid]["balance"] + payout)

                            # уведомление
                            who = _fmt_user(d.get("tusername", "none"), d.get("user", ""))
                            try:
                                await bot.send_message(
                                    int(chat_id),
                                    f"✅ {who}, вам возвращён депозит: <b>{payout:.1f}</b> рубикойн "
                                    f"(вклад <b>{base:.1f}</b> + процент <b>{_round01(payout - base):.1f}</b>).",
                                    parse_mode="HTML"
                                )
                            except Exception as e:
                                logger.error(f"Ошибка уведомления по депозиту в чате {chat_id}: {e}")
                        else:
                            remaining.append(d)
                    if remaining:
                        new_deposits[uid] = remaining
                bank[chat_id]["deposits"] = new_deposits

                # Кредиты
                new_loans: Dict[str, Any] = {}
                for uid, items in bank[chat_id].get("loans", {}).items():
                    remaining = []
                    for l in items:
                        end = _parse_iso(l["end"])
                        if now >= end:
                            base = _round01(l["amount"])
                            repay = _round01(base * (1 + l["rate"] / 100.0))

                            # списываем у пользователя (можно в минус), кладём в банк
                            chatcoin.setdefault(chat_id, {}).setdefault(uid, {
                                "username": l.get("user", f"User_{uid}"),
                                "telegram_username": l.get("tusername", "none"),
                                "balance": 0.0,
                                "daily_earned": 0.0,
                                "last_reset": now.date().isoformat(),
                                "rank": None,
                                "businesses": {},
                                "empire_name": None
                            })
                            chatcoin[chat_id][uid]["balance"] = _round01(chatcoin[chat_id][uid]["balance"] - repay)
                            bank[chat_id]["bank_balance"] = _round01(bank[chat_id]["bank_balance"] + repay)

                            # уведомление
                            who = _fmt_user(l.get("tusername", "none"), l.get("user", ""))
                            try:
                                await bot.send_message(
                                    int(chat_id),
                                    f"⚠️ {who}, списан кредит: <b>{repay:.1f}</b> рубикойн "
                                    f"(сумма <b>{base:.1f}</b> + процент <b>{_round01(repay - base):.1f}</b>).",
                                    parse_mode="HTML"
                                )
                            except Exception as e:
                                logger.error(f"Ошибка уведомления по кредиту в чате {chat_id}: {e}")
                        else:
                            remaining.append(l)
                    if remaining:
                        new_loans[uid] = remaining
                bank[chat_id]["loans"] = new_loans

            # Сохраняем, если были изменения
            _save_bank(bank)
            await save_chatcoin(chatcoin)

        except Exception as e:
            logger.error(f"Критическая ошибка в bank_task: {e}")

        # Периодичность проверки (каждые 60 сек)
        await asyncio.sleep(60)
