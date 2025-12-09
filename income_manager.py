import json
import logging
import asyncio
from datetime import datetime, timedelta
import pytz
from aiogram import Bot
from miner import load_chatcoin, save_chatcoin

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
        logger.info("businesses.json успешно загружен для управления доходами (v20250808_username_notify)")
    except Exception as e:
        logger.error(f"Ошибка загрузки businesses.json: {e}")
        businesses_data = {}

# Загружаем данные при старте
load_businesses()

async def calculate_income(bot: Bot, chatcoin, chat_id, user_id, user_data, now, kyiv_tz, username, telegram_username):
    """Расчёт общего дохода от всех бизнесов (каждые 24 часа)"""
    businesses = user_data.get("businesses", {})
    if not businesses:
        logger.debug(f"Нет бизнесов для пользователя {user_id} ({username}) в чате {chat_id}")
        return

    last_income = user_data.get("last_income_time")
    if not last_income:
        last_income_time = datetime.fromisoformat(user_data["last_business_purchase"]).astimezone(kyiv_tz) if user_data.get("last_business_purchase") else now
        chatcoin[chat_id][user_id]["last_income_time"] = last_income_time.isoformat()
        await save_chatcoin(chatcoin)
        logger.info(f"Установлено начальное время проверки доходов для {user_id} ({username}) в чате {chat_id}: {last_income_time}")
        return

    last_income_time = datetime.fromisoformat(last_income).astimezone(kyiv_tz)
    time_diff = now - last_income_time
    logger.debug(f"Проверка дохода для {user_id} ({username}, @{telegram_username}) в чате {chat_id}: time_diff={time_diff}, last_income_time={last_income_time}")

    if time_diff >= timedelta(hours=24):
        total_income = 0.0
        for business_name, levels in businesses.items():
            business_data = businesses_data.get(business_name, {})
            for level in business_data.get('levels', []):
                if level['name'] in levels:
                    total_income += level['income']

        if total_income > 0:
            chatcoin[chat_id][user_id]["balance"] = round(chatcoin[chat_id][user_id]["balance"] + total_income, 2)

            # Формируем ссылку с упоминанием, если возможно
            if telegram_username and telegram_username.lower() != "none":
                mention = f'<a href="https://t.me/{telegram_username}">{username}</a>'
            else:
                mention = f"<b>{username}</b>"

            try:
                await bot.send_message(
                    chat_id,
                    f"\U0001F4E2 {mention}, твой бизнес принёс доход <b>{total_income:.1f}</b> рубикойн за последние 24 часа!\n"
                    f"Твой баланс: <b>{chatcoin[chat_id][user_id]['balance']:.1f}</b> \U0001F4B0",
                    parse_mode="HTML"
                )
                logger.info(f"Начислен доход {total_income:.1f} рубикойн для {user_id} ({mention}) в чате {chat_id}")
            except Exception as e:
                logger.error(f"Ошибка отправки сообщения о доходе для {user_id} ({mention}) в чате {chat_id}: {e}")
        else:
            logger.debug(f"Доход для {user_id} ({username}) в чате {chat_id} равен 0, сообщение не отправлено")

        # Обновляем время последнего начисления
        chatcoin[chat_id][user_id]["last_income_time"] = (last_income_time + timedelta(hours=24)).isoformat()
        await save_chatcoin(chatcoin)
    else:
        logger.debug(f"Доход для {user_id} ({username}) в чате {chat_id} ещё не готов: time_diff={time_diff} < 24 часа")


async def income_task(bot: Bot):
    """Фоновая задача для управления доходами"""
    try:
        kyiv_tz = pytz.timezone('Europe/Kyiv')
        while True:
            logger.info("Запуск проверки доходов от бизнесов")
            chatcoin = await load_chatcoin()
            now = datetime.now(kyiv_tz)
            logger.info(f"Текущее время для проверки доходов: {now.strftime('%Y-%m-%d %H:%M:%S %Z')}")
            for chat_id in chatcoin:
                for user_id, user_data in chatcoin[chat_id].items():
                    if user_id == "bank":
                        continue

                    # Принудительно обновляем username и telegram_username из Telegram
                    try:
                        member = await bot.get_chat_member(chat_id, int(user_id))
                        user_data["username"] = member.user.first_name or member.user.username or f"User_{user_id}"
                        user_data["telegram_username"] = member.user.username or "none"
                    except Exception as e:
                        logger.warning(f"Не удалось получить данные Telegram для {user_id} в чате {chat_id}: {e}")

                    username = user_data.get("username", f"User_{user_id}")
                    telegram_username = user_data.get("telegram_username", "none")
                    logger.debug(f"Проверка дохода для пользователя {user_id} ({username}, @{telegram_username}) в чате {chat_id}")
                    await calculate_income(bot, chatcoin, chat_id, user_id, user_data, now, kyiv_tz, username, telegram_username)
            await asyncio.sleep(3600)  # Проверка каждый час
    except Exception as e:
        logger.error(f"Критическая ошибка в income_task: {e}")
        await asyncio.sleep(60)  # Пауза перед перезапуском


if __name__ == "__main__":
    loop = asyncio.get_event_loop()
    loop.run_until_complete(income_task(None))
