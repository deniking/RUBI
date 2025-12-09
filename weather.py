import aiohttp
from datetime import datetime
from aiogram import types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

WEATHER_API_KEY = "51b13d748ca04b2b99c90127250603"  # Ваш ключ WeatherAPI

WEATHER_EMOJIS = {
    "Sunny": "☀️", "Clear": "🌙", "Partly Cloudy": "⛅️", "Cloudy": "☁️", "Overcast": "☁️",
    "Mist": "🌫️", "Fog": "🌫️", "Light rain": "🌦️", "Rain": "🌧️", "Heavy Rain": "🌧️",
    "Light Snow": "🌨️", "Snow": "❄️", "Heavy snow": "❄️", "Thunder": "⛈️", "Thunderstorm": "⛈️",
    "Drizzle": "🌦️", "Showers": "🌧️", "Patchy Rain Possible": "🌦️", "Light Drizzle": "☔️", "Light Rain": "☔️",
    "Blizzard": "🌨️❄️", "Moderate Snow": "🌨️", "Patchy Rain Nearby": "🌦️"
}

WEATHER_TRANSLATIONS = {
    "Sunny": "Ясно", "Clear": "Ясно (ночь)", "Partly cloudy": "Переменная облачность",
    "Partly Cloudy": "Переменная облачность", "Cloudy": "Облачно", "Overcast": "Пасмурно",
    "Mist": "Туман", "Fog": "Густой туман", "Light rain": "Лёгкий дождь", "Rain": "Дождь",
    "Heavy Rain": "Сильный дождь", "Light Snow": "Лёгкий снег", "Snow": "Снег",
    "Heavy snow": "Сильный снег", "Thunder": "Гром", "Thunderstorm": "Гроза", "Light Drizzle": "Мелкий дождь", "Light Rain": "Легкий дождь",
    "Drizzle": "Морось", "Showers": "Ливни", "Patchy Rain Possible": "Возможен небольшой дождь",
    "Patchy Rain Nearby": "Местами небольшой дождь", "Blizzard": "Метель", "Moderate Snow": "Умеренный снег"
}

WIND_DIRECTIONS = {
    "N": "С⬆️", "NNE": "ССВ↗️", "NE": "СВ↗️", "ENE": "ВСВ➡️", "E": "В➡️",
    "ESE": "ВЮВ↘️", "SE": "ЮВ↘️", "SSE": "ЮЮВ⬇️", "S": "Ю⬇️", "SSW": "ЮЮЗ↙️",
    "SW": "ЮЗ↙️", "WSW": "ЗЮЗ⬅️", "W": "З⬅️", "WNW": "ЗСЗ↖️", "NW": "СЗ↖️", "NNW": "ССЗ⬆️"
}

async def get_weather_data(city="Kharkiv", period="today"):
    """Получение данных о погоде для указанного города и периода."""
    url = f"http://api.weatherapi.com/v1/forecast.json?key={WEATHER_API_KEY}&q={city}&days=3&hour=0-23"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url) as response:
                if response.status != 200:
                    return f"⚠️ Ошибка API: статус {response.status}"
                data = await response.json()

        forecast_days = data["forecast"]["forecastday"]
        target_hours = ["09:00", "15:00", "22:00"]

        if period == "today":
            today = forecast_days[0]
            date_str = today["date"]
            date_formatted = datetime.strptime(date_str, "%Y-%m-%d").strftime("%d.%m")
            current = data["current"]
            temp = int(current["temp_c"])
            condition = current["condition"]["text"].strip().title()
            status_ru = WEATHER_TRANSLATIONS.get(condition, condition)
            wind_speed = current["wind_kph"] / 3.6
            wind_dir = WIND_DIRECTIONS.get(current["wind_dir"], current["wind_dir"])

            weather_info = f"🌍 *Погода в {city} на сегодня ({date_formatted})* 🌡️\n"
            weather_info += f"Текущая: {WEATHER_EMOJIS.get(condition, '❓')} {status_ru}, *{temp}°C🌡️*, ветер {wind_dir} {wind_speed:.1f} м/с\n"

            for hour in today["hour"]:
                time = hour["time"].split(" ")[1]
                if time in target_hours:
                    temp = int(hour["temp_c"])
                    condition = hour["condition"]["text"].strip().title()
                    status_ru = WEATHER_TRANSLATIONS.get(condition, condition)
                    wind_speed = hour["wind_kph"] / 3.6
                    wind_dir = WIND_DIRECTIONS.get(hour["wind_dir"], hour["wind_dir"])
                    weather_info += f"⏰ {time}: {WEATHER_EMOJIS.get(condition, '❓')} {status_ru}, *{temp}°C🌡️*, ветер {wind_dir} {wind_speed:.1f} м/с\n"
            return weather_info

        elif period == "tomorrow":
            tomorrow = forecast_days[1]
            date_str = tomorrow["date"]
            date_formatted = datetime.strptime(date_str, "%Y-%m-%d").strftime("%d.%m")

            weather_info = f"🌍 *Погода в {city} на завтра ({date_formatted})* 🌡️\n"
            for hour in tomorrow["hour"]:
                time = hour["time"].split(" ")[1]
                if time in target_hours:
                    temp = int(hour["temp_c"])
                    condition = hour["condition"]["text"].strip().title()
                    status_ru = WEATHER_TRANSLATIONS.get(condition, condition)
                    wind_speed = hour["wind_kph"] / 3.6
                    wind_dir = WIND_DIRECTIONS.get(hour["wind_dir"], hour["wind_dir"])
                    weather_info += f"⏰ {time}: {WEATHER_EMOJIS.get(condition, '❓')} {status_ru}, *{temp}°C🌡️*, ветер {wind_dir} {wind_speed:.1f} м/с\n"
            return weather_info

        elif period == "3days":
            weather_info = f"🌍 *Погода в {city} на 3 дня* 🌡️\n"
            for day in forecast_days[:3]:
                date_str = day["date"]
                date_formatted = datetime.strptime(date_str, "%Y-%m-%d").strftime("%d.%m")
                weather_info += f"\n📅 *{date_formatted}*:\n"
                for hour in day["hour"]:
                    time = hour["time"].split(" ")[1]
                    if time in target_hours:
                        temp = int(hour["temp_c"])
                        condition = hour["condition"]["text"].strip().title()
                        status_ru = WEATHER_TRANSLATIONS.get(condition, condition)
                        wind_speed = hour["wind_kph"] / 3.6
                        wind_dir = WIND_DIRECTIONS.get(hour["wind_dir"], hour["wind_dir"])
                        weather_info += f"⏰ {time}: {WEATHER_EMOJIS.get(condition, '❓')} {status_ru}, *{temp}°C🌡️*, ветер {wind_dir} {wind_speed:.1f} м/с\n"
            return weather_info

        return "⚠️ Неверный период!"
    except Exception as e:
        return f"⚠️ Ошибка при получении погоды: {e}"

def get_weather_keyboard(chat_id):
    keyboard = InlineKeyboardMarkup()
    keyboard.add(InlineKeyboardButton("Сегодня", callback_data=f"weather_today_{chat_id}"))
    keyboard.add(InlineKeyboardButton("Завтра", callback_data=f"weather_tomorrow_{chat_id}"))
    keyboard.add(InlineKeyboardButton("3 дня", callback_data=f"weather_3days_{chat_id}"))
    return keyboard

async def handle_weather(bot, message: types.Message):
    """Обработка команды 'ПОГОДА' с отправкой клавиатуры."""
    chat_id = message.chat.id
    await bot.send_message(chat_id, "Выбери период для погоды в Харькове:", reply_markup=get_weather_keyboard(chat_id))

async def process_weather_callback(bot, callback_query: types.CallbackQuery):
    """Обработка нажатий на кнопки погоды с заменой сообщения."""
    data_parts = callback_query.data.split("_")
    period = data_parts[1]  # Извлекаем период
    chat_id = int(data_parts[2])  # Извлекаем chat_id
    weather_info = await get_weather_data(city="Kharkiv", period=period)
    await bot.edit_message_text(
        chat_id=chat_id,
        message_id=callback_query.message.message_id,
        text=weather_info,
        parse_mode="Markdown"
    )
    await bot.answer_callback_query(callback_query.id)