import asyncio
import html
import logging
import re
from aiogram import Bot, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from miner import load_chatcoin, save_chatcoin

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# состояние перевода:
# transfer_state[user_id] = {
#   "chat_id": str,
#   "username": str,
#   "step": "amount" | "select_user",
#   "amount": float,
#   "last_interaction": float,
#   "message_id": int
# }
transfer_state = {}


async def handle_transfer(bot: Bot, message: types.Message):
    """Старт команды /send или кнопки из Империи — спрашиваем сумму перевода."""
    try:
        chat_id = str(message.chat.id)
        user_id = str(message.from_user.id)
        username = message.from_user.first_name or message.from_user.username or f"User_{user_id}"

        chatcoin = await load_chatcoin()
        balance = chatcoin.get(chat_id, {}).get(user_id, {}).get("balance", 0.0)
        if balance < 0.1:
            await message.reply(
                f"{html.escape(username)}, твой баланс ({balance:.1f} 💰) слишком мал для перевода! 😢"
            )
            return

        transfer_state[user_id] = {"chat_id": chat_id, "username": username, "step": "amount"}

        await message.reply(
            f"{html.escape(username)}, ты хочешь отправить рубикойны со своего баланса ({balance:.1f} 💰).\n"
            "Введи сумму для перевода (от 0.1, кратно 0.1, например, 0.3 или 1.0):"
        )
    except Exception as e:
        logger.error(f"Ошибка в handle_transfer: {e}")
        await message.reply("Ошибка при попытке перевода! 😢")


async def process_transfer_amount(bot: Bot, message: types.Message):
    """
    Шаг 2: пользователь вводит сумму.
    После этого показываем клавиатуру с участниками и кнопкой «Отправить всем по X».
    """
    try:
        user_id = str(message.from_user.id)
        chat_id = str(message.chat.id)
        username = message.from_user.first_name or message.from_user.username or f"User_{user_id}"

        if user_id not in transfer_state or transfer_state[user_id]["step"] != "amount":
            return False  # это не про перевод

        amount_text = message.text.strip().replace(",", ".")
        # Принимаем формат типа "0.3" или "1.0"
        if not re.match(r"^\d*\.\d$", amount_text):
            await message.reply("Формат должен быть вроде 0.3 или 1.0 (от 0.1, кратно 0.1)!")
            return True

        amount = float(amount_text)
        if amount < 0.1 or (amount * 10) % 1 != 0:
            await message.reply("Сумма должна быть от 0.1 и кратна 0.1!")
            return True

        chatcoin = await load_chatcoin()
        balance = chatcoin.get(chat_id, {}).get(user_id, {}).get("balance", 0.0)
        if amount > balance:
            await message.reply(
                f"{html.escape(username)}, у тебя недостаточно рубикойнов! Баланс: {balance:.1f} 💰"
            )
            return True

        transfer_state[user_id].update({
            "amount": amount,
            "step": "select_user",
            "last_interaction": asyncio.get_event_loop().time()
        })

        keyboard = await create_transfer_keyboard(chat_id, 0, amount)
        sent = await message.reply(
            f"{html.escape(username)}, выбери, кому отправить {amount:.1f} рубикойнов:",
            reply_markup=keyboard
        )
        transfer_state[user_id]["message_id"] = sent.message_id
        asyncio.create_task(delete_message_after_timeout(bot, chat_id, user_id, sent.message_id))
        return True
    except Exception as e:
        logger.error(f"Ошибка в process_transfer_amount: {e}")
        await message.reply("Ошибка при обработке суммы перевода! 😢")
        return True


async def create_transfer_keyboard(chat_id: str, page: int, amount: float) -> InlineKeyboardMarkup:
    """
    Клавиатура выбора получателя:
    - по 5 пользователей на страницу
    - навигация по страницам
    - внизу ВСЕГДА кнопка «Отправить всем по X рубикойнов»
    """
    try:
        chatcoin = await load_chatcoin()
        users = chatcoin.get(chat_id, {})
        user_list = [
            (uid, d.get("username", f"User_{uid}"), d.get("telegram_username", ""), d.get("balance", 0.0))
            for uid, d in users.items() if d.get("telegram_username") != "GroupAnonymousBot"
        ]
        # сортируем по балансу (как и было)
        user_list.sort(key=lambda x: x[3], reverse=True)

        start = page * 5
        keyboard = InlineKeyboardMarkup(row_width=1)

        # пользователи страничкой
        for uid, uname, _, bal in user_list[start:start + 5]:
            keyboard.add(
                InlineKeyboardButton(
                    f"{uname} ({bal:.1f} 💰)",
                    callback_data=f"transfer_user_{uid}_{page}"
                )
            )

        # навигация
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton("⬅ Назад", callback_data=f"transfer_page_{page-1}"))
        if start + 5 < len(user_list):
            nav.append(InlineKeyboardButton("Далее ➡", callback_data=f"transfer_page_{page+1}"))
        if nav:
            keyboard.row(*nav)

        # кнопка "Отправить всем" — всегда в самом низу, сумма = введённой
        keyboard.add(
            InlineKeyboardButton(
                f"Отправить всем по {amount:.1f} рубикойнов 🌟",
                callback_data=f"transfer_all_{page}"
            )
        )

        return keyboard
    except Exception as e:
        logger.error(f"Ошибка в create_transfer_keyboard: {e}")
        return InlineKeyboardMarkup()


async def delete_message_after_timeout(bot: Bot, chat_id: str, user_id: str, message_id: int):
    """Удаляем клавиатуру/сообщение, если пользователь минуту ничего не нажимает."""
    try:
        while user_id in transfer_state and transfer_state[user_id]["step"] == "select_user":
            last = transfer_state[user_id].get("last_interaction", 0)
            if asyncio.get_event_loop().time() - last >= 60:
                await bot.delete_message(chat_id, message_id)
                del transfer_state[user_id]
                return
            await asyncio.sleep(60)
    except Exception:
        transfer_state.pop(user_id, None)


async def transfer_coins(chat_id: str, from_uid: str, to_uid: str, amount: float) -> tuple[bool, str]:
    """Обычный перевод от одного к одному (как было)."""
    try:
        chatcoin = await load_chatcoin()
        if chat_id not in chatcoin or from_uid not in chatcoin[chat_id] or to_uid not in chatcoin[chat_id]:
            return False, "Ошибка: участник не найден!"
        if from_uid == to_uid:
            return False, "Нельзя перевести себе!"

        sender = chatcoin[chat_id][from_uid]
        receiver = chatcoin[chat_id][to_uid]

        if receiver.get("telegram_username") == "GroupAnonymousBot":
            return False, "Нельзя перевести боту!"

        if sender["balance"] < amount:
            return False, f"Недостаточно средств. Баланс: {sender['balance']:.1f} 💰"

        sender["balance"] = round(sender["balance"] - amount, 1)
        receiver["balance"] = round(receiver["balance"] + amount, 1)
        await save_chatcoin(chatcoin)

        return True, (
            f"Ты отправил {amount:.1f} рубикойнов пользователю {html.escape(receiver['username'])}"
            f" (@{receiver['telegram_username']})! Твой баланс: {sender['balance']:.1f} 💰"
        )
    except Exception as e:
        logger.error(f"Ошибка в transfer_coins: {e}")
        return False, "Ошибка при переводе!"


async def transfer_to_all(chat_id: str, from_uid: str, amount: float) -> tuple[bool, str]:
    """
    Отправить указанную сумму всем участникам игры в этом чате.
    Сумма одинакова для каждого, берётся из введённого значения.
    """
    try:
        chatcoin = await load_chatcoin()
        if chat_id not in chatcoin or from_uid not in chatcoin[chat_id]:
            return False, "Ошибка: отправитель не найден!"

        users = chatcoin[chat_id]
        # получатели: все, кроме отправителя и GroupAnonymousBot
        receivers = [
            uid for uid, d in users.items()
            if uid != from_uid and d.get("telegram_username") != "GroupAnonymousBot"
        ]

        if not receivers:
            return False, "В этом чате нет других участников для перевода!"

        sender = users[from_uid]
        total_needed = round(amount * len(receivers), 1)

        if sender["balance"] < total_needed:
            return False, (
                f"Недостаточно средств для отправки всем.\n"
                f"Нужно: {total_needed:.1f} рубикойнов, твой баланс: {sender['balance']:.1f} 💰"
            )

        # списываем с отправителя общую сумму
        sender["balance"] = round(sender["balance"] - total_needed, 1)

        # начисляем каждому получателю
        for uid in receivers:
            users[uid]["balance"] = round(users[uid].get("balance", 0.0) + amount, 1)

        await save_chatcoin(chatcoin)

        return True, (
            f"Ты отправил по {amount:.1f} рубикойнов каждому из {len(receivers)} участников! 🌟\n"
            f"Общая сумма: {total_needed:.1f} рубикойнов.\n"
            f"Твой новый баланс: {sender['balance']:.1f} 💰"
        )
    except Exception as e:
        logger.error(f"Ошибка в transfer_to_all: {e}")
        return False, "Ошибка при групповом переводе!"


async def process_transfer_callback(bot: Bot, callback_query: types.CallbackQuery):
    """
    Обработка нажатий на кнопки:
    - transfer_user_<uid>_<page> — обычный перевод одному
    - transfer_page_<page>       — перелистывание списка пользователей
    - transfer_all_<page>        — массовый перевод всем участникам
    """
    try:
        chat_id = str(callback_query.message.chat.id)
        user_id = str(callback_query.from_user.id)
        data = callback_query.data

        if user_id not in transfer_state or transfer_state[user_id]["step"] != "select_user":
            await callback_query.answer("Сначала начни перевод командой /send или через Империю!", show_alert=True)
            return

        transfer_state[user_id]["last_interaction"] = asyncio.get_event_loop().time()
        amount = transfer_state[user_id]["amount"]

        # ==== перевод конкретному пользователю ====
        if data.startswith("transfer_user_"):
            _, _, to_uid, _ = data.split("_", 3)
            success, msg = await transfer_coins(chat_id, user_id, to_uid, amount)
            await bot.delete_message(chat_id, callback_query.message.message_id)
            await bot.send_message(chat_id, html.escape(msg), parse_mode="HTML")
            transfer_state.pop(user_id, None)
            await callback_query.answer(
                "Перевод завершен!" if success else "Ошибка перевода",
                show_alert=not success
            )

        # ==== перелистывание списка участников ====
        elif data.startswith("transfer_page_"):
            _, _, page = data.split("_")
            keyboard = await create_transfer_keyboard(chat_id, int(page), amount)
            await bot.edit_message_reply_markup(
                chat_id,
                callback_query.message.message_id,
                reply_markup=keyboard
            )
            await callback_query.answer()

        # ==== массовый перевод всем ====
        elif data.startswith("transfer_all_"):
            success, msg = await transfer_to_all(chat_id, user_id, amount)
            await bot.delete_message(chat_id, callback_query.message.message_id)
            await bot.send_message(chat_id, html.escape(msg), parse_mode="HTML")
            transfer_state.pop(user_id, None)
            await callback_query.answer(
                "Перевод завершен!" if success else "Ошибка перевода",
                show_alert=not success
            )

    except Exception as e:
        logger.error(f"Ошибка в process_transfer_callback: {e}")
        try:
            await bot.delete_message(chat_id, callback_query.message.message_id)
        except Exception:
            pass
        await bot.send_message(chat_id, "Ошибка при обработке перевода! 😢", parse_mode="HTML")
        transfer_state.pop(user_id, None)
        await callback_query.answer("Ошибка при обработке перевода!", show_alert=True)
