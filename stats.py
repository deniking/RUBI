import json
import asyncio
import logging
import random
from datetime import datetime, time
from aiogram import Bot
import requests
import pytz

TENOR_API_KEY = "AIzaSyDEkcdWmiEAyxWip1ZZ1nynMpnAK8S70ZU"

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(message)s")
logger = logging.getLogger(__name__)

async def load_stats():
    try:
        with open("stats.json", "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}

async def save_stats(stats):
    with open("stats.json", "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=4)

async def remove_chat_from_stats(chat_id):
    stats = await load_stats()
    chat_id = str(chat_id)
    if chat_id in stats:
        del stats[chat_id]
        await save_stats(stats)
        logger.info(f"Чат {chat_id} удален из stats.json из-за ошибки доступа")
    else:
        logger.info(f"Чат {chat_id} не найден в stats.json")

async def update_stats(chat_id, user_id, username, telegram_username=None, message=True):
    if str(user_id) == "777000":
        return

    stats = await load_stats()
    chat_id = str(chat_id)
    user_id = str(user_id)

    if chat_id not in stats:
        stats[chat_id] = {"daily": {}, "weekly": {}, "title": ""}
    if "daily" not in stats[chat_id]:
        stats[chat_id]["daily"] = {}
    if "weekly" not in stats[chat_id]:
        stats[chat_id]["weekly"] = {}

    if user_id not in stats[chat_id]["daily"]:
        stats[chat_id]["daily"][user_id] = {
            "username": username or f"ID{user_id}",
            "telegram_username": telegram_username or "none",
            "messages": 0
        }
    if message:
        stats[chat_id]["daily"][user_id]["messages"] += 1
        logger.info(f"Chat {chat_id}: +1 message for {username or user_id}")

    if user_id not in stats[chat_id]["weekly"]:
        stats[chat_id]["weekly"][user_id] = {
            "username": username or f"ID{user_id}",
            "telegram_username": telegram_username or "none",
            "messages": 0
        }
    if message:
        stats[chat_id]["weekly"][user_id]["messages"] += 1

    await save_stats(stats)

async def get_top(chat_id, period="daily"):
    stats = await load_stats()
    chat_id = str(chat_id)
    if chat_id not in stats or period not in stats[chat_id]:
        logger.info(f"Нет данных для {period} рейтинга в чате {chat_id}")
        return []

    users = stats[chat_id][period]
    top = sorted(users.items(), key=lambda x: x[1]["messages"], reverse=True)[:10]
    logger.info(f"Топ-10 для {period} в чате {chat_id}: {top}")
    return top

async def reset_stats(chat_id, period="daily"):
    stats = await load_stats()
    chat_id = str(chat_id)
    if chat_id in stats:
        stats[chat_id][period] = {}
        await save_stats(stats)
        logger.info(f"Сброс {period} статистики для чата {chat_id}")

async def show_daily_stats(bot: Bot, chat_id):
    top = await get_top(chat_id, "daily")
    if not top:
        logger.info(f"Пустой ежедневный рейтинг для чата {chat_id}, пропускаем")
        await bot.send_message(chat_id, "Ещё нет сообщений за сегодня! 😴")
        return

    try:
        chat = await bot.get_chat(chat_id)
        title = chat.title or "этого чата"
    except Exception as e:
        logger.error(f"Ошибка доступа к чату {chat_id} при получении информации: {e}")
        await remove_chat_from_stats(chat_id)
        return

    message = f"🏆 Текущий ТОП-10 активных участников {title} за день:\n\n"
    for i, (user_id, data) in enumerate(top, 1):
        clean_name = data["username"].replace("@", "")
        telegram_username = data["telegram_username"]
        clean_name = clean_name.replace("_", "\\_").replace("*", "\\*").replace("[", "\\[").replace("`", "\\`")
        telegram_username = telegram_username.replace("_", "\\_").replace("*", "\\*").replace("[", "\\[").replace("`", "\\`")
        if i <= 3:
            message += f"**{i}. {clean_name}, @{telegram_username} — {data['messages']} сообщений**\n"
        else:
            message += f"{i}. {clean_name}, @{telegram_username} — {data['messages']} сообщений\n"
    message += "\nПродолжайте болтать! 🌟"

    logger.info(f"Отправляем текущий ежедневный рейтинг в {chat_id}:\n{message}")

    try:
        await bot.send_message(chat_id, message, parse_mode="Markdown")
    except Exception as e:
        logger.error(f"Ошибка отправки текущего ежедневного рейтинга в {chat_id}: {e}")
        await remove_chat_from_stats(chat_id)

async def show_weekly_stats(bot: Bot, chat_id):
    top = await get_top(chat_id, "weekly")
    if not top:
        logger.info(f"Пустой недельный рейтинг для чата {chat_id}, пропускаем")
        await bot.send_message(chat_id, "Ещё нет сообщений за эту неделю! 😴")
        return

    try:
        chat = await bot.get_chat(chat_id)
        title = chat.title or "этого чата"
    except Exception as e:
        logger.error(f"Ошибка доступа к чату {chat_id} при получении информации: {e}")
        await remove_chat_from_stats(chat_id)
        return

    message = f"🏆 Текущий ТОП-10 активных участников {title} за неделю:\n\n"
    for i, (user_id, data) in enumerate(top, 1):
        clean_name = data["username"].replace("@", "")
        telegram_username = data["telegram_username"]
        clean_name = clean_name.replace("_", "\\_").replace("*", "\\*").replace("[", "\\[").replace("`", "\\`")
        telegram_username = telegram_username.replace("_", "\\_").replace("*", "\\*").replace("[", "\\[").replace("`", "\\`")
        if i <= 3:
            message += f"**{i}. {clean_name}, @{telegram_username} — {data['messages']} сообщений**\n"
        else:
            message += f"{i}. {clean_name}, @{telegram_username} — {data['messages']} сообщений\n"
    message += "\nВы лучшие, продолжайте! 🔥"

    logger.info(f"Отправляем текущий недельный рейтинг в {chat_id}:\n{message}")

    try:
        await bot.send_message(chat_id, message, parse_mode="Markdown")
    except Exception as e:
        logger.error(f"Ошибка отправки текущего недельного рейтинга в {chat_id}: {e}")
        await remove_chat_from_stats(chat_id)

async def daily_stats(bot: Bot, chat_id):
    top = await get_top(chat_id, "daily")
    if not top:
        logger.info(f"Пустой ежедневный рейтинг для чата {chat_id}, пропускаем")
        return

    try:
        chat = await bot.get_chat(chat_id)
        title = chat.title or "этого чата"
    except Exception as e:
        logger.error(f"Ошибка доступа к чату {chat_id} при получении информации: {e}")
        await remove_chat_from_stats(chat_id)
        return

    message = f"🏆 ТОП-10 активных участников {title} за день:\n\n"
    for i, (user_id, data) in enumerate(top, 1):
        clean_name = data["username"].replace("@", "")
        telegram_username = data["telegram_username"]
        clean_name = clean_name.replace("_", "\\_").replace("*", "\\*").replace("[", "\\[").replace("`", "\\`")
        telegram_username = telegram_username.replace("_", "\\_").replace("*", "\\*").replace("[", "\\[").replace("`", "\\`")
        if i <= 3:
            message += f"**{i}. {clean_name}, @{telegram_username} — {data['messages']} сообщений**\n"
        else:
            message += f"{i}. {clean_name}, @{telegram_username} — {data['messages']} сообщений\n"
    message += "\nСпасибо за активность! 🌟"

    logger.info(f"Отправляем ежедневный рейтинг в {chat_id}:\n{message}")

    try:
        await bot.send_message(chat_id, message, parse_mode="Markdown")
    except Exception as e:
        logger.error(f"Ошибка отправки ежедневного рейтинга в {chat_id}: {e}")
        await remove_chat_from_stats(chat_id)
        return

    await asyncio.sleep(60)
    for i, (user_id, data) in enumerate(top[:3], 1):
        gif_url = await get_tenor_gif("winner" if i == 1 else "medal")
        if gif_url:
            caption = f"🥇 {data['username']} — {i}-е место за день! Поздравляем! 🎉"
            try:
                await bot.send_animation(chat_id, gif_url, caption=caption)
            except Exception as e:
                logger.error(f"Ошибка отправки анимации в {chat_id}: {e}")
                await remove_chat_from_stats(chat_id)
                return

    await reset_stats(chat_id, "daily")

async def weekly_stats(bot: Bot, chat_id):
    top = await get_top(chat_id, "weekly")
    if not top:
        logger.info(f"Пустой недельный рейтинг для чата {chat_id}, пропускаем")
        return

    try:
        chat = await bot.get_chat(chat_id)
        title = chat.title or "этого чата"
    except Exception as e:
        logger.error(f"Ошибка доступа к чату {chat_id} при получении информации: {e}")
        await remove_chat_from_stats(chat_id)
        return

    message = f"🏆 ТОП-10 активных участников {title} за неделю:\n\n"
    for i, (user_id, data) in enumerate(top, 1):
        clean_name = data["username"].replace("@", "")
        telegram_username = data["telegram_username"]
        clean_name = clean_name.replace("_", "\\_").replace("*", "\\*").replace("[", "\\[").replace("`", "\\`")
        telegram_username = telegram_username.replace("_", "\\_").replace("*", "\\*").replace("[", "\\[").replace("`", "\\`")
        if i <= 3:
            message += f"**{i}. {clean_name}, @{telegram_username} — {data['messages']} сообщений**\n"
        else:
            message += f"{i}. {clean_name}, @{telegram_username} — {data['messages']} сообщений\n"
    message += "\nВы лучшие! 🔥"

    logger.info(f"Отправляем недельный рейтинг в {chat_id}:\n{message}")

    try:
        await bot.send_message(chat_id, message, parse_mode="Markdown")
    except Exception as e:
        logger.error(f"Ошибка отправки недельного рейтинга в {chat_id}: {e}")
        await remove_chat_from_stats(chat_id)
        return

    await asyncio.sleep(60)
    for i, (user_id, data) in enumerate(top[:3], 1):
        gif_url = await get_tenor_gif("winner" if i == 1 else "medal")
        if gif_url:
            caption = f"🥇 {data['username']} — {i}-е место за неделю! Легенда! 🎊"
            try:
                await bot.send_animation(chat_id, gif_url, caption=caption)
            except Exception as e:
                logger.error(f"Ошибка отправки анимации в {chat_id}: {e}")
                await remove_chat_from_stats(chat_id)
                return

    await reset_stats(chat_id, "weekly")

async def get_tenor_gif(query, limit=50):
    url = f"https://tenor.googleapis.com/v2/search?q={query}&key={TENOR_API_KEY}&limit={limit}&media_filter=gif"
    try:
        response = requests.get(url)
        if response.status_code == 200:
            data = response.json()
            gifs = data.get("results", [])
            if gifs:
                return random.choice(gifs)["media_formats"]["gif"]["url"]
    except Exception as e:
        logger.error(f"Ошибка Tenor API: {e}")
    return None