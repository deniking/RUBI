# empire.py
import asyncio
from aiogram import Bot, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from miner import load_chatcoin
from transfer import transfer_state
from ranks import show_ranks
from businesses import show_businesses
from buy_business import show_buy_businesses
from utils import keyboard_tasks, delete_keyboard_after_timeout
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

async def handle_empire(bot: Bot, message: types.Message):
    """Обработка команды /empire или ИМПЕРИЯ"""
    try:
        chat_id = str(message.chat.id)
        user_id = str(message.from_user.id)
        username = message.from_user.first_name or message.from_user.username or f"User_{user_id}"

        if user_id == str(bot.id):
            return

        chatcoin = await load_chatcoin()
        user_data = chatcoin.get(chat_id, {}).get(user_id, {}) or {}
        empire_name = (user_data.get("empire_name") or "").strip()
        rank = user_data.get("rank")
        businesses = user_data.get("businesses", {})

        keyboard = InlineKeyboardMarkup(row_width=2)
        keyboard.add(
            InlineKeyboardButton(text="Баланс 💰", callback_data=f"empire_balance_{user_id}"),
            InlineKeyboardButton(text="Отправить коины 💸", callback_data=f"empire_transfer_{user_id}")
        )
        keyboard.add(
            InlineKeyboardButton(text="Купить ранг 🏅", callback_data=f"empire_buy_rank_{user_id}"),
            InlineKeyboardButton(text="Купить бизнес 🏪", callback_data=f"empire_buy_business_{user_id}")
        )
        keyboard.add(
            InlineKeyboardButton(text="Таблица рангов 📊", callback_data=f"empire_ranks_{user_id}_0"),
            InlineKeyboardButton(text="Таблица бизнеса 📈", callback_data=f"empire_businesses_{user_id}_0")
        )
        keyboard.add(
            InlineKeyboardButton(text="Банк 🏦", callback_data=f"empire_bank_{user_id}"),
            InlineKeyboardButton("Биржа 💠", callback_data=f"empire_exchange_{user_id}")
        )
        keyboard.add(
            InlineKeyboardButton(text="Лотерея 🎟️", callback_data=f"empire_lottery_{user_id}"),
            #InlineKeyboardButton(text="Казино 🎰", callback_data=f"empire_casino_{user_id}")
        )

        # Показываем «Задать имя…» только если имени НЕТ
        if not empire_name:
            keyboard.add(
                InlineKeyboardButton(text="Задать имя империи 🏰", callback_data=f"empire_set_name_{user_id}")
            )

        # Рейтинг империй
        keyboard.add(InlineKeyboardButton("Рейтинг империй 🏆", callback_data="empire_ranking_page_0"))

        if not empire_name:
            message_text = "Добро пожаловать в твою империю! 🏰 Укажи имя империи через кнопку:"
        else:
            message_text = f"Добро пожаловать в империю <b>{empire_name}</b>! 🏰\n\n"
            if not rank and not businesses:
                message_text += "У тебя пока нет ранга и бизнесов. Начни строить свою империю! 😎"
            else:
                message_text += f"Твой ранг: {rank if rank else 'Нет ранга'}\n"
                if businesses:
                    message_text += "Твои бизнесы:\n" + "\n".join(
                        f"- {business} ({len(levels)}ур)" for business, levels in businesses.items()
                    )
                else:
                    message_text += "Твои бизнесы: Нет бизнесов"
            message_text += "\n\nВыбери действие:"

        sent_message = await message.reply(message_text, reply_markup=keyboard, parse_mode="HTML")

        key = (chat_id, user_id, sent_message.message_id)
        if key in keyboard_tasks:
            try:
                keyboard_tasks[key].cancel()
            except Exception:
                pass
        keyboard_tasks[key] = asyncio.create_task(
            delete_keyboard_after_timeout(bot, chat_id, sent_message.message_id, key)
        )

    except Exception as e:
        logger.error(f"Ошибка в handle_empire для {user_id} в чате {chat_id}: {e}")
        await message.reply("Ошибка при открытии меню Империи! 😢", parse_mode="HTML")

async def handle_balance_callback(bot: Bot, callback_query: types.CallbackQuery, user_id: str):
    try:
        chat_id = str(callback_query.message.chat.id)
        target_user_id = user_id
        username = callback_query.from_user.first_name or callback_query.from_user.username or f"User_{user_id}"

        if str(callback_query.from_user.id) != target_user_id:
            await callback_query.answer("Это не твоя клавиатура! 😠", show_alert=True)
            return

        chatcoin = await load_chatcoin()
        balance = chatcoin.get(chat_id, {}).get(target_user_id, {}).get("balance", 0.0)

        try:
            await callback_query.message.delete()
        except Exception:
            pass

        await bot.send_message(chat_id, f"{username}, твой баланс: {balance:.1f} рубикойн 💰", parse_mode="HTML")
        await callback_query.answer()

    except Exception as e:
        logger.error(f"Ошибка в handle_balance_callback для {user_id} в чате {chat_id}: {e}")
        await callback_query.answer("Ошибка при проверке баланса! 😢", show_alert=True)

async def handle_transfer_callback(bot: Bot, callback_query: types.CallbackQuery, user_id: str):
    try:
        chat_id = str(callback_query.message.chat.id)
        target_user_id = user_id
        username = callback_query.from_user.first_name or callback_query.from_user.username or f"User_{user_id}"

        if str(callback_query.from_user.id) != target_user_id:
            await callback_query.answer("Это не твоя клавиатура! 😠", show_alert=True)
            return

        try:
            await callback_query.message.delete()
        except Exception:
            pass

        # Проверяем баланс
        from miner import load_chatcoin
        chatcoin = await load_chatcoin()
        balance = chatcoin.get(chat_id, {}).get(target_user_id, {}).get("balance", 0.0)
        if balance < 0.1:
            await bot.send_message(chat_id, f"{username}, твой баланс ({balance:.1f} 💰) слишком мал для перевода! 😢", parse_mode="HTML")
            await callback_query.answer()
            return

        transfer_state[target_user_id] = {"chat_id": chat_id, "username": username, "step": "amount"}

        await bot.send_message(
            chat_id,
            (f"{username}, ты хочешь отправить рубикойны со своего баланса ({balance:.1f} 💰).\n"
             "Введи сумму для перевода (от 0.1, кратно 0.1, например, 0.3 или 1.0):"),
            parse_mode="HTML"
        )
        await callback_query.answer()

    except Exception as e:
        logger.error(f"Ошибка в handle_transfer_callback для {user_id} в чате {chat_id}: {e}")
        await callback_query.answer("Ошибка при попытке перевода! 😢", show_alert=True)
