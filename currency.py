import aiohttp
from datetime import datetime, timedelta
from aiogram import types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
import logging

# Настройка логирования
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

API_KEY = "adcb8d3ccad44ab7bea64dafe33f6027"
API_BASE_URL = "https://openexchangerates.org/api/"

CURRENCIES = {
    "USD": "🇺🇸", "EUR": "🇪🇺", "PLN": "🇵🇱", "CHF": "🇨🇭", "GBP": "🇬🇧"
}
TARGET_CURRENCY = "UAH"
TARGET_FLAG = "🇺🇦"

# Кэш для хранения курсов валют
currency_cache = {}
cache_expiration = timedelta(hours=1)


async def fetch_exchange_rates():
    global currency_cache
    now = datetime.now()

    # Проверяем, есть ли свежие данные в кэше
    if 'timestamp' in currency_cache and now - currency_cache['timestamp'] < cache_expiration:
        logger.info("Using cached exchange rates")
        return currency_cache['rates']

    # Если данных нет или они устарели, делаем запрос к API
    logger.info("Fetching new exchange rates from API")
    url = f"{API_BASE_URL}latest.json?app_id={API_KEY}"
    async with aiohttp.ClientSession() as session:
        async with session.get(url) as response:
            if response.status != 200:
                logger.error(f"Failed to fetch exchange rates: {response.status}")
                return None
            data = await response.json()
            if 'rates' in data:
                # Обновляем кэш
                currency_cache = {
                    'timestamp': now,
                    'rates': data["rates"]
                }
                return data["rates"]
            else:
                logger.error("No rates found in API response")
                return None


async def fetch_historical_rates(currency):
    rates = {}
    today = datetime.now()
    for i in range(7):
        date = today - timedelta(days=i)
        date_str = date.strftime("%Y-%m-%d")
        # Запрашиваем обе валюты: выбранную и UAH
        url = f"{API_BASE_URL}historical/{date_str}.json?app_id={API_KEY}&symbols={currency},{TARGET_CURRENCY}"
        async with aiohttp.ClientSession() as session:
            async with session.get(url) as response:
                if response.status != 200:
                    rates[date_str] = "N/A"
                    continue
                data = await response.json()
                currency_rate = data.get("rates", {}).get(currency, 1)
                uah_rate = data.get("rates", {}).get(TARGET_CURRENCY, 1)
                # Пересчитываем курс выбранной валюты к UAH
                rates[date_str] = uah_rate / currency_rate if currency_rate != 0 else "N/A"
    return rates


async def get_currency_keyboard(chat_id):
    keyboard = InlineKeyboardMarkup(row_width=1)
    rates = await fetch_exchange_rates()
    if not rates:
        return InlineKeyboardMarkup().add(InlineKeyboardButton("Ошибка загрузки курсов", callback_data="noop"))

    uah_rate = rates.get(TARGET_CURRENCY, 1)
    for currency, flag in CURRENCIES.items():
        rate = rates.get(currency, 1)
        rate_to_uah = uah_rate / rate
        button_text = f"{flag} {currency} / {rate_to_uah:.2f} {TARGET_FLAG} {TARGET_CURRENCY}"
        callback_data = f"currency_{currency}_{chat_id}"
        keyboard.add(InlineKeyboardButton(button_text, callback_data=callback_data))
    return keyboard


async def handle_currency(bot, message: types.Message):
    chat_id = message.chat.id
    text = "Выбери валюту для курса к UAH:"
    keyboard = await get_currency_keyboard(chat_id)
    await bot.send_message(chat_id, text, reply_markup=keyboard)


async def process_currency_callback(bot, callback_query: types.CallbackQuery):
    data_parts = callback_query.data.split("_")
    if len(data_parts) < 3 or data_parts[0] != "currency":
        await bot.answer_callback_query(callback_query.id)
        return

    currency = data_parts[1]
    chat_id = int(data_parts[2])
    flag = CURRENCIES.get(currency, "")

    historical_rates = await fetch_historical_rates(currency)
    if not historical_rates:
        text = f"Ошибка загрузки данных для {flag} {currency}."
    else:
        text = f"📈 Курс {flag} {currency} к {TARGET_FLAG} {TARGET_CURRENCY} за 7 дней:\n\n"
        for date, rate in sorted(historical_rates.items()):
            text += f"{date}: {rate:.2f} {TARGET_CURRENCY}\n" if rate != "N/A" else f"{date}: данные отсутствуют\n"

    await bot.edit_message_text(
        chat_id=chat_id,
        message_id=callback_query.message.message_id,
        text=text,
        parse_mode="Markdown"
    )
    await bot.answer_callback_query(callback_query.id)