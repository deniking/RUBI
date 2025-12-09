import asyncio
import logging
from aiogram import Bot

# Настройка логирования
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# Храним задачи удаления клавиатур
keyboard_tasks = {}

async def delete_keyboard_after_timeout(bot: Bot, chat_id: str, message_id: int, key: tuple):
    """Удаляет клавиатуру через 60 секунд, если нет взаимодействия"""
    try:
        logger.info(f"Запущен таймер удаления клавиатуры для ключа {key}")
        await asyncio.sleep(60)
        try:
            await bot.delete_message(chat_id, message_id)
            logger.info(f"Клавиатура удалена по таймауту в чате {chat_id}, message_id={message_id}")
        except Exception as e:
            logger.error(f"Не удалось удалить клавиатуру в чате {chat_id}, message_id={message_id}: {e}")
        if key in keyboard_tasks:
            del keyboard_tasks[key]
            logger.info(f"Задача удалена из keyboard_tasks для ключа {key}")
    except asyncio.CancelledError:
        logger.info(f"Задача удаления клавиатуры для ключа {key} была отменена")
        if key in keyboard_tasks:
            del keyboard_tasks[key]
            logger.info(f"Задача удалена из keyboard_tasks для ключа {key} после отмены")
    except Exception as e:
        logger.error(f"Критическая ошибка в delete_keyboard_after_timeout для ключа {key}: {e}")
        if key in keyboard_tasks:
            del keyboard_tasks[key]
            logger.info(f"Задача удалена из keyboard_tasks для ключа {key} из-за ошибки")

