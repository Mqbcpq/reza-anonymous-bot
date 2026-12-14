
import os
from aiohttp import web
from aiogram import Bot, Dispatcher, types
from aiogram.filters import CommandStart

TOKEN = os.getenv("BOT_TOKEN")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")
BASE_URL = os.getenv("APP_URL")

if not TOKEN or not WEBHOOK_SECRET or not BASE_URL:
    raise RuntimeError("Missing environment variables")

BASE_URL = BASE_URL.rstrip("/")
PATH = "/webhook/" + WEBHOOK_SECRET

bot = Bot(token=TOKEN)
dp = Dispatcher()
users = {}


@dp.message(CommandStart())
async def start(message: types.Message):
    user_id = message.from_user.id
    parts = (message.text or "").split(maxsplit=1)
    payload = parts[1] if len(parts) > 1 else ""

    if payload.isdigit():
        target = int(payload)

        if target == user_id:
            await message.answer("نمی‌تونی به خودت پیام بدی!")
            return

        users[user_id] = target
        await message.answer("پیام ناشناست رو بنویس ✉️")
        return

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

    target = users.get(message.from_user.id)

    if not target or target == message.from_user.id:
        await message.answer("اول لینک شخص موردنظر رو باز کن.")
        return

    try:
        await bot.send_message(
            target,
            "📩 پیام ناشناس جدید:\n\n" + message.text
        )
        await message.answer("پیامت ارسال شد ✅")
    except Exception:
        await message.answer(
            "ارسال نشد؛ طرف هنوز ربات رو فعال نکرده."
        )


async def health(request):
    return web.Response(text="Bot is running")


async def webhook(request):
    if request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token"
    ) != WEBHOOK_SECRET:
        raise web.HTTPUnauthorized()

    try:
        data = await request.json()
        update = types.Update.model_validate(
            data, context={"bot": bot}
        )
        await dp.feed_update(bot, update)
    except Exception:
        raise web.HTTPBadRequest()

    return web.Response(text="OK")


async def startup(app):
    await bot.set_webhook(
        url=f"{BASE_URL}{PATH}",
        secret_token=WEBHOOK_SECRET
    )


async def cleanup(app):
    await bot.session.close()


app = web.Application()
app.router.add_get("/", health)
app.router.add_post(PATH, webhook)
app.on_startup.append(startup)
app.on_cleanup.append(cleanup)


if __name__ == "__main__":
    web.run_app(
        app,
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8080"))
    )
