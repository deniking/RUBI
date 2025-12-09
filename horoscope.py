# horoscope.py
import aiohttp
from bs4 import BeautifulSoup
from aiogram import types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

# Словарь с названиями знаков зодиака на английском для URL и русском для вывода
ZODIAC_SIGNS = {
    "aries": "Овен",
    "taurus": "Телец",
    "gemini": "Близнецы",
    "cancer": "Рак",
    "lion": "Лев",
    "virgo": "Дева",
    "libra": "Весы",
    "scorpio": "Скорпион",
    "sagittarius": "Стрелец",
    "capricorn": "Козерог",
    "aquarius": "Водолей",
    "pisces": "Рыбы"
}

# Словарь для перевода периодов
PERIOD_TRANSLATION = {
    "today": "сегодня",
    "tomorrow": "завтра",
    "week": "на этой неделе",
    "month": "в этом месяце"
}

async def get_horoscope_data(zodiac_sign="aries", period="today"):
    """Парсит гороскоп с сайта orakul.com для указанного знака зодиака и периода."""
    zodiac_sign = zodiac_sign.lower()
    period = period.lower()

    if period == "today":
        url = f"https://orakul.com/horoscope/astrologic/more/{zodiac_sign}/today.html"
    elif period == "tomorrow":
        url = f"https://orakul.com/horoscope/astrologic/more/{zodiac_sign}/tomorrow.html"
    elif period == "week":
        url = f"https://orakul.com/horoscope/astrologic/general/{zodiac_sign}/week.html"
    elif period == "month":
        url = f"https://orakul.com/horoscope/astrologic/general/{zodiac_sign}/month.html"
    else:
        return "⚠️ Неподдерживаемый период!"

    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=headers) as response:
                if response.status == 200:
                    html = await response.text()
                    soup = BeautifulSoup(html, "html.parser")
                    horoscope_block = soup.find("div", class_="horoBlock")
                    if horoscope_block:
                        horoscope_text = horoscope_block.text.strip()
                        zodiac_name = ZODIAC_SIGNS.get(zodiac_sign, zodiac_sign)
                        period_name = PERIOD_TRANSLATION.get(period, period)
                        return f"*Гороскоп для {zodiac_name} на {period_name}:*\n\n{horoscope_text}"
                    return "⚠️ Гороскоп не найден!"
                return f"⚠️ Ошибка при получении гороскопа! (Статус: {response.status})"
    except Exception as e:
        print(f"Error fetching horoscope: {e}")
        return "⚠️ Ошибка при получении гороскопа!"

# Клавиатура для выбора периода
def get_period_keyboard(chat_id):
    keyboard = InlineKeyboardMarkup()
    keyboard.add(InlineKeyboardButton("💥 Сегодня", callback_data=f"horo_period_today_{chat_id}"))
    keyboard.add(InlineKeyboardButton("🌟 Завтра", callback_data=f"horo_period_tomorrow_{chat_id}"))
    keyboard.add(InlineKeyboardButton("📆 Неделя", callback_data=f"horo_period_week_{chat_id}"))
    keyboard.add(InlineKeyboardButton("🌙 Месяц", callback_data=f"horo_period_month_{chat_id}"))
    return keyboard

# Клавиатура для выбора знака зодиака
def get_zodiac_keyboard(period, chat_id):
    keyboard = InlineKeyboardMarkup()
    keyboard.add(
        InlineKeyboardButton("♈ Овен", callback_data=f"horo_{period}_aries_{chat_id}"),
        InlineKeyboardButton("♉ Телец", callback_data=f"horo_{period}_taurus_{chat_id}")
    )
    keyboard.add(
        InlineKeyboardButton("♊ Близнецы", callback_data=f"horo_{period}_gemini_{chat_id}"),
        InlineKeyboardButton("♋ Рак", callback_data=f"horo_{period}_cancer_{chat_id}")
    )
    keyboard.add(
        InlineKeyboardButton("♌ Лев", callback_data=f"horo_{period}_lion_{chat_id}"),
        InlineKeyboardButton("♍ Дева", callback_data=f"horo_{period}_virgo_{chat_id}")
    )
    keyboard.add(
        InlineKeyboardButton("♎ Весы", callback_data=f"horo_{period}_libra_{chat_id}"),
        InlineKeyboardButton("♏ Скорпион", callback_data=f"horo_{period}_scorpio_{chat_id}")
    )
    keyboard.add(
        InlineKeyboardButton("♐ Стрелец", callback_data=f"horo_{period}_sagittarius_{chat_id}"),
        InlineKeyboardButton("♑ Козерог", callback_data=f"horo_{period}_capricorn_{chat_id}")
    )
    keyboard.add(
        InlineKeyboardButton("♒ Водолей", callback_data=f"horo_{period}_aquarius_{chat_id}"),
        InlineKeyboardButton("♓ Рыбы", callback_data=f"horo_{period}_pisces_{chat_id}")
    )
    keyboard.add(InlineKeyboardButton("Назад", callback_data=f"horo_back_{period}_{chat_id}"))
    return keyboard

# Главная функция для обработки "ГОРОСКОП"
async def handle_horoscope(bot, message: types.Message):
    """Обработка команды 'ГОРОСКОП' с отправкой клавиатуры периодов."""
    chat_id = message.chat.id
    await bot.send_message(chat_id, "Выбери период для гороскопа:", reply_markup=get_period_keyboard(chat_id))

# Обработчик callback-запросов для кнопок
async def process_horoscope_callback(bot, callback_query: types.CallbackQuery):
    """Обработка нажатий на кнопки гороскопа."""
    data = callback_query.data.split("_")
    action = data[1]  # period, back или знак зодиака
    chat_id = int(data[-1])  # Последний элемент — chat_id

    if action == "period":  # Выбор периода
        period = data[2]
        await bot.edit_message_text(
            chat_id=chat_id,
            message_id=callback_query.message.message_id,
            text="Выбери знак зодиака:",
            reply_markup=get_zodiac_keyboard(period, chat_id)
        )
    elif action == "back":  # Назад к периодам
        period = data[2]  # Не используется, но сохраняем структуру
        await bot.edit_message_text(
            chat_id=chat_id,
            message_id=callback_query.message.message_id,
            text="Выбери период для гороскопа:",
            reply_markup=get_period_keyboard(chat_id)
        )
    else:  # Выбор знака зодиака
        period = data[1]
        zodiac_sign = data[2]
        horoscope_info = await get_horoscope_data(zodiac_sign=zodiac_sign, period=period)
        await bot.edit_message_text(
            chat_id=chat_id,
            message_id=callback_query.message.message_id,
            text=horoscope_info,
            parse_mode="Markdown"
        )
    await bot.answer_callback_query(callback_query.id)