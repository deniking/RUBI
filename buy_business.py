import json
import logging
import asyncio
from aiogram import Bot, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from miner import load_chatcoin, save_chatcoin
from utils import keyboard_tasks, delete_keyboard_after_timeout
from datetime import datetime
import pytz

# Настройка логирования
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# Кэшируем businesses.json и ranks.json
businesses_data = {}
ranks_data = {}

# Маппинг названий бизнесов в короткие ID
BUSINESS_ID_MAP = {}              # bizN → "Кафе"
REVERSE_BUSINESS_ID_MAP = {}      # "Кафе" → bizN


def load_businesses():
    global businesses_data, BUSINESS_ID_MAP, REVERSE_BUSINESS_ID_MAP
    try:
        with open("C:/RUBI/businesses.json", "r", encoding="utf-8") as f:
            businesses_data = json.load(f)
        BUSINESS_ID_MAP = {f"biz{i}": name for i, name in enumerate(businesses_data.keys())}
        REVERSE_BUSINESS_ID_MAP = {v: k for k, v in BUSINESS_ID_MAP.items()}
        logger.info("businesses.json успешно загружен для покупки бизнеса")
    except Exception as e:
        logger.error(f"Ошибка загрузки businesses.json: {e}")
        businesses_data = {}


def load_ranks():
    global ranks_data
    try:
        with open("C:/RUBI/ranks.json", "r", encoding="utf-8") as f:
            ranks_data = json.load(f)
        logger.info("ranks.json успешно загружен для покупки бизнеса")
    except Exception as e:
        logger.error(f"Ошибка загрузки ranks.json: {e}")
        ranks_data = {}


load_businesses()
load_ranks()


async def show_buy_businesses(bot: Bot, callback_query: types.CallbackQuery, user_id: str, page: int = 0, category: str = None):
    try:
        chat_id = str(callback_query.message.chat.id)
        username = callback_query.from_user.first_name or callback_query.from_user.username or f"User_{user_id}"
        logger.info(f"Пользователь {user_id} ({username}) запрашивает меню покупки бизнеса, стр {page+1}, категория={category}")

        chatcoin = await load_chatcoin()
        user_data = chatcoin.get(chat_id, {}).get(user_id, {})
        current_rank = user_data.get("rank", None)
        balance = user_data.get("balance", 0.0)
        owned_businesses = user_data.get("businesses", {})

        rank_list = list(ranks_data.keys())
        current_rank_index = rank_list.index(current_rank) if current_rank in rank_list else -1
        available_businesses = [
            (biz_id, name, businesses_data[name])
            for biz_id, name in BUSINESS_ID_MAP.items()
            if businesses_data[name]["rank"] in rank_list[:current_rank_index + 1]
        ]

        # === Если выбран конкретный бизнес ===
        if category:
            if category not in BUSINESS_ID_MAP:
                await callback_query.answer("Бизнес не найден 😢", show_alert=True)
                return

            real_name = BUSINESS_ID_MAP[category]
            business_data = businesses_data.get(real_name, {})
            owned_levels = owned_businesses.get(real_name, [])

            message_text = f"<b>Улучшения для {real_name} 🏪</b>\nБаланс: <b>{balance:.1f} 💰</b>\n\n"

            keyboard = InlineKeyboardMarkup(row_width=1)
            for i, level in enumerate(business_data.get('levels', [])):
                status = "✅" if level['name'] in owned_levels else "❌"
                message_text += f"  - {level['name']}: {level['cost']} рубикойн {status}\n"

                if level['name'] not in owned_levels and balance >= level['cost']:
                    cb = f"buybiz:{user_id}:{category}:{i}"
                    keyboard.add(InlineKeyboardButton(
                        text=f"{level['name']}: {level['cost']} 💰 ❌",
                        callback_data=cb
                    ))
                else:
                    keyboard.add(InlineKeyboardButton(
                        text=f"{level['name']}: {level['cost']} 💰 {status}",
                        callback_data="inactive"
                    ))

            keyboard.add(InlineKeyboardButton(text="⬅ Назад", callback_data=f"empire_buy_business_{user_id}_0"))

        # === Список всех бизнесов (страницы) ===
        else:
            total_businesses = len(available_businesses)
            businesses_per_page = 5
            total_pages = (total_businesses + businesses_per_page - 1) // businesses_per_page
            page = max(0, min(page, total_pages - 1))
            start_idx = page * businesses_per_page
            end_idx = min(start_idx + businesses_per_page, total_businesses)
            page_businesses = available_businesses[start_idx:end_idx]

            message_text = f"<b>Покупка бизнеса 🏪</b> (стр. {page + 1}/{total_pages})\n"
            message_text += f"Твой ранг: <b>{current_rank or 'Нет ранга'}</b>\n"
            message_text += f"Баланс: <b>{balance:.1f} 💰</b>\n\n"
            for biz_id, business_name, data in page_businesses:
                owned_levels = owned_businesses.get(business_name, [])
                message_text += f"🏪 <b>{business_name}</b> (Ранг: {data['rank']}) ({len(owned_levels)} ур.)\n"

            keyboard = InlineKeyboardMarkup(row_width=1)
            for biz_id, business_name, data in page_businesses:
                cb = f"empire_buy_business_{user_id}_0_{biz_id}"
                keyboard.add(InlineKeyboardButton(text=f"🏪 {business_name}", callback_data=cb))

            nav_buttons = []
            if page > 0:
                nav_buttons.append(InlineKeyboardButton(text="⬅ Назад", callback_data=f"empire_buy_business_{user_id}_{page-1}"))
            if page < total_pages - 1:
                nav_buttons.append(InlineKeyboardButton(text="Далее ➡", callback_data=f"empire_buy_business_{user_id}_{page+1}"))
            if nav_buttons:
                keyboard.row(*nav_buttons)

        # Показ / редактирование сообщения
        try:
            await bot.edit_message_text(
                message_text,
                chat_id=chat_id,
                message_id=callback_query.message.message_id,
                reply_markup=keyboard,
                parse_mode="HTML"
            )
            message_id = callback_query.message.message_id
        except Exception:
            try:
                await bot.delete_message(chat_id, callback_query.message.message_id)
            except Exception:
                pass
            sent_message = await bot.send_message(chat_id, message_text, reply_markup=keyboard, parse_mode="HTML")
            message_id = sent_message.message_id

        # таймер для удаления клавиатуры
        key = (chat_id, user_id, message_id)
        if key in keyboard_tasks:
            try:
                keyboard_tasks[key].cancel()
            except Exception:
                pass
        keyboard_tasks[key] = asyncio.create_task(delete_keyboard_after_timeout(bot, chat_id, message_id, key))

    except Exception as e:
        logger.error(f"Ошибка в show_buy_businesses: {e}")
        await callback_query.answer("Ошибка при отображении меню бизнеса! 😢", show_alert=True)


# ===================== ПОКУПКА =====================
async def process_buy_business(bot: Bot, callback_query: types.CallbackQuery, user_id: str, business_id: str, level_index: int):
    try:
        chat_id = str(callback_query.message.chat.id)
        username = callback_query.from_user.first_name or callback_query.from_user.username or f"User_{user_id}"

        real_business_name = BUSINESS_ID_MAP.get(business_id)
        if not real_business_name:
            await callback_query.answer("Бизнес не найден!", show_alert=True)
            return

        chatcoin = await load_chatcoin()
        user_data = chatcoin.get(chat_id, {}).get(user_id)
        if not user_data:
            await callback_query.answer("Данные пользователя не найдены!", show_alert=True)
            return

        balance = user_data.get("balance", 0.0)
        owned_businesses = user_data.setdefault("businesses", {})
        owned_levels = owned_businesses.get(real_business_name, [])

        levels = businesses_data[real_business_name]['levels']
        if level_index >= len(levels):
            await callback_query.answer("Уровень бизнеса не найден!", show_alert=True)
            return

        level_data = levels[level_index]
        level_name = level_data['name']
        cost = level_data['cost']

        if level_name in owned_levels:
            await callback_query.answer("Этот уровень уже куплен!", show_alert=True)
            return

        if balance < cost:
            await callback_query.answer(f"Не хватает рубикойнов! Нужно {cost} 💰", show_alert=True)
            return

        # Обновляем баланс и бизнесы
        user_data["balance"] = round(balance - cost, 2)
        owned_levels.append(level_name)
        owned_businesses[real_business_name] = owned_levels
        user_data["last_business_purchase"] = datetime.now(pytz.timezone('Europe/Kyiv')).isoformat()

        # Обновляем банк
        try:
            with open("C:/RUBI/bank.json", "r", encoding="utf-8") as f:
                bank_data = json.load(f)
        except:
            bank_data = {}
        bank_chat = bank_data.setdefault(chat_id, {})
        bank_chat["bank_balance"] = round(bank_chat.get("bank_balance", 0) + cost, 2)
        with open("C:/RUBI/bank.json", "w", encoding="utf-8") as f:
            json.dump(bank_data, f, indent=4, ensure_ascii=False)

        await save_chatcoin(chatcoin)

        await bot.send_message(
            chat_id,
            f"{username}, ты успешно купил уровень <b>{real_business_name} - {level_name}</b> за {cost} рубикойн! 🏪",
            parse_mode="HTML"
        )
        await show_buy_businesses(bot, callback_query, user_id, 0, business_id)
        await callback_query.answer()

    except Exception as e:
        logger.error(f"Ошибка в process_buy_business: {e}")
        await callback_query.answer("Ошибка при покупке бизнеса! 😢", show_alert=True)
