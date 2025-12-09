# empire_ranking.py
import logging
from aiogram import Bot, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from miner import load_chatcoin
from buy_business import businesses_data  # данные по бизнесам

logger = logging.getLogger(__name__)


def calculate_empire_score(businesses: dict) -> tuple[int, float]:
    """
    Считает:
    - количество купленных уровней
    - общий доход
    """
    total_levels = 0
    total_income = 0.0
    for business_name, levels in businesses.items():
        biz_data = businesses_data.get(business_name, {})
        for lvl in biz_data.get("levels", []):
            if lvl["name"] in levels:
                total_levels += 1
                total_income += lvl.get("income", 0.0)
    return total_levels, round(total_income, 2)


def build_compact_business_list(businesses: dict) -> list[str]:
    """
    Возвращает список строк:
    • Ларёк (3 | 1.7💸)
    • Кафе (2 | 1.1💸)
    """
    result = []
    for business_name, levels in businesses.items():
        if not levels:
            continue
        count = len(levels)
        total_income = 0.0
        biz_data = businesses_data.get(business_name, {})
        for lvl in biz_data.get("levels", []):
            if lvl["name"] in levels:
                total_income += lvl.get("income", 0.0)
        result.append(f"• <b>{business_name}</b> ({count} | {total_income:.1f}💸)")
    result.sort()
    return result


def format_empire_entry(username, empire_name, business_count, income, balance, businesses_dict):
    """
    Формирует компактную карточку империи.
    """
    empire_display = empire_name if empire_name else "<i>Без названия</i>"
    compact_lines = build_compact_business_list(businesses_dict)
    compact_block = "\n".join(compact_lines) if compact_lines else "• Нет бизнесов"

    return (
        f"<b>{username}</b>\n"
        f"Империя: {empire_display}\n"
        f"Бизнесов: <b>{business_count}</b> 🏪\n"
        f"Доход в день: <b>{income:.1f}</b> 💸\n"
        f"Баланс: <b>{balance:.1f}</b> 💰\n"
        f"Состав:\n{compact_block}\n"
    )


async def show_empire_ranking(bot: Bot, message: types.Message, page: int = 0, edit: bool = False):
    """
    Отображает рейтинг империй с пагинацией.
    """
    try:
        chat_id = str(message.chat.id)
        chatcoin = await load_chatcoin()
        if chat_id not in chatcoin:
            return await message.reply("Нет данных об империях в этом чате! ❌")

        empire_entries = []
        for user_id, data in chatcoin[chat_id].items():
            if not isinstance(data, dict):
                continue
            businesses = data.get("businesses", {})
            if not businesses:
                continue

            username = data.get("username", f"ID{user_id}")
            empire_name = data.get("empire_name")
            balance = float(data.get("balance", 0.0))

            biz_count, income = calculate_empire_score(businesses)
            if biz_count == 0:
                continue

            empire_entries.append({
                "username": username,
                "empire_name": empire_name,
                "count": biz_count,
                "income": income,
                "balance": balance,
                "businesses": businesses,
            })

        empire_entries.sort(key=lambda x: (x["income"], x["count"], x["balance"]), reverse=True)

        if not empire_entries:
            return await message.reply("В этом чате пока нет империй 😢")

        entries_per_page = 3
        total_pages = (len(empire_entries) + entries_per_page - 1) // entries_per_page
        page = max(0, min(page, total_pages - 1))
        start = page * entries_per_page
        end = start + entries_per_page
        entries = empire_entries[start:end]

        output = f"<b>🏆 Рейтинг империй (стр. {page + 1}/{total_pages})</b>\n\n"
        for i, empire in enumerate(entries, start=start + 1):
            output += f"<b>{i}.</b> " + format_empire_entry(
                empire["username"],
                empire["empire_name"],
                empire["count"],
                empire["income"],
                empire["balance"],
                empire["businesses"]
            ) + "\n"

        # кнопки навигации
        kb = InlineKeyboardMarkup(row_width=2)
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton("⬅ Назад", callback_data=f"empire_ranking_page_{page - 1}"))
        if page < total_pages - 1:
            nav.append(InlineKeyboardButton("Далее ➡", callback_data=f"empire_ranking_page_{page + 1}"))
        if nav:
            kb.row(*nav)

        if edit:
            await message.edit_text(output, parse_mode="HTML", reply_markup=kb)
        else:
            await bot.send_message(chat_id, output, parse_mode="HTML", reply_markup=kb)

    except Exception as e:
        logger.error(f"Ошибка в show_empire_ranking: {e}")
        if not edit:
            await message.reply("Ошибка при показе рейтинга! 😢")


async def show_empire_ranking_callback(bot: Bot, callback_query: types.CallbackQuery):
    """
    Обработчик для пагинации.
    """
    try:
        if callback_query.data.startswith("empire_ranking_page_"):
            page = int(callback_query.data.split("_")[-1])
            await callback_query.answer()
            await show_empire_ranking(bot, callback_query.message, page, edit=True)
    except Exception as e:
        logger.error(f"Ошибка в show_empire_ranking_callback: {e}")
        await callback_query.answer("Ошибка отображения рейтинга!", show_alert=True)
