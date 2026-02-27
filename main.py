import asyncio
import ollama
import psutil
import json
import os
import csv
from datetime import datetime
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.utils.chat_action import ChatActionSender
from aiogram.types import FSInputFile
from dotenv import load_dotenv

# Loading secrets from .env file
load_dotenv()

# --- SETTINGS ---
# For GitHub safety, we use environment variables
API_TOKEN = os.getenv('BOT_TOKEN')
PASSWORD = os.getenv('ACCESS_PASSWORD')
ADMIN_ID = int(os.getenv('ADMIN_ID', 0))
MODEL_NAME = 'llama3.2:3b'

USERS_DB = "users_db.json"
LOG_FILE = "chat_log.csv"

# --- DATABASE AND LOG LOGIC ---
def load_users():
    if os.path.exists(USERS_DB):
        with open(USERS_DB, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_user(user_id, username):
    users = load_users()
    users[str(user_id)] = f"@{username}" if username else "Anonymous"
    with open(USERS_DB, "w", encoding="utf-8") as f:
        json.dump(users, f, ensure_ascii=False, indent=4)

def log_to_csv(user_id, username, role, content):
    file_exists = os.path.isfile(LOG_FILE)
    with open(LOG_FILE, mode='a', encoding='utf-8', newline='') as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(['timestamp', 'user_id', 'username', 'role', 'content'])
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        writer.writerow([timestamp, user_id, username, role, content])

# --- INITIALIZATION ---
user_history = {}
bot = Bot(token=API_TOKEN)
dp = Dispatcher()

SYSTEM_PROMPT = (
    "### SYSTEM IDENTIFICATION\n"
    "Name: UnevAI (v. 3.0)\n"
    "Status: Smart Personal Assistant\n"
    "Creator: AI Developer\n"
    "Current date: {current_date}\n\n"
    "### PROTOCOL\n"
    "1. Respond in the language used by the user.\n"
    "2. Be helpful, professional, and concise.\n"
)

# --- HANDLERS ---

@dp.message(Command("start"))
async def start(message: types.Message):
    await message.answer("👋 Hello! I am UnevAI v3.0. Please enter the password for access.")

@dp.message(Command("admin"))
async def admin_panel(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return

    users = load_users()
    cpu = psutil.cpu_percent()
    ram = psutil.virtual_memory().percent
    user_list = "\n".join([f"👤 {nick} (ID: {uid})" for uid, nick in users.items()])

    msg = (
        "🖥 **ADMIN PANEL**\n"
        f"📊 Load: CPU {cpu}% | RAM {ram}%\n"
        f"👥 Users in DB: {len(users)}\n\n"
        f"**User List:**\n{user_list if user_list else 'Empty'}"
    )
    await message.answer(msg, parse_mode="Markdown")

@dp.message(Command("msg"))
async def get_user_history(message: types.Message):
    if message.from_user.id != ADMIN_ID: return

    args = message.text.split()
    if len(args) < 2:
        await message.answer("⚠️ Usage: /msg [ID]")
        return

    target_id = args[1]
    temp_file = f"history_{target_id}.csv"

    # Fix: Check if file exists to prevent FileNotFoundError
    if not os.path.exists(LOG_FILE):
        await message.answer("❌ Log file not found.")
        return

    try:
        with open(LOG_FILE, mode='r', encoding='utf-8') as f:
            reader = csv.reader(f)
            headers = next(reader)
            data = [row for row in reader if len(row) > 1 and row[1] == target_id]

        if not data:
            await message.answer("❌ Data not found.")
            return

        with open(temp_file, mode='w', encoding='utf-8', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            writer.writerows(data)

        await message.answer_document(FSInputFile(temp_file), caption=f"History for ID: {target_id}")
        os.remove(temp_file)
    except Exception as e:
        await message.answer(f"❌ Error: {e}")

@dp.message(F.text == PASSWORD)
async def auth(message: types.Message):
    user_id = message.from_user.id
    user_history[user_id] = []
    save_user(user_id, message.from_user.username)
    await message.answer("✅ Access granted! You are now in the database.")

@dp.message(Command("clear"))
async def clear_history(message: types.Message):
    user_history[message.from_user.id] = []
    await message.answer("🧹 History cleared.")

@dp.message()
async def ai_chat(message: types.Message):
    user_id = message.from_user.id
    if user_id not in user_history:
        await message.answer("🔐 Access denied. Please enter password.")
        return

    async with ChatActionSender.typing(bot=bot, chat_id=message.chat.id):
        try:
            log_to_csv(user_id, message.from_user.username, "user", message.text)

            today = datetime.now().strftime("%Y-%m-%d")
            context = [{'role': 'system', 'content': SYSTEM_PROMPT.format(current_date=today)}]
            user_history[user_id].append({'role': 'user', 'content': message.text})
            context += user_history[user_id][-5:]

            loop = asyncio.get_event_loop()
            response = await loop.run_in_executor(None, lambda: ollama.chat(
                model=MODEL_NAME, messages=context, options={'temperature': 0.7}
            ))

            answer = response['message']['content']
            user_history[user_id].append({'role': 'assistant', 'content': answer})
            log_to_csv(user_id, "UnevAI", "assistant", answer)

            await message.answer(answer)
        except Exception as e:
            await message.answer("⚙️ Ollama Error. Check console.")
            print(f"Error: {e}")

async def main():
    print(f">>> UnevAI v3.0 ONLINE")
    await dp.start_polling(bot)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass
