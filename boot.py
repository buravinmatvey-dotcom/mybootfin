import asyncio
import sqlite3
import time
import re
import uuid
from datetime import datetime

from aiogram import Bot, Dispatcher, F, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, InputMediaPhoto, ReplyKeyboardMarkup, KeyboardButton
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

# ================= CONFIG =================
TOKEN = "8701787230:AAEtNsiOTyvh2bclKmDdQqi2q0esrdI5ezA"
CHANNEL_ID = "@smotkasochi"
ADMIN_ID = 1569923770
COOLDOWN_SECONDS = 7200
MAX_PHOTOS = 5

bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher(storage=MemoryStorage())

# ================= DATABASE =================
conn = sqlite3.connect("bot.db")
cursor = conn.cursor()
cursor.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    last_post_time INTEGER
)
""")
conn.commit()

# ================= STATE =================
class PostState(StatesGroup):
    text = State()
    photos = State()

pending_posts = {}

# ================= HELPERS =================
def format_remaining(seconds):
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    if hours:
        return f"{hours}ч {minutes}мин"
    return f"{minutes}мин"

def contains_link(text: str) -> bool:
    patterns = [r"http[s]?://", r"www\.", r"\.ru\b", r"\.com\b", r"\.net\b", r"\.org\b", r"t\.me/"]
    return any(re.search(p, text.lower()) for p in patterns)

def start_button():
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="🚀 Начать")]],
        resize_keyboard=True
    )

def main_menu():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📢 Разместить объявление")],
            [KeyboardButton(text="📋 Мой статус")]
        ],
        resize_keyboard=True
    )

def cancel_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="✅ Готово")],
            [KeyboardButton(text="❌ Отменить")]
        ],
        resize_keyboard=True
    )

async def safe_answer(call):
    try:
        await call.answer()
    except:
        pass

# ================= START =================
@dp.message(CommandStart())
async def start(msg: types.Message, state: FSMContext):
    await state.clear()
    await msg.answer(
        "Добро пожаловать 👋\n\nЭто бот для размещения объявлений.\nНажмите «Начать» чтобы продолжить.",
        reply_markup=start_button()
    )

@dp.message(F.text == "🚀 Начать")
async def open_menu(msg: types.Message):
    await msg.answer("Главное меню:", reply_markup=main_menu())

# ================= STATUS =================
@dp.message(F.text == "📋 Мой статус")
async def status(msg: types.Message):
    cursor.execute("SELECT last_post_time FROM users WHERE user_id=?", (msg.from_user.id,))
    row = cursor.fetchone()
    now = int(time.time())
    if row and row[0]:
        diff = now - row[0]
        if diff < COOLDOWN_SECONDS:
            remaining = COOLDOWN_SECONDS - diff
            next_time = datetime.fromtimestamp(row[0] + COOLDOWN_SECONDS)
            await msg.answer(f"⏳ До следующего размещения: {format_remaining(remaining)}\n🕒 Доступно в {next_time.strftime('%H:%M')}")
            return
    await msg.answer("✅ Вы можете разместить объявление сейчас")

# ================= START POST =================
@dp.message(F.text == "📢 Разместить объявление")
async def start_post(msg: types.Message, state: FSMContext):
    cursor.execute("SELECT last_post_time FROM users WHERE user_id=?", (msg.from_user.id,))
    row = cursor.fetchone()
    now = int(time.time())
    if row and row[0]:
        diff = now - row[0]
        if diff < COOLDOWN_SECONDS:
            remaining = COOLDOWN_SECONDS - diff
            next_time = datetime.fromtimestamp(row[0] + COOLDOWN_SECONDS)
            await msg.answer(f"⏳ До следующего размещения: {format_remaining(remaining)}\n🕒 Доступно в {next_time.strftime('%H:%M')}")
            return
    await state.set_state(PostState.text)
    await msg.answer("📝 Отправьте текст объявления\n❌ Можно отменить в любой момент")

# ================= CANCEL =================
@dp.message(F.text == "❌ Отменить")
async def cancel(msg: types.Message, state: FSMContext):
    await state.clear()
    await msg.answer("❌ Создание отменено", reply_markup=main_menu())

# ================= GET TEXT =================
@dp.message(PostState.text)
async def get_text(msg: types.Message, state: FSMContext):
    if contains_link(msg.text):
        await msg.answer("❌ В объявлении запрещено размещать ссылки.")
        return
    await state.update_data(text=msg.text, photos=[])
    await state.set_state(PostState.photos)
    await msg.answer(f"📸 Отправьте до {MAX_PHOTOS} фото\nКогда закончите — нажмите «Готово»", reply_markup=cancel_kb())

# ================= ADD PHOTO =================
@dp.message(PostState.photos, F.photo)
async def add_photo(msg: types.Message, state: FSMContext):
    data = await state.get_data()
    photos = data.get("photos", [])
    if len(photos) >= MAX_PHOTOS:
        await msg.answer("❗ Достигнут лимит фото")
        return
    photos.append(msg.photo[-1].file_id)
    await state.update_data(photos=photos)
    await msg.answer(f"Фото добавлено ({len(photos)}/{MAX_PHOTOS})")

# ================= FINISH =================
@dp.message(PostState.photos, F.text == "✅ Готово")
async def finish(msg: types.Message, state: FSMContext):
    data = await state.get_data()
    if not data.get("photos"):
        await msg.answer("❗ Нужно минимум 1 фото")
        return
    post_id = str(time.time())
    pending_posts[post_id] = (msg.from_user.id, data)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Принять", callback_data=f"approve_{post_id}"),
            InlineKeyboardButton(text="❌ Отклонить", callback_data=f"decline_{post_id}")
        ]
    ])
    media = [InputMediaPhoto(media=data["photos"][0], caption=data["text"])]
    media += [InputMediaPhoto(media=p) for p in data["photos"][1:]]
    await bot.send_media_group(ADMIN_ID, media)
    await bot.send_message(ADMIN_ID, "Модерация:", reply_markup=kb)
    await msg.answer("📤 Отправлено на модерацию", reply_markup=main_menu())
    await state.clear()

# ================= APPROVE =================
@dp.callback_query(F.data.startswith("approve_"))
async def approve(call: types.CallbackQuery):
    await safe_answer(call)
    if call.from_user.id != ADMIN_ID:
        return
    post_id = call.data.split("_")[1]
    if post_id not in pending_posts:
        return
    user_id, data = pending_posts.pop(post_id)
    user = await bot.get_chat(user_id)
    if user.username:
        contact_text = f"@{user.username}"
    else:
        contact_text = f'<a href="tg://user?id={user_id}">Продавец</a>'
    caption = f"{data['text']}\n\n📩 {contact_text}"
    media = [InputMediaPhoto(media=data["photos"][0], caption=caption)]
    media += [InputMediaPhoto(media=p) for p in data["photos"][1:]]
    await bot.send_media_group(CHANNEL_ID, media)
    cursor.execute("INSERT OR REPLACE INTO users (user_id, last_post_time) VALUES (?, ?)", (user_id, int(time.time())))
    conn.commit()
    await bot.send_message(user_id, "✅ Объявление опубликовано", reply_markup=main_menu())
    await call.message.edit_text("✅ Опубликовано")

# ================= DECLINE =================
@dp.callback_query(F.data.startswith("decline_"))
async def decline(call: types.CallbackQuery):
    await safe_answer(call)
    if call.from_user.id != ADMIN_ID:
        return
    post_id = call.data.split("_")[1]
    if post_id not in pending_posts:
        return
    user_id, _ = pending_posts.pop(post_id)
    await bot.send_message(user_id, "❌ Объявление отклонено", reply_markup=main_menu())
    await call.message.edit_text("❌ Отклонено")

# ================= RUN =================
async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
