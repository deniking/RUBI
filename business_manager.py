import json
import logging
import asyncio
import random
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
        logger.info("businesses.json успешно загружен для управления бизнесами (v20250731_fix14)")
    except Exception as e:
        logger.error(f"Ошибка загрузки businesses.json: {e}")
        businesses_data = {}

# Загружаем данные при старте
load_businesses()

async def business_task(bot: Bot):
    """Фоновая задача для начисления доходов и убытков от бизнесов"""
    try:
        kyiv_tz = pytz.timezone('Europe/Kyiv')
        while True:
            logger.info("Запуск проверки доходов и убытков от бизнесов")
            chatcoin = await load_chatcoin()
            for chat_id in chatcoin:
                for user_id, user_data in chatcoin[chat_id].items():
                    if user_id == "bank":
                        continue
                    businesses = user_data.get("businesses", {})
                    if not businesses:
                        continue
                    last_purchase = user_data.get("last_business_purchase")
                    if not last_purchase:
                        continue

                    try:
                        last_purchase_time = datetime.fromisoformat(last_purchase).astimezone(kyiv_tz)
                        now = datetime.now(kyiv_tz)
                        username = user_data.get("username", f"User_{user_id}")

                        # Проверка доходов (ежедневно)
                        if (now - last_purchase_time) >= timedelta(hours=24):
                            total_income = 0.0
                            for business_name, levels in businesses.items():
                                business_data = businesses_data.get(business_name, {})
                                for level in business_data.get('levels', []):
                                    if level['name'] in levels:
                                        total_income += level['income']
                            if total_income > 0:
                                chatcoin[chat_id][user_id]["balance"] += total_income
                                await bot.send_message(
                                    chat_id,
                                    f"{username}, твой бизнес принёс доход <b>{total_income:.1f}</b> рубикойн! "
                                    f"Твой баланс: <b>{chatcoin[chat_id][user_id]['balance']:.1f}</b> 💰",
                                    parse_mode="HTML"
                                )
                                logger.info(f"Начислен доход {total_income:.1f} рубикойн для {user_id} ({username}) в чате {chat_id}")
                            # Обновляем время последней покупки на следующее начисление
                            last_purchase_time += timedelta(hours=24)
                            while (now - last_purchase_time) >= timedelta(hours=24):
                                last_purchase_time += timedelta(hours=24)
                            chatcoin[chat_id][user_id]["last_business_purchase"] = last_purchase_time.isoformat()

                        # Проверка убытков (еженедельно)
                        if (now - last_purchase_time) >= timedelta(days=7):
                            week_start = (last_purchase_time - timedelta(days=last_purchase_time.weekday())).strftime("%d.%m")
                            week_end = (last_purchase_time - timedelta(days=last_purchase_time.weekday()) + timedelta(days=6)).strftime("%d.%m")
                            for business_name, levels in businesses.items():
                                business_data = businesses_data.get(business_name, {})
                                for level in business_data.get('levels', []):
                                    if level['name'] in levels:
                                        if random.random() < level['loss_chance']:
                                            loss_amount = level['loss_amount']
                                            chatcoin[chat_id][user_id]["balance"] -= loss_amount
                                            await bot.send_message(
                                                chat_id,
                                                f"{username}, твой бизнес <b>{business_name} - {level['name']}</b> "
                                                f"понёс убыток за неделю ({week_start}-{week_end}) в размере "
                                                f"<b>{loss_amount:.1f}</b> рубикойн. "
                                                f"Твой баланс: <b>{chatcoin[chat_id][user_id]['balance']:.1f}</b> 💰",
                                                parse_mode="HTML"
                                            )
                                            logger.info(f"Убыток {loss_amount:.1f} рубикойн для {user_id} ({username}) "
                                                        f"от {business_name} - {level['name']} в чате {chat_id}")
                            # Сдвигаем время для следующей проверки убытков
                            last_purchase_time += timedelta(days=7)
                            chatcoin[chat_id][user_id]["last_business_purchase"] = last_purchase_time.isoformat()

                        await save_chatcoin(chatcoin)
                    except Exception as e:
                        logger.error(f"Ошибка обработки бизнесов для {user_id} в чате {chat_id}: {e}")
            await asyncio.sleep(600)  # Проверка каждые 10 минут
    except Exception as e:
        logger.error(f"Критическая ошибка в business_task: {e}")