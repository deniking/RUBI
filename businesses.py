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

# Кэшируем businesses.json
businesses_data = {}

def load_businesses():
    """Загружаем businesses.json в память"""
    global businesses_data
    try:
        with open("C:/RUBI/businesses.json", "r", encoding="utf-8") as f:
            businesses_data = json.load(f)
        logger.info("businesses.json успешно загружен (v20250731_fix11)")
    except Exception as e:
        logger.error(f"Ошибка загрузки businesses.json: {e}")
        businesses_data = {}

# Загружаем данные при старте
load_businesses()

async def show_businesses(bot: Bot, callback_query: types.CallbackQuery, user_id: str, page: int):
    """Отображает таблицу бизнеса с пагинацией"""
    try:
        chat_id = str(callback_query.message.chat.id)
        username = callback_query.from_user.first_name or callback_query.from_user.username or f"User_{user_id}"
        logger.info(f"Пользователь {user_id} ({username}) запрашивает таблицу бизнеса, страница {page+1} (v20250731_fix11)")

        # Формируем список бизнесов
        business_list = list(businesses_data.items())
        total_businesses = len(business_list)
        businesses_per_page = 2  # Показываем 2 бизнеса на страницу
        total_pages = (total_businesses + businesses_per_page - 1) // businesses_per_page
        page = max(0, min(page, total_pages - 1))  # Ограничиваем страницу
        start_idx = page * businesses_per_page
        end_idx = min(start_idx + businesses_per_page, total_businesses)
        page_businesses = business_list[start_idx:end_idx]

        # Получаем данные пользователя
        chatcoin = await load_chatcoin()
        current_rank = chatcoin.get(chat_id, {}).get(user_id, {}).get("rank", "Нет ранга")
        balance = chatcoin.get(chat_id, {}).get(user_id, {}).get("balance", 0.0)
        owned_businesses = chatcoin.get(chat_id, {}).get(user_id, {}).get("businesses", {})

        # Формируем текст сообщения
        message_text = f"<b>Таблица бизнеса 📈</b> (стр. {page + 1}/{total_pages})\n"
        message_text += f"Твой ранг: <b>{current_rank}</b>\nБаланс: <b>{balance:.1f} 💰</b>\n\n"
        for business_name, data in page_businesses:
            message_text += f"🏪 <b>{business_name}</b> (Ранг: {data['rank']})\n"
            for level in data['levels']:
                owned_levels = owned_businesses.get(business_name, [])
                owned = "✅ Куплено" if level['name'] in owned_levels else ""
                message_text += (
                    f"  - <i><u>{level['name']}</u></i> {owned}\n"
                    f"    💰 <b>Стоимость</b>: {level['cost']} рубикойн\n"
                    f"    📈 <b>Доход</b>: {level['income']:.1f} рубикойн/день\n"
                    f"    ⚠ <b>Убыток</b>: {level['loss_amount']} рубикойн (шанс {level['loss_chance']*100:.0f}% в неделю)\n"
                    f"\n"  # Пустая строка между уровнями
                )
            message_text += "\n"  # Пустая строка между бизнесами

        # Создаём клавиатуру пагинации
        keyboard = InlineKeyboardMarkup(row_width=2)
        nav_buttons = []
        if page > 0:
            nav_buttons.append(InlineKeyboardButton(text="⬅ Назад", callback_data=f"empire_businesses_{user_id}_{page-1}"))
        if page < total_pages - 1:
            nav_buttons.append(InlineKeyboardButton(text="Далее ➡", callback_data=f"empire_businesses_{user_id}_{page+1}"))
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
            logger.info(f"Пользователь {user_id} ({username}) открыл таблицу бизнеса, страница {page+1} в чате {chat_id}")
        except Exception as e:
            logger.error(f"Ошибка редактирования сообщения в show_businesses для {user_id} в чате {chat_id}: {e}")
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
        logger.error(f"Ошибка в show_businesses для {user_id} в чате {chat_id}: {e}")
        await callback_query.answer("Ошибка при отображении таблицы бизнеса! 😢", show_alert=True)
        return None