"""Telegram bot entry point.

This is the initial safe bootstrap. Message routing, encrypted reply routes,
moderation, and queue-backed delivery will be added in subsequent modules.
"""
import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import Message
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    bot_token: str
    admin_id: int | None = None

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("reza_bot")

dp = Dispatcher()


@dp.message(Command("start"))
async def start(message: Message) -> None:
    await message.answer(
        "سلام! به ربات پیام ناشناس خوش آمدی.\n"
        "برای فعال‌کردن دریافت و ارسال پیام ناشناس، ابتدا دستور /consent را بخوان.\n"
        "برای توضیحات حریم خصوصی: /privacy"
    )


@dp.message(Command("consent"))
async def consent_info(message: Message) -> None:
    await message.answer(
        "با فعال‌سازی پیام ناشناس، اجازه می‌دهی پیام‌هایی که خودت ارسال می‌کنی "
        "از طریق ربات منتقل شوند. محتوای پیام نباید در پایگاه داده یا لاگ برنامه ذخیره شود.\n"
        "برای ادامه و ثبت رضایت، در نسخه بعدی دکمه تأیید صریح اضافه می‌شود. "
        "فعلاً این قابلیت هنوز فعال نیست."
    )


@dp.message(Command("privacy"))
async def privacy(message: Message) -> None:
    await message.answer(
        "حریم خصوصی: محتوای پیام‌ها و رسانه‌ها برای ذخیره‌سازی در پایگاه داده یا "
        "لاگ برنامه طراحی نشده‌اند. اطلاعات مسیریابی پاسخ باید رمزگذاری‌شده و "
        "دارای زمان انقضای کوتاه باشد. تا زمان تکمیل این کنترل‌ها، پیام حساس ارسال نکن."
    )


@dp.message(Command("stop"))
async def stop(message: Message) -> None:
    await message.answer(
        "لغو رضایت در نسخه عملیاتی هنوز پیاده‌سازی نشده است؛ "
        "تا آن زمان قابلیت ارسال پیام ناشناس فعال نیست."
    )


@dp.message(Command("unsubscribe"))
async def unsubscribe(message: Message) -> None:
    await message.answer(
        "لغو اطلاعیه‌ها در نسخه عملیاتی هنوز پیاده‌سازی نشده است؛ "
        "ارسال اطلاعیه هم هنوز فعال نیست."
    )


async def main() -> None:
    bot = Bot(token=settings.bot_token)
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
