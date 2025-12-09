import json
import logging
import asyncio
import random
from datetime import datetime, timedelta
import pytz
from aiogram import Bot
from miner import load_chatcoin, save_chatcoin

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

businesses_data = {}

def load_businesses():
    global businesses_data
    try:
        with open("C:/RUBI/businesses.json", "r", encoding="utf-8") as f:
            businesses_data = json.load(f)
        logger.info("businesses.json успешно загружен для управления убытками (v20250815_mention_fix)")
    except Exception as e:
        logger.error(f"Ошибка загрузки businesses.json: {e}")
        businesses_data = {}

def load_bank():
    try:
        with open("C:/RUBI/bank.json", "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        logger.warning("bank.json не найден, создаём пустой")
        return {}
    except Exception as e:
        logger.error(f"Ошибка загрузки bank.json: {e}")
        return {}

def save_bank(bank_data):
    try:
        with open("C:/RUBI/bank.json", "w", encoding="utf-8") as f:
            json.dump(bank_data, f, ensure_ascii=False, indent=4)
        logger.info("bank.json успешно сохранён")
    except Exception as e:
        logger.error(f"Ошибка сохранения bank.json: {e}")

load_businesses()

async def calculate_losses(bot: Bot, chatcoin, chat_id, user_id, user_data, now, kyiv_tz, username, telegram_username, bank_data):
    businesses = user_data.get("businesses", {})
    if not businesses:
        logger.debug(f"Нет бизнесов для пользователя {user_id} ({username}) в чате {chat_id}")
        return

    last_loss_check = user_data.get("last_loss_check")
    if not last_loss_check:
        last_loss_check_time = datetime.fromisoformat(user_data["last_business_purchase"]).astimezone(kyiv_tz) if user_data.get("last_business_purchase") else now
        chatcoin[chat_id][user_id]["last_loss_check"] = last_loss_check_time.isoformat()
        await save_chatcoin(chatcoin)
        logger.info(f"Установлено начальное время проверки убытков для {user_id} ({username}) в чате {chat_id}: {last_loss_check_time}")
        return

    last_loss_check_time = datetime.fromisoformat(last_loss_check).astimezone(kyiv_tz)
    time_diff = now - last_loss_check_time
    logger.debug(f"Проверка убытков для {user_id} ({username}) в чате {chat_id}: time_diff={time_diff}, last_loss_check_time={last_loss_check_time}")

    if time_diff >= timedelta(hours=168):  # 7 дней
        total_loss = 0.0
        week_start = last_loss_check_time.strftime("%Y-%m-%d %H:%M:%S")
        week_end = now.strftime("%Y-%m-%d %H:%M:%S")

        if telegram_username and telegram_username.lower() != "none":
            mention = f'<a href="https://t.me/{telegram_username}">{username}</a>'
        else:
            mention = f"<b>{username}</b>"

        for business_name, levels in businesses.items():
            business_data = businesses_data.get(business_name, {})
            for level in business_data.get('levels', []):
                if level['name'] in levels:
                    loss_chance = level.get('loss_chance', 0.0)
                    if random.random() < loss_chance:
                        loss_amount = round(random.uniform(0.1, level.get('loss_amount', 0.5)), 1)
                        chatcoin[chat_id][user_id]["balance"] = round(chatcoin[chat_id][user_id]["balance"] - loss_amount, 2)
                        total_loss += loss_amount

                        bank_data.setdefault(chat_id, {"bank_balance": 0.0})
                        bank_data[chat_id]["bank_balance"] = round(bank_data[chat_id]["bank_balance"] + loss_amount, 2)

                        try:
                            await bot.send_message(
                                chat_id,
                                f"\u26A0\uFE0F {mention}, твой бизнес <b>{business_name} - {level['name']}</b> "
                                f"понёс убыток за период ({week_start} - {week_end}) на <b>{loss_amount:.1f}</b> рубикойн.\n"
                                f"Убыток переведён в банк. Твой баланс: <b>{chatcoin[chat_id][user_id]['balance']:.1f}</b> \U0001F4B0",
                                parse_mode="HTML"
                            )
                            logger.info(f"Убыток {loss_amount:.1f} рубикойн для {user_id} ({mention}) от {business_name} - {level['name']} в чате {chat_id}")
                        except Exception as e:
                            logger.error(f"Ошибка отправки сообщения об убытке для {user_id} ({mention}) в чате {chat_id}: {e}")

        if total_loss > 0:
            save_bank(bank_data)
            await save_chatcoin(chatcoin)
        else:
            logger.debug(f"Убытки для {user_id} ({username}) в чате {chat_id} равны 0, сообщение не отправлено")

        chatcoin[chat_id][user_id]["last_loss_check"] = (last_loss_check_time + timedelta(hours=168)).isoformat()
        await save_chatcoin(chatcoin)
    else:
        logger.debug(f"Убытки для {user_id} ({username}) в чате {chat_id} ещё не готовы: time_diff={time_diff} < 168 часов")

async def loss_task(bot: Bot):
    try:
        kyiv_tz = pytz.timezone('Europe/Kyiv')
        while True:
            logger.info("Запуск проверки убытков от бизнесов")
            chatcoin = await load_chatcoin()
            bank_data = load_bank()
            now = datetime.now(kyiv_tz)
            logger.info(f"Текущее время для проверки убытков: {now.strftime('%Y-%m-%d %H:%M:%S %Z')}")
            for chat_id in chatcoin:
                for user_id, user_data in chatcoin[chat_id].items():
                    if user_id == "bank":
                        continue

                    # Обновляем username и telegram_username из Telegram
                    try:
                        member = await bot.get_chat_member(chat_id, int(user_id))
                        user_data["username"] = member.user.first_name or member.user.username or f"User_{user_id}"
                        user_data["telegram_username"] = member.user.username or "none"
                    except Exception as e:
                        logger.warning(f"Не удалось получить данные Telegram для {user_id} в чате {chat_id}: {e}")

                    username = user_data.get("username", f"User_{user_id}")
                    telegram_username = user_data.get("telegram_username", "none")

                    await calculate_losses(bot, chatcoin, chat_id, user_id, user_data, now, kyiv_tz, username, telegram_username, bank_data)
            await asyncio.sleep(21600)  # Проверка каждые 6 часов
    except Exception as e:
        logger.error(f"Критическая ошибка в loss_task: {e}")
        await asyncio.sleep(60)
