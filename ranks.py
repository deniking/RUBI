import json
import logging
import asyncio
from aiogram import Bot, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from miner import load_chatcoin
from utils import keyboard_tasks, delete_keyboard_after_timeout  # Импортируем из utils.py

# Настройка логирования
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# Кэшируем ranks.json
ranks_data = {}

def load_ranks():
    """Загружаем ranks.json в память"""
    global ranks_data
    try:
        with open("C:/RUBI/ranks.json", "r", encoding="utf-8") as f:
            ranks_data = json.load(f)
        logger.info("ranks.json успешно загружен (v20250731_fix10)")
    except Exception as e:
        logger.error(f"Ошибка загрузки ranks.json: {e}")
        ranks_data = {}

# Загружаем данные при старте
load_ranks()

async def show_ranks(bot: Bot, callback_query: types.CallbackQuery, user_id: str, page: int):
    """Отображает таблицу рангов с пагинацией"""
    try:
        chat_id = str(callback_query.message.chat.id)
        username = callback_query.from_user.first_name or callback_query.from_user.username or f"User_{user_id}"
        logger.info(f"Пользователь {user_id} ({username}) запрашивает таблицу рангов, страница {page+1} (v20250731_fix10)")

        # Формируем список рангов
        rank_list = list(ranks_data.items())
        total_ranks = len(rank_list)
        ranks_per_page = 5  # Показываем 5 рангов на страницу
        total_pages = (total_ranks + ranks_per_page - 1) // ranks_per_page
        page = max(0, min(page, total_pages - 1))  # Ограничиваем страницу
        start_idx = page * ranks_per_page
        end_idx = min(start_idx + ranks_per_page, total_ranks)
        page_ranks = rank_list[start_idx:end_idx]

        # Получаем данные пользователя
        chatcoin = await load_chatcoin()
        current_rank = chatcoin.get(chat_id, {}).get(user_id, {}).get("rank", None)
        balance = chatcoin.get(chat_id, {}).get(user_id, {}).get("balance", 0.0)

        # Формируем текст сообщения
        message_text = f"<b>Таблица рангов 📊</b> (стр. {page + 1}/{total_pages})\n"
        message_text += f"Твой ранг: <b>{current_rank if current_rank else 'Нет ранга'}</b>\n"
        message_text += f"Баланс: <b>{balance:.1f} 💰</b>\n\n"
        for rank_name, data in page_ranks:
            status = "✅ Текущий" if rank_name == current_rank else ""
            message_text += f"{data['emoji']} <b>{rank_name}</b>: {data['cost']} рубикойн {status}\n"

        # Создаём клавиатуру пагинации
        keyboard = InlineKeyboardMarkup(row_width=2)
        nav_buttons = []
        if page > 0:
            nav_buttons.append(InlineKeyboardButton(text="⬅ Назад", callback_data=f"empire_ranks_{user_id}_{page-1}"))
        if page < total_pages - 1:
            nav_buttons.append(InlineKeyboardButton(text="Далее ➡", callback_data=f"empire_ranks_{user_id}_{page+1}"))
        if nav_buttons:
            keyboard.row(*nav_buttons)

        # Обновляем сообщение
        try:
            await bot.edit_message_text(
                message_text,
                chat_id=chat_id,
                message_id=callback_query.message.message_id,
                reply_markup=keyboard,
                parse_mode="HTML"
            )
            logger.info(f"Пользователь {user_id} ({username}) открыл таблицу рангов, страница {page+1} в чате {chat_id}")
        except Exception as e:
            logger.error(f"Ошибка редактирования сообщения в show_ranks для {user_id} в чате {chat_id}: {e}")
            await bot.delete_message(chat_id, callback_query.message.message_id)
            sent_message = await bot.send_message(chat_id, message_text, reply_markup=keyboard, parse_mode="HTML")
            message_id = sent_message.message_id
        else:
            message_id = callback_query.message.message_id

        # Планируем удаление клавиатуры через 60 секунд
        key = (chat_id, user_id, message_id)
        if key in keyboard_tasks:
            try:
                keyboard_tasks[key].cancel()
                logger.info(f"Предыдущая задача удаления клавиатуры отменена для ключа {key}")
            except Exception as e:
                logger.error(f"Ошибка отмены предыдущей задачи для ключа {key}: {e}")
        keyboard_tasks[key] = asyncio.create_task(delete_keyboard_after_timeout(bot, chat_id, message_id, key))
        logger.info(f"Создана задача удаления клавиатуры для ключа {key}")

        return message_id

    except Exception as e:
        logger.error(f"Ошибка в show_ranks для {user_id} в чате {chat_id}: {e}")
        await callback_query.answer("Ошибка при отображении таблицы рангов! 😢", show_alert=True)
        return None