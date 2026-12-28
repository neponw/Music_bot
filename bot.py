import asyncio
import logging
import os
import re
import sqlite3
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID_RAW = os.getenv("ADMIN_ID", "0").strip()
ADMIN_ID = int(ADMIN_ID_RAW) if ADMIN_ID_RAW.isdigit() else 0

DB_PATH = "songs.db"
PAGE_SIZE = 8

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

MUSIC_REGEX = re.compile(
    r"https?://(www\.)?(music\.yandex\.(ru|com|by|kz)|vk\.com/(audio|music)|zaycev\.net|open\.spotify\.com|spotify\.link|music\.apple\.com)/\S+",
    re.IGNORECASE
)

def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS tracks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            url TEXT,
            is_added INTEGER DEFAULT 0
        )
    """)
    conn.commit()
    conn.close()

def add_track(user_id: int, username: str, url: str) -> int:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("INSERT INTO tracks (user_id, username, url) VALUES (?, ?, ?)", (user_id, username, url))
    track_id = cur.lastrowid
    conn.commit()
    conn.close()
    return track_id

def get_tracks_page(page: int = 0):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM tracks")
    total = cur.fetchone()[0]
    offset = page * PAGE_SIZE
    cur.execute(
        "SELECT id, username, url, is_added FROM tracks ORDER BY is_added ASC, id DESC LIMIT ? OFFSET ?",
        (PAGE_SIZE, offset)
    )
    rows = cur.fetchall()
    conn.close()
    return rows, total

def toggle_track(track_id: int):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("UPDATE tracks SET is_added = 1 - is_added WHERE id = ?", (track_id,))
    conn.commit()
    conn.close()

def delete_track(track_id: int):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("DELETE FROM tracks WHERE id = ?", (track_id,))
    conn.commit()
    conn.close()

def clear_added_tracks():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("DELETE FROM tracks WHERE is_added = 1")
    conn.commit()
    conn.close()

def build_admin_view(page: int = 0):
    rows, total = get_tracks_page(page)
    total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    if page >= total_pages:
        page = max(0, total_pages - 1)
        rows, total = get_tracks_page(page)

    buttons = []
    if not rows:
        text = "📭 **Предложка пуста.**"
        buttons.append([InlineKeyboardButton(text="🔄 Обновить", callback_data="page_0")])
        return text, InlineKeyboardMarkup(inline_keyboard=buttons)

    lines = [f"🎧 **Предложка музыки** (стр. {page + 1}/{total_pages}, всего: {total})
"]
    for track_id, username, url, is_added in rows:
        status = "✅" if is_added else "⏳"
        user_tag = f"@{username}" if not username.isdigit() else f"ID:{username}"
        lines.append(f"**#{track_id}** {status} от {user_tag}:
{url}")
        short_url = url.replace("https://", "").replace("http://", "")[:22]
        buttons.append([
            InlineKeyboardButton(text=f"{status} #{track_id} {short_url}", callback_data=f"toggle_{track_id}_{page}"),
            InlineKeyboardButton(text="🗑", callback_data=f"del_{track_id}_{page}")
        ])

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️ Назад", callback_data=f"page_{page - 1}"))
    nav.append(InlineKeyboardButton(text="🔄", callback_data=f"page_{page}"))
    if page < total_pages - 1:
        nav.append(InlineKeyboardButton(text="Вперед ➡️", callback_data=f"page_{page + 1}"))
    buttons.append(nav)

    buttons.append([InlineKeyboardButton(text="🧹 Удалить все добавленные (✅)", callback_data="clear_added")])
    return "

".join(lines), InlineKeyboardMarkup(inline_keyboard=buttons)

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    text = (
        "Привет! Отправь ссылку на трек из **Яндекс Музыки, VK, Spotify или Apple Music** — "
        "я передам её администратору."
    )
    if message.from_user.id == ADMIN_ID:
        text += "

👑 Панель администратора: /admin"
    await message.answer(text, parse_mode="Markdown")

@dp.message(Command("admin"))
async def cmd_admin(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    text, kb = build_admin_view(0)
    await message.answer(text, reply_markup=kb, parse_mode="Markdown", disable_web_page_preview=True)

@dp.callback_query(F.data.startswith("page_"))
async def cb_page(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа", show_alert=True)
        return
    page = int(callback.data.split("_")[1])
    text, kb = build_admin_view(page)
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="Markdown", disable_web_page_preview=True)
    await callback.answer()

@dp.callback_query(F.data.startswith("toggle_"))
async def cb_toggle(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа", show_alert=True)
        return
    parts = callback.data.split("_")
    track_id = int(parts[1])
    page = int(parts[2])
    toggle_track(track_id)
    text, kb = build_admin_view(page)
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="Markdown", disable_web_page_preview=True)
    await callback.answer("Статус изменен")

@dp.callback_query(F.data.startswith("del_"))
async def cb_delete(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа", show_alert=True)
        return
    parts = callback.data.split("_")
    track_id = int(parts[1])
    page = int(parts[2])
    delete_track(track_id)
    text, kb = build_admin_view(page)
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="Markdown", disable_web_page_preview=True)
    await callback.answer("Трек удален")

@dp.callback_query(F.data == "clear_added")
async def cb_clear_added(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа", show_alert=True)
        return
    clear_added_tracks()
    text, kb = build_admin_view(0)
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="Markdown", disable_web_page_preview=True)
    await callback.answer("Добавленные треки очищены")

@dp.message(F.text)
async def handle_link(message: types.Message):
    match = MUSIC_REGEX.search(message.text)
    if not match:
        await message.answer("❌ Пришли ссылку на трек с Яндекс Музыки, VK, Spotify или Apple Music.")
        return

    url = match.group(0)
    username = message.from_user.username or str(message.from_user.id)
    track_id = add_track(message.from_user.id, username, url)

    await message.answer("✅ Трек отправлен в предложку!")

    if ADMIN_ID:
        user_tag = f"@{username}" if not username.isdigit() else f"ID:{username}"
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Отметить добавленным", callback_data=f"toggle_{track_id}_0"),
            InlineKeyboardButton(text="🗑 Удалить", callback_data=f"del_{track_id}_0")
        ]])
        await bot.send_message(
            ADMIN_ID,
            f"🎵 **Новая заявка #{track_id}** от {user_tag}:
{url}",
            reply_markup=kb,
            parse_mode="Markdown",
            disable_web_page_preview=True
        )

async def run_batch():
    init_db()
    # Удаляем вебхук на всякий случай
    await bot.delete_webhook(drop_pending_updates=False)
    
    # Забираем накопившиеся апдейты за один короткий проход
    offset = None
    while True:
        updates = await bot.get_updates(offset=offset, timeout=2, limit=100)
        if not updates:
            break
        for update in updates:
            offset = update.update_id + 1
            await dp.feed_update(bot, update)
            
    await bot.session.close()

if __name__ == "__main__":
    if not BOT_TOKEN:
        raise ValueError("Не задан BOT_TOKEN!")
    asyncio.run(run_batch())
