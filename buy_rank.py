import json
import logging
import asyncio
from aiogram import Bot, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from miner import load_chatcoin, save_chatcoin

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
        logger.info("ranks.json успешно загружен для покупки рангов (v20250731_fix12)")
    except Exception as e:
        logger.error(f"Ошибка загрузки ranks.json: {e}")
        ranks_data = {}

# Загружаем данные при старте
load_ranks()

async def show_buy_ranks(bot: Bot, callback_query: types.CallbackQuery, user_id: str, page: int):
    """Отображает меню покупки рангов с пагинацией"""
    try:
        chat_id = str(callback_query.message.chat.id)
        username = callback_query.from_user.first_name or callback_query.from_user.username or f"User_{user_id}"
        logger.info(f"Пользователь {user_id} ({username}) запрашивает меню покупки рангов, страница {page+1} (v20250731_fix12)")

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
        current_rank = chatcoin.get(chat_id, {}).get(user_id, {}).get("rank", "Нет ранга")
        balance = chatcoin.get(chat_id, {}).get(user_id, {}).get("balance", 0.0)

        # Формируем текст сообщения
        message_text = f"<b>Покупка ранга 🏅</b> (стр. {page + 1}/{total_pages})\n"
        message_text += f"Твой ранг: <b>{current_rank}</b>\n"
        message_text += f"Баланс: <b>{balance:.1f} 💰</b>\n\n"
        for rank_name, data in page_ranks:
            status = "✅" if rank_name == current_rank else "❌"
            message_text += f"{data['emoji']} <b>{rank_name}</b>: {data['cost']} рубикойн {status}\n"

        # Создаём клавиатуру
        keyboard = InlineKeyboardMarkup(row_width=1)
        for rank_name, data in page_ranks:
            if balance >= data['cost'] and rank_name != current_rank:
                # Активная кнопка для доступных рангов
                keyboard.add(InlineKeyboardButton(
                    text=f"{data['emoji']} {rank_name}: {data['cost']} 💰 ❌",
                    callback_data=f"buy_rank_{user_id}_{rank_name}"
                ))
            else:
                # Неактивная кнопка (недостаточно денег или ранг уже куплен)
                status = "✅" if rank_name == current_rank else "❌"
                keyboard.add(InlineKeyboardButton(
                    text=f"{data['emoji']} {rank_name}: {data['cost']} 💰 {status}",
                    callback_data="inactive"
                ))

        # Добавляем кнопки пагинации
        nav_buttons = []
        if page > 0:
            nav_buttons.append(InlineKeyboardButton(text="⬅ Назад", callback_data=f"empire_buy_rank_{user_id}_{page-1}"))
        if page < total_pages - 1:
            nav_buttons.append(InlineKeyboardButton(text="Далее ➡", callback_data=f"empire_buy_rank_{user_id}_{page+1}"))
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
            logger.info(f"Пользователь {user_id} ({username}) открыл меню покупки рангов, страница {page+1} в чате {chat_id}")
        except Exception as e:
            logger.error(f"Ошибка редактирования сообщения в show_buy_ranks для {user_id} в чате {chat_id}: {e}")
            await bot.delete_message(chat_id, callback_query.message.message_id)
            sent_message = await bot.send_message(chat_id, message_text, reply_markup=keyboard, parse_mode="HTML")
            message_id = sent_message.message_id
        else:
            message_id = callback_query.message.message_id

        # Планируем удаление клавиатуры через 60 секунд
        from utils import keyboard_tasks, delete_keyboard_after_timeout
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
        logger.error(f"Ошибка в show_buy_ranks для {user_id} в чате {chat_id}: {e}")
        await callback_query.answer("Ошибка при отображении меню покупки рангов! 😢", show_alert=True)
        return None

async def process_buy_rank(bot: Bot, callback_query: types.CallbackQuery, user_id: str, rank_name: str):
    """Обработка покупки ранга"""
    try:
        chat_id = str(callback_query.message.chat.id)
        username = callback_query.from_user.first_name or callback_query.from_user.username or f"User_{user_id}"
        logger.info(f"Пользователь {user_id} ({username}) пытается купить ранг {rank_name} в чате {chat_id} (v20250731_fix12)")

        # Загружаем данные
        chatcoin = await load_chatcoin()
        balance = chatcoin.get(chat_id, {}).get(user_id, {}).get("balance", 0.0)
        current_rank = chatcoin.get(chat_id, {}).get(user_id, {}).get("rank", None)
        rank_cost = ranks_data.get(rank_name, {}).get("cost", float('inf'))

        # Проверяем, можно ли купить ранг
        if rank_name == current_rank:
            await callback_query.answer("Этот ранг уже у тебя! 😎", show_alert=True)
            return
        if balance < rank_cost:
            await callback_query.answer(f"Недостаточно рубикойнов! Нужно {rank_cost} 💰, у тебя {balance:.1f} 💰", show_alert=True)
            return

        # Списываем деньги и обновляем ранг
        chatcoin[chat_id][user_id]["balance"] -= rank_cost
        chatcoin[chat_id][user_id]["rank"] = rank_name
        await save_chatcoin(chatcoin)

        # Добавляем деньги в банк
        try:
            with open("C:/RUBI/bank.json", "r", encoding="utf-8") as f:
                bank_data = json.load(f)
            bank_data.setdefault(chat_id, {"bank_balance": 0.0})
            bank_data[chat_id]["bank_balance"] += rank_cost
            with open("C:/RUBI/bank.json", "w", encoding="utf-8") as f:
                json.dump(bank_data, f, ensure_ascii=False, indent=4)
            logger.info(f"Добавлено {rank_cost} рубикойн в банк чата {chat_id}, новый баланс: {bank_data[chat_id]['bank_balance']}")
        except Exception as e:
            logger.error(f"Ошибка обновления bank.json для чата {chat_id}: {e}")
            await callback_query.answer("Ошибка при добавлении в банк! 😢", show_alert=True)
            return

        # Удаляем клавиатуру
        try:
            await callback_query.message.delete()
            logger.info(f"Клавиатура удалена после покупки ранга {rank_name} для {user_id} в чате {chat_id}")
        except Exception as e:
            logger.error(f"Ошибка удаления клавиатуры в process_buy_rank для {user_id} в чате {chat_id}: {e}")

        # Отправляем сообщение об успешной покупке
        await bot.send_message(
            chat_id,
            f"{username}, ты успешно купил ранг <b>{rank_name}</b> за {rank_cost} рубикойн! 🏅",
            parse_mode="HTML"
        )
        logger.info(f"Пользователь {user_id} ({username}) купил ранг {rank_name} за {rank_cost} рубикойн в чате {chat_id}")

        await callback_query.answer()

    except Exception as e:
        logger.error(f"Ошибка в process_buy_rank для {user_id} в чате {chat_id}: {e}")
        await callback_query.answer("Ошибка при покупке ранга! 😢", show_alert=True)