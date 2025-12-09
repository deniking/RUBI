# miner.py
import asyncio
import random
import json
import requests
from datetime import datetime, date
from aiogram import Bot, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
import logging

# Настройка логирования
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# ------------------ CONFIG ------------------
TENOR_API_KEY = "AIzaSyC9FK5PZJr2tvu5BEiIPpRKWt7nTrMj4FU"  # Новый рабочий ключ
CLIENT_KEY = "my_rubi_bot"  # Уникальный идентификатор приложения
DEFAULT_COIN_AMOUNT = 0.1    # Фолбэк для старых сообщений (если в callback нет суммы)

# ------------------ UTILS ------------------
async def load_stats():
    try:
        with open("stats.json", "r", encoding="utf-8") as f:
            data = json.load(f)
            logger.info("stats.json успешно загружен")
            return data
    except FileNotFoundError:
        logger.error("stats.json не найден, майнинг не запущен")
        return {}
    except Exception as e:
        logger.error(f"Ошибка загрузки stats.json: {e}")
        return {}

async def get_tenor_gif():
    queries = ["money", "cash", "coin", "winner"]
    limit = 50
    for query in queries:
        url = f"https://tenor.googleapis.com/v2/search?q={query}&key={TENOR_API_KEY}&client_key={CLIENT_KEY}&limit={limit}&media_filter=gif"
        try:
            response = requests.get(url)
            logger.info(f"Tenor API запрос: {url}, статус: {response.status_code}")
            if response.status_code == 200:
                data = response.json()
                gifs = data.get("results", [])
                if gifs:
                    gif_url = random.choice(gifs)["media_formats"]["gif"]["url"]
                    logger.info(f"Получена гифка для запроса '{query}': {gif_url}")
                    return gif_url
                logger.warning(f"Нет результатов от Tenor API для запроса '{query}'")
            else:
                logger.error(f"Tenor API вернул статус {response.status_code} для запроса '{query}', ответ: {response.text}")
        except Exception as e:
            logger.error(f"Ошибка получения гифки с Tenor для запроса '{query}': {e}")
    logger.warning("Не удалось получить гифку для всех запросов")
    return None

async def load_chatcoin():
    try:
        with open("chatcoin.json", "r", encoding="utf-8") as f:
            data = json.load(f)
            logger.info("chatcoin.json успешно загружен")
            return data
    except FileNotFoundError:
        logger.warning("chatcoin.json не найден, создаётся пустой")
        return {}
    except Exception as e:
        logger.error(f"Ошибка загрузки chatcoin.json: {e}")
        return {}

async def save_chatcoin(data):
    try:
        with open("chatcoin.json", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
        logger.info("chatcoin.json успешно сохранён")
    except Exception as e:
        logger.error(f"Ошибка сохранения chatcoin.json: {e}")

def _round01(x: float) -> float:
    # округление до одного знака после запятой (шаг 0.1)
    return round(round(x * 10) / 10, 1)

async def update_user_balance(chat_id: str, user_id: str, username: str, telegram_username: str, amount: float):
    """Начисляет пользователю amount (шаг 0.1) и сохраняет chatcoin.json."""
    try:
        amount = _round01(amount)
        if amount < 0.1:
            amount = 0.1

        chatcoin = await load_chatcoin()
        today = str(date.today())

        if chat_id not in chatcoin:
            chatcoin[chat_id] = {}

        if user_id not in chatcoin[chat_id]:
            chatcoin[chat_id][user_id] = {
                "username": username,
                "telegram_username": telegram_username,
                "balance": 0.0,
                "daily_earned": 0.0,
                "last_reset": today,
                "rank": None,
                "businesses": {},
                "empire_name": None
            }

        user_data = chatcoin[chat_id][user_id]
        if user_data["last_reset"] != today:
            user_data["daily_earned"] = 0.0
            user_data["last_reset"] = today

        user_data["balance"] = _round01(user_data["balance"] + amount)
        user_data["daily_earned"] = _round01(user_data["daily_earned"] + amount)

        await save_chatcoin(chatcoin)
        logger.info(f"Начислено {amount:.1f} рубикойн пользователю {user_id} в чате {chat_id}, новый баланс: {user_data['balance']:.1f}")
        return user_data["balance"]
    except Exception as e:
        logger.error(f"Ошибка в update_user_balance для {user_id} в {chat_id}: {e}")
        return None

async def load_active_miners():
    try:
        with open("active_miners.json", "r", encoding="utf-8") as f:
            data = json.load(f)
            logger.info("active_miners.json успешно загружен")
            return data
    except FileNotFoundError:
        logger.warning("active_miners.json не найден, создаётся пустой")
        return {}
    except Exception as e:
        logger.error(f"Ошибка загрузки active_miners.json: {e}")
        return {}

async def save_active_miners(data):
    try:
        with open("active_miners.json", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
        logger.info("active_miners.json успешно сохранён")
    except Exception as e:
        logger.error(f"Ошибка сохранения active_miners.json: {e}")

# ------------------ MINING LOGIC ------------------
async def handle_mine_callback(bot: Bot, callback_query: types.CallbackQuery):
    try:
        chat_id = str(callback_query.message.chat.id)
        user_id = str(callback_query.from_user.id)
        username = callback_query.from_user.first_name or callback_query.from_user.username or f"User_{user_id}"
        telegram_username = callback_query.from_user.username or "none"
        message_id = callback_query.message.message_id
        callback_data = callback_query.data

        logger.info(f"Обработка mine_callback: chat_id={chat_id}, user_id={user_id}, message_id={message_id}, callback_data={callback_data}")

        # Извлекаем timestamp, chat_id и (опционально) amount из callback_data
        # Форматы:
        #   новый: "mine_<ts>_<chat_id>_<amount>"
        #   старый: "mine_<ts>_<chat_id>"
        parts = callback_data.split("_")
        if len(parts) < 3:
            logger.error(f"Неверный формат callback_data: {callback_data}")
            await callback_query.answer("Ошибка обработки запроса!", show_alert=True)
            return

        _, timestamp, mined_chat_id, *rest = parts
        if mined_chat_id != chat_id:
            logger.warning(f"Несоответствие chat_id: callback_chat_id={mined_chat_id}, current_chat_id={chat_id}")
            await callback_query.answer("Эта монета не из этого чата!", show_alert=True)
            return

        # Проверяем активность монеты
        active_miners = await load_active_miners()
        key = f"{chat_id}_{message_id}"
        if key not in active_miners:
            logger.warning(f"Монета неактивна: key={key}")
            await callback_query.answer("Эта монета уже неактивна!", show_alert=True)
            return

        # Определяем сумму:
        # 1) если в callback_data есть amount — используем её
        # 2) иначе пробуем взять из active_miners[key]["amount"]
        # 3) иначе фолбэк DEFAULT_COIN_AMOUNT
        if rest:
            try:
                amount = float(rest[0])
            except Exception:
                amount = float(active_miners.get(key, {}).get("amount", DEFAULT_COIN_AMOUNT))
        else:
            amount = float(active_miners.get(key, {}).get("amount", DEFAULT_COIN_AMOUNT))
        amount = _round01(amount)
        if amount < 0.1:
            amount = 0.1

        # Проверяем, нажимал ли пользователь
        if user_id in active_miners[key]["users"]:
            logger.info(f"Пользователь {user_id} ({username}) уже получил монету в {chat_id} для message_id={message_id}")
            await callback_query.answer("Ты уже получил эту монету! 🤑", show_alert=True)
            return

        # Начисляем монету
        new_balance = await update_user_balance(chat_id, user_id, username, telegram_username, amount)
        if new_balance is None:
            logger.error(f"Не удалось начислить монету пользователю {user_id} в {chat_id}")
            await callback_query.answer("Ошибка начисления монеты!", show_alert=True)
            return

        # Обновляем active_miners
        active_miners[key]["users"].append(user_id)
        await save_active_miners(active_miners)

        # Отправляем сообщение о начислении (удаляется через 5 секунд)
        try:
            notification = await bot.send_message(
                chat_id,
                f"{username}, тебе начислено {amount:.1f} рубикойн! 💰 Твой баланс: {new_balance:.1f}",
                reply_to_message_id=message_id
            )
            logger.info(f"Отправлено уведомление о начислении в {chat_id}, message_id={notification.message_id}")
            await asyncio.sleep(5)
            await bot.delete_message(chat_id, notification.message_id)
            logger.info(f"Уведомление в {chat_id} (ID: {notification.message_id}) удалено")
        except Exception as e:
            logger.error(f"Ошибка отправки/удаления уведомления в {chat_id}: {e}")

        await callback_query.answer("Монета получена! 🤑", show_alert=True)
    except Exception as e:
        logger.error(f"Ошибка в handle_mine_callback: {e}")
        await callback_query.answer("Ошибка обработки запроса!", show_alert=True)

async def mining_task(bot: Bot):
    try:
        while True:
            # Загружаем список чатов из stats.json
            stats_data = await load_stats()
            chat_ids = list(stats_data.keys())
            if not chat_ids:
                logger.warning("Нет активных чатов в stats.json, майнинг приостановлен")
                await asyncio.sleep(60)  # Ждём минуту перед следующей проверкой
                continue

            # Генерируем случайный интервал появления гифки (3–15 минут)
            wait_time = random.randint(3 * 60, 15 * 60)
            logger.info(f"Следующая гифка появится через {wait_time // 60} мин {wait_time % 60} сек")
            await asyncio.sleep(wait_time)

            # Получаем гифку
            gif_url = await get_tenor_gif()
            if not gif_url:
                logger.warning("Не удалось получить гифку, пропускаем итерацию")
                continue

            # Отправляем гифку в каждый чат из stats.json
            for chat_id in chat_ids:
                try:
                    chat_member = await bot.get_chat_member(int(chat_id), bot.id)
                    if chat_member.status in ["left", "kicked"]:
                        logger.info(f"Бот удалён из чата {chat_id}, пропускаем")
                        continue

                    # Случайная сумма 0.1..1.0 (шаг 0.1)
                    amount = _round01(random.randint(1, 10) / 10)

                    # Создаём кнопку с суммой
                    keyboard = InlineKeyboardMarkup()
                    button = InlineKeyboardButton(
                        text=f"Получить {amount:.1f} рубикойн 💰",
                        callback_data=f"mine_{datetime.now().strftime('%Y%m%d%H%M%S')}_{chat_id}_{amount:.1f}"
                    )
                    keyboard.add(button)

                    # Отправляем гифку с кнопкой
                    message = await bot.send_animation(
                        chat_id,
                        gif_url,
                        caption="Лови рубикойн! 🤑 Нажми, чтобы забрать!",
                        reply_markup=keyboard
                    )
                    message_id = message.message_id
                    logger.info(f"Гифка отправлена в чат {chat_id} (ID: {message_id}) с кнопкой на {amount:.1f}")

                    # Сохраняем активную гифку
                    active_miners = await load_active_miners()
                    key = f"{chat_id}_{message_id}"
                    active_miners[key] = {
                        "users": [],
                        "message_id": message_id,
                        "amount": amount  # храним сумму для надёжности
                    }
                    await save_active_miners(active_miners)

                    # Ждём случайное время (30–90 секунд) и удаляем гифку
                    lifetime = random.randint(30, 90)
                    logger.info(f"Гифка в чате {chat_id} (ID: {message_id}) живёт {lifetime} сек")
                    await asyncio.sleep(lifetime)
                    try:
                        await bot.delete_message(chat_id, message_id)
                        logger.info(f"Гифка в чате {chat_id} (ID: {message_id}) удалена")
                    except Exception as e:
                        logger.error(f"Ошибка удаления гифки в {chat_id} (ID: {message_id}): {e}")

                    # Очищаем active_miners для этой гифки
                    active_miners = await load_active_miners()
                    active_miners.pop(key, None)
                    await save_active_miners(active_miners)

                except Exception as e:
                    logger.error(f"Ошибка отправки гифки в {chat_id}: {e}")
    except Exception as e:
        logger.error(f"Критическая ошибка в mining_task: {e}")
