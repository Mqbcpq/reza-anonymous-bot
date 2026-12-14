import os
import asyncio
from aiogram import Bot, Dispatcher, types
from aiogram.filters import CommandStart

TOKEN = os.getenv("BOT_TOKEN")

bot = Bot(token=TOKEN)
dp = Dispatcher()

users = {}

@dp.message(CommandStart())
async def start(message: types.Message):
    user_id = message.from_user.id
    users[user_id] = user_id

    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start={user_id}"

    await message.answer(
        "سلام 👋\n"
        "به ربات پیام ناشناس خوش اومدی!\n\n"
        f"لینک اختصاصی تو:\n{link}\n\n"
        "این لینک رو برای دوستانت بفرست."
    )

@dp.message()
async def anonymous_message(message: types.Message):
    if not message.text:
        return

    if message.text.startswith("/start "):
        target = message.text.split(" ", 1)[1]

        if target.isdigit():
            users[message.from_user.id] = int(target)
            await message.answer("پیام ناشناست رو بنویس ✉️")
        return

    target = users.get(message.from_user.id)

    if not target:
        await message.answer("اول لینک شخص موردنظر رو باز کن.")
        return

    if target == message.from_user.id:
        await message.answer("نمی‌تونی به خودت پیام بدی!")
        return

    try:
        await bot.send_message(
            target,
            "📩 پیام ناشناس جدید:\n\n" + message.text
        )
        await message.answer("پیامت ارسال شد ✅")
    except Exception:
        await message.answer("ارسال نشد؛ طرف هنوز ربات رو فعال نکرده.")

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
      
