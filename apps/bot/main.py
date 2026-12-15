import asyncio
import logging

from aiogram import Bot, Dispatcher, F
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from pydantic import ValidationError

from core.config import Settings
from core.db import Database
from core.privacy import RouteCipher
from core.market import MarketProvider
from core.consent import parse_consent_callback

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
log = logging.getLogger("reza.bot")


def consent_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="فعال‌سازی پیام ناشناس", callback_data="consent:anonymous:on"),
            InlineKeyboardButton(text="لغو پیام ناشناس", callback_data="consent:anonymous:off"),
        ],
        [
            InlineKeyboardButton(text="فعال‌سازی اطلاعیه‌ها", callback_data="consent:broadcast:on"),
            InlineKeyboardButton(text="لغو اطلاعیه‌ها", callback_data="consent:broadcast:off"),
        ],
    ])


async def run() -> None:
    settings = Settings()
    if settings.bot_token is None:
        raise RuntimeError("BOT_TOKEN is required to run the Telegram bot")
    db = Database(settings)
    await db.connect()
    cipher = RouteCipher(settings)
    market = MarketProvider()
    bot = Bot(settings.bot_token.get_secret_value())
    dp = Dispatcher()

    @dp.message(CommandStart())
    async def start(message: Message) -> None:
        await db.ensure_user(message.from_user.id)
        payload = (message.text or "").partition(" ")[2].strip()
        if payload.startswith("to_"):
            try:
                recipient_id = int(payload[3:])
            except ValueError:
                await message.answer("لینک پیام معتبر نیست.")
                return
            if recipient_id == message.from_user.id:
                await message.answer("نمی‌توانی برای خودت پیام بفرستی.")
                return
            await db.ensure_user(message.from_user.id)
            if await db.is_blocked(message.from_user.id):
                await message.answer("دسترسی ارسال برای این حساب مسدود است.")
                return
            if not await db.consent(message.from_user.id, "anonymous"):
                await message.answer(
                    "برای ارسال پیام ناشناس، ابتدا /consent را بزن و دریافت/ارسال پیام ناشناس را فعال کن؛ "
                    "سپس دوباره لینک را باز کن.",
                    reply_markup=consent_keyboard(),
                )
                return
            if await db.is_blocked(recipient_id):
                await message.answer("ارسال به این گیرنده در دسترس نیست.")
                return
            if not await db.consent(recipient_id, "anonymous"):
                await message.answer("این کاربر هنوز دریافت پیام ناشناس را فعال نکرده است.")
                return
            if not await db.check_rate(cipher.fingerprint(message.from_user.id), settings.rate_limit_per_hour):
                await message.answer("محدودیت ارسال ساعتی پر شده است.")
                return
            await db.set_pending_recipient(message.from_user.id, recipient_id)
            await message.answer(
                "حالا پیام یا رسانه‌ات را بفرست؛ آن را به‌صورت ناشناس برای صاحب این لینک ارسال می‌کنم. "
                "برای لغو، /stop را بفرست."
            )
            return
        await message.answer(
            "سلام! به ربات پیام ناشناس خوش آمدی.\n"
            "/consent — مدیریت رضایت‌ها\n"
            "/privacy — حریم خصوصی\n"
            "/myid — لینک اختصاصی دریافت پیام\n"
            "/help — راهنمای کامل",
            reply_markup=consent_keyboard(),
        )

    @dp.message(Command("help"))
    async def help_command(message: Message) -> None:
        await message.answer(
            "راهنمای ربات\n"
            "/myid — دریافت لینک اختصاصی\n"
            "/send شناسه — انتخاب گیرنده و ارسال پیام ناشناس\n"
            "/consent — تنظیم رضایت پیام ناشناس و اطلاعیه‌ها\n"
            "/stop — توقف دریافت پیام ناشناس\n"
            "/unsubscribe — لغو اطلاعیه‌ها\n"
            "/block — مسدودسازی فرستنده با Reply به پیام\n"
            "/report — گزارش پیام با Reply به پیام\n"
            "/privacy — توضیح حریم خصوصی\n"
            "/price — مشاهده نرخ‌های بازار\n"
            "برای دریافت پیام، لینک /myid را با دیگران به اشتراک بگذار."
        )

    @dp.message(Command("myid"))
    async def myid(message: Message) -> None:
        me = await bot.get_me()
        await message.answer(
            f"لینک اختصاصی تو:\nhttps://t.me/{me.username}?start=to_{message.from_user.id}"
        )

    @dp.message(Command("consent"))
    async def consent(message: Message) -> None:
        await message.answer(
            "رضایت پیام ناشناس و اطلاعیه کانال مستقل هستند. هرکدام را جداگانه فعال کن.",
            reply_markup=consent_keyboard(),
        )

    @dp.callback_query(F.data.startswith("consent:"))
    async def consent_callback(call: CallbackQuery) -> None:
        parsed = parse_consent_callback(call.data)
        if parsed is None:
            await call.answer("درخواست نامعتبر است.", show_alert=True)
            return
        kind, state = parsed
        await db.ensure_user(call.from_user.id)
        await db.set_consent(call.from_user.id, kind, state == "on")
        await db.add_audit(call.from_user.id, f"consent_{kind}_{state}")
        await call.answer("رضایت ثبت شد." if state == "on" else "لغو شد.")
        if call.message:
            await call.message.answer("تنظیمات رضایت به‌روزرسانی شد.")

    @dp.message(Command("stop"))
    async def stop(message: Message) -> None:
        await db.ensure_user(message.from_user.id)
        await db.set_consent(message.from_user.id, "anonymous", False)
        await db.clear_pending_recipient(message.from_user.id)
        await db.add_audit(message.from_user.id, "consent_anonymous_off")
        await message.answer("رضایت پیام ناشناس لغو شد.")

    @dp.message(Command("unsubscribe"))
    async def unsubscribe(message: Message) -> None:
        await db.ensure_user(message.from_user.id)
        await db.set_consent(message.from_user.id, "broadcast", False)
        await db.add_audit(message.from_user.id, "consent_broadcast_off")
        await message.answer("دریافت اطلاعیه‌ها لغو شد.")

    @dp.message(Command("price"))
    async def price(message: Message) -> None:
        try:
            data = await market.summary()
            lines = [
                f"دلار آزاد: {data['usd_toman']:,.0f} تومان",
                f"منبع دلار: {data['usd_source']}",
                f"آخرین به‌روزرسانی: {data['usd_observed_at']}",
                "",
            ]
            for item in data["assets"]:
                change = item["change_24h_pct"]
                change_text = f"{float(change):+.2f}%" if change is not None else "ناموجود"
                lines.append(
                    f"{item['symbol']}: حدود ${item['price_usd']:,.4f} | "
                    f"{item['price_usdt']:,.4f} USDT | "
                    f"{item['price_toman']:,.0f} تومان | تغییر ۲۴ساعته: {change_text}"
                )
            await message.answer("\n".join(lines))
        except Exception:
            await message.answer("داده بازار فعلاً در دسترس نیست یا زمان آن معتبر نیست.")

    @dp.message(Command("privacy"))
    async def privacy(message: Message) -> None:
        await message.answer(
            "حریم خصوصی: متن و رسانه پیام‌ها در دیتابیس برنامه ذخیره نمی‌شوند. "
            "برای امکان پاسخ، شناسه فرستنده به‌صورت رمزگذاری‌شده و حداکثر تا "
            f"{settings.reply_route_ttl_days} روز نگهداری می‌شود. اطلاعات فنی محدود "
            "برای کنترل سوءاستفاده ثبت می‌شوند. رضایت پیام ناشناس و اطلاعیه مستقل است."
        )

    @dp.message(Command("send"))
    async def send_command(message: Message) -> None:
        await db.ensure_user(message.from_user.id)
        if await db.is_blocked(message.from_user.id):
            await message.answer("دسترسی ارسال برای این حساب مسدود است.")
            return
        if not await db.consent(message.from_user.id, "anonymous"):
            await message.answer("ابتدا /consent را بزن و رضایت پیام ناشناس را فعال کن.")
            return
        try:
            recipient_id = int((message.text or "").split(maxsplit=1)[1])
        except (ValueError, IndexError):
            await message.answer("فرمت درست: /send شناسه_گیرنده")
            return
        if recipient_id == message.from_user.id or await db.is_blocked(recipient_id):
            await message.answer("ارسال به این گیرنده ممکن نیست.")
            return
        if not await db.consent(recipient_id, "anonymous"):
            await message.answer("گیرنده هنوز دریافت پیام ناشناس را فعال نکرده است.")
            return
        if not await db.check_rate(cipher.fingerprint(message.from_user.id), settings.rate_limit_per_hour):
            await message.answer("محدودیت ارسال ساعتی پر شده است.")
            return
        await db.set_pending_recipient(message.from_user.id, recipient_id)
        await message.answer("حالا پیام یا رسانه‌ات را در پیام بعدی بفرست. این انتخاب ۱۰ دقیقه اعتبار دارد.")

    @dp.message(Command("broadcast"))
    async def admin_broadcast(message: Message) -> None:
        if message.from_user.id != settings.admin_id:
            return
        if message.chat.type != "private":
            await message.answer("برای جلوگیری از ارسال اشتباه، این دستور را فقط در گفت‌وگوی خصوصی ربات اجرا کن.")
            return
        if not message.reply_to_message:
            await message.answer(
                "برای ارسال اطلاعیه، ابتدا پیام یا رسانه موردنظر را برای ربات بفرست، "
                "سپس روی همان پیام Reply کن و /broadcast را ارسال کن. "
                "اطلاعیه فقط برای کاربرانی ارسال می‌شود که دریافت اطلاعیه را فعال کرده‌اند."
            )
            return
        confirmation = (message.text or "").partition(" ")[2].strip().lower()
        if confirmation != "confirm":
            await message.answer(
                "برای جلوگیری از ارسال اشتباهی، ابتدا پیام را بررسی کن. "
                "اگر مطمئنی، روی همان پیام Reply کن و دستور /broadcast confirm را بفرست."
            )
            return
        queued = await db.enqueue_admin_broadcast(
            message.chat.id, message.reply_to_message.message_id
        )
        if queued:
            await db.add_audit(message.from_user.id, "admin_broadcast_queued")
            await message.answer("اطلاعیه در صف ارسال قرار گرفت و فقط به کاربران دارای رضایت فعال ارسال می‌شود.")
        else:
            await message.answer("این پیام قبلاً برای ارسال ثبت شده است.")

    @dp.message(Command("addchannel"))
    async def add_channel(message: Message) -> None:
        if message.from_user.id != settings.admin_id:
            return
        try:
            channel_id = int((message.text or "").split(maxsplit=1)[1])
        except (ValueError, IndexError):
            await message.answer("فرمت: /addchannel -1001234567890")
            return
        await db.register_channel(channel_id, True)
        await db.add_audit(message.from_user.id, "broadcast_channel_enabled")
        await message.answer("کانال ثبت شد. ربات باید در آن کانال دسترسی مدیر و دریافت پست‌ها را داشته باشد.")

    @dp.message(Command("removechannel"))
    async def remove_channel(message: Message) -> None:
        if message.from_user.id != settings.admin_id:
            return
        try:
            channel_id = int((message.text or "").split(maxsplit=1)[1])
        except (ValueError, IndexError):
            await message.answer("فرمت: /removechannel -1001234567890")
            return
        await db.remove_channel(channel_id)
        await db.add_audit(message.from_user.id, "broadcast_channel_disabled")
        await message.answer("ارسال خودکار از این کانال غیرفعال شد.")

    @dp.message(Command("block"))
    async def block_sender(message: Message) -> None:
        if not message.reply_to_message:
            await message.answer("برای مسدودسازی، روی پیام ناشناس موردنظر Reply کن و /block را بفرست.")
            return
        route = await db.get_route(message.chat.id, message.reply_to_message.message_id)
        if not route:
            await message.answer("مسیر این پیام پیدا نشد یا منقضی شده است.")
            return
        try:
            blocked_id = cipher.decrypt_user_id(route)
            await db.block_user(blocked_id)
            await db.add_audit(message.from_user.id, "anonymous_sender_blocked")
            await message.answer("این فرستنده دیگر نمی‌تواند از طریق ربات برایت پیام بفرستد.")
        except Exception:
            await message.answer("مسدودسازی انجام نشد.")

    @dp.message(Command("report"))
    async def report_sender(message: Message) -> None:
        if not message.reply_to_message:
            await message.answer("برای گزارش، روی پیام ناشناس موردنظر Reply کن و /report را بفرست.")
            return
        route = await db.get_route(message.chat.id, message.reply_to_message.message_id)
        if not route:
            await message.answer("مسیر این پیام پیدا نشد یا منقضی شده است.")
            return
        try:
            report_id = await db.add_report(
                message.from_user.id, route, message.reply_to_message.message_id
            )
            await db.add_audit(message.from_user.id, "anonymous_message_reported")
            await bot.send_message(settings.admin_id, f"گزارش جدید ثبت شد. شناسه گزارش: {report_id}")
            await message.answer("گزارش ثبت شد. ممنون که اطلاع دادی.")
        except Exception:
            await message.answer("ثبت گزارش انجام نشد.")

    @dp.message(F.reply_to_message)
    async def reply_to_anonymous(message: Message) -> None:
        route = await db.get_route(message.chat.id, message.reply_to_message.message_id)
        if not route:
            raise SkipHandler
        try:
            other_user_id = cipher.decrypt_user_id(route)
            copied = await bot.copy_message(
                chat_id=other_user_id,
                from_chat_id=message.chat.id,
                message_id=message.message_id,
            )
            await db.save_route(
                other_user_id, copied.message_id,
                cipher.encrypt_user_id(message.from_user.id),
                settings.reply_route_ttl_days,
            )
            await message.reply("پاسخ ناشناس ارسال شد.")
        except Exception:
            log.warning("anonymous_reply_failed")
            await message.reply("ارسال پاسخ انجام نشد؛ ممکن است مسیر پاسخ منقضی شده باشد.")

    @dp.message(F.chat.type == "private")
    async def anonymous_message(message: Message) -> None:
        if message.from_user.id == settings.admin_id:
            return
        if await db.is_blocked(message.from_user.id):
            await message.answer("دسترسی این حساب به ارسال پیام ناشناس مسدود است.")
            return
        recipient_id = await db.get_pending_recipient(message.from_user.id)
        if recipient_id is None:
            return
        if not await db.consent(message.from_user.id, "anonymous"):
            await db.clear_pending_recipient(message.from_user.id)
            await message.answer("رضایت پیام ناشناس فعال نیست.")
            return
        if await db.is_blocked(recipient_id) or not await db.consent(recipient_id, "anonymous"):
            await db.clear_pending_recipient(message.from_user.id)
            await message.answer("ارسال به این گیرنده در دسترس نیست.")
            return
        if not await db.check_rate(cipher.fingerprint(message.from_user.id), settings.rate_limit_per_hour):
            await db.clear_pending_recipient(message.from_user.id)
            await message.answer("محدودیت ارسال ساعتی پر شده است.")
            return
        await db.clear_pending_recipient(message.from_user.id)
        try:
            copied = await bot.copy_message(
                chat_id=recipient_id,
                from_chat_id=message.chat.id,
                message_id=message.message_id,
            )
            await db.save_route(
                recipient_id, copied.message_id,
                cipher.encrypt_user_id(message.from_user.id),
                settings.reply_route_ttl_days,
            )
            await db.add_message_event(
                cipher.fingerprint(message.from_user.id),
                cipher.fingerprint(recipient_id),
                copied.message_id,
            )
            await message.answer("پیامت به‌صورت ناشناس ارسال شد.")
        except Exception:
            log.warning("anonymous_delivery_failed")
            await message.answer("ارسال انجام نشد. مطمئن شو گیرنده ربات را استارت کرده است.")

    @dp.channel_post()
    async def channel_post(message: Message) -> None:
        await db.enqueue_channel_post(message.chat.id, message.message_id)

    try:
        await dp.start_polling(
            bot,
            allowed_updates=dp.resolve_used_update_types(),
            close_bot_session=True,
        )
    finally:
        await market.close()
        await db.close()


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except ValidationError:
        log.error("Required configuration is missing or invalid; check Render environment variables.")
