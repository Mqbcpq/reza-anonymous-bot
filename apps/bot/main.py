import asyncio
import logging

from aiogram import Bot, Dispatcher, F
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.filters import Command, CommandStart
from aiogram.types import Message
from pydantic import ValidationError

from core.config import Settings
from core.db import Database
from core.privacy import RouteCipher
from core.market import MarketProvider

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
log = logging.getLogger("reza.bot")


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
        # This bot accepts anonymous messages for the configured owner only.
        if message.from_user.id == settings.admin_id:
            await message.answer(
                "پنل صاحب ربات فعال است. این ربات دیگر ناشناس نیست؛ فرستنده پیش از ارسال از نمایش اطلاعات عمومی حساب تلگرامش به تو مطلع می‌شود."
            )
            return
        if await db.is_blocked(message.from_user.id):
            await message.answer("دسترسی ارسال برای این حساب مسدود است.")
            return
        await db.add_audit(message.from_user.id, "identity_notice_seen")
        await message.answer(
            "توجه 🖌️\nبرای حفظ امنیت و شفافیت، مشخصات عمومی حساب کاربری شما (نام نمایشی، "
            "نام کاربری در صورت وجود، شناسه عددی و لینک پروفایل تلگرام) همراه پیام برای من، "
            "صاحب ربات، ارسال می‌شود. شماره تلفن و ایمیل شما به‌طور خودکار دریافت نمی‌شود.\n"\
            "اطلاعیه‌های مدیریتی برای کاربران ثبت‌شده ارسال می‌شود؛ هر زمان بخواهید می‌توانید از تنظیمات خاموششان کنید.\nلطفاً پیام خود را مجدداً ارسال کنید."
        )
        if not await db.check_rate(cipher.fingerprint(message.from_user.id), settings.rate_limit_per_hour):
            await message.answer("محدودیت ارسال ساعتی پر شده است.")
            return
        await db.set_pending_recipient(message.from_user.id, settings.admin_id)
        await message.answer(
            "حالا پیام یا رسانه‌ات را بفرست؛ فقط صاحب ربات آن را دریافت می‌کند. "
            "برای لغو، /stop را بفرست."
        )

    @dp.message(Command("help"))
    async def help_command(message: Message) -> None:
        await message.answer(
            "راهنمای ربات\n"
            "/myid — دریافت لینک عمومی ربات برای پیام به صاحب ربات\n"
            "/send — آماده‌سازی ارسال پیام به صاحب ربات\n"
            "/block — مسدودسازی فرستنده با Reply به پیام\n"
            "/report — گزارش پیام با Reply به پیام\n"
            "/privacy — توضیح حریم خصوصی\n"
            "/ticket — پیگیری آخرین درخواست\n"
            "/preferences — تنظیمات اعلان‌ها\n"
            "/announcements on|off — روشن/خاموش کردن اطلاعیه‌ها\n"
            "/price — مشاهده نرخ‌های بازار\n"
            "پیام‌ها همراه اطلاعات عمومی حساب فرستنده فقط برای صاحب ربات ارسال می‌شوند؛ لینک /myid را به اشتراک بگذار."
        )

    @dp.message(Command("myid"))
    async def myid(message: Message) -> None:
        me = await bot.get_me()
        await message.answer(
            f"لینک عمومی دریافت پیام برای صاحب ربات:\nhttps://t.me/{me.username}"
        )

    @dp.message(Command("preferences"))
    async def preferences(message: Message) -> None:
        await db.ensure_user(message.from_user.id)
        prefs = await db.get_user_preferences(message.from_user.id)
        announcements = "خاموش" if prefs["announcement_opt_out"] else "روشن"
        await message.answer(
            f"تنظیمات فعلی\nاطلاعیه‌های مدیریتی: {announcements}\n"
            "برای تغییر: /announcements off یا /announcements on"
        )

    @dp.message(Command("announcements"))
    async def set_announcements(message: Message) -> None:
        await db.ensure_user(message.from_user.id)
        choice = (message.text or "").partition(" ")[2].strip().lower()
        if choice not in {"on", "off"}:
            await message.answer("روش استفاده: /announcements on یا /announcements off")
            return
        opted_out = choice == "off"
        await db.set_announcement_opt_out(message.from_user.id, opted_out)
        await db.add_audit(message.from_user.id, "announcement_opt_out" if opted_out else "announcement_opt_in")
        state = "خاموش شد؛ اطلاعیه‌های بعدی برایت ارسال نمی‌شوند." if opted_out else "روشن شد؛ اطلاعیه‌های مدیریتی را دریافت می‌کنی."
        await message.answer(state)

    @dp.message(Command("ticket"))
    async def ticket_status(message: Message) -> None:
        if message.from_user.id == settings.admin_id:
            await message.answer("برای مشاهده فهرست مکالمه‌ها از پنل مدیریتی استفاده کن.")
            return
        item = await db.user_latest_conversation(message.from_user.id)
        if item is None:
            await message.answer("هنوز درخواستی ثبت نکرده‌ای. برای شروع، /send را بفرست.")
            return
        status_labels = {"open": "در انتظار بررسی", "pending": "در حال پیگیری",
                         "resolved": "پاسخ داده شده", "closed": "بسته شده"}
        await message.answer(
            f"شناسه پیگیری: {item['public_ref']}\n"
            f"وضعیت: {status_labels.get(item['status'], item['status'])}\n"
            f"تعداد پیام‌های ثبت‌شده: {item['message_count']}"
        )

    @dp.message(Command("unsubscribe"))
    async def obsolete_unsubscribe(message: Message) -> None:
        await message.answer("این دستور دیگر فعال نیست.")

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
            "حریم خصوصی: این ربات ناشناس نیست. صاحب ربات نام نمایشی، نام کاربری در صورت وجود، "
            "شناسه عددی و لینک پروفایل عمومی فرستنده را می‌بیند. شماره تلفن و ایمیل خودکار دریافت نمی‌شود. "
            "متن و رسانه پیام‌ها در دیتابیس برنامه ذخیره نمی‌شوند؛ فقط فراداده‌ای مانند نوع پیام، زمان، "
            "وضعیت و شناسه پیگیری مکالمه نگهداری می‌شود. شناسه لازم برای پاسخ به‌صورت "
            f"رمزگذاری‌شده و حداکثر تا {settings.reply_route_ttl_days} روز نگهداری می‌شود. "
            "دریافت اطلاعیه‌ها اختیاری است و با /announcements off غیرفعال می‌شود."
        )

    @dp.message(Command("send"))
    async def send_command(message: Message) -> None:
        await db.ensure_user(message.from_user.id)
        if await db.is_blocked(message.from_user.id):
            await message.answer("دسترسی ارسال برای این حساب مسدود است.")
            return
        if not await db.check_rate(cipher.fingerprint(message.from_user.id), settings.rate_limit_per_hour):
            await message.answer("محدودیت ارسال ساعتی پر شده است.")
            return
        await db.set_pending_recipient(message.from_user.id, settings.admin_id)
        await message.answer("حالا پیام یا رسانه‌ات را بفرست؛ فقط صاحب ربات آن را دریافت می‌کند.")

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
                "اطلاعیه برای همه کاربران ثبت‌شده ارسال می‌شود."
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
            await message.answer("اطلاعیه در صف ارسال قرار گرفت و برای همه کاربران ثبت‌شده ارسال می‌شود.")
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
        # Only the bot owner may use Reply to choose which anonymous sender receives a response.
        # Replies from other users are treated as ordinary anonymous messages by the next handler.
        if message.from_user.id != settings.admin_id:
            raise SkipHandler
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
            await db.mark_conversation_replied(
                other_user_id, message.from_user.id, message.from_user.id
            )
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
        # Existing users must see the identity disclosure once before any message is forwarded.
        if not await db.identity_notice_seen(message.from_user.id):
            await message.answer(
                "توجه 🖌️\nبرای حفظ امنیت و شفافیت، مشخصات عمومی حساب کاربری شما (نام نمایشی، "
                "نام کاربری در صورت وجود، شناسه عددی و لینک پروفایل تلگرام) همراه پیام برای من، "
                "صاحب ربات، ارسال می‌شود. شماره تلفن و ایمیل شما به‌طور خودکار دریافت نمی‌شود.\nلطفاً پیام خود را مجدداً ارسال کنید."
            )
            await db.add_audit(message.from_user.id, "identity_notice_seen")
            return
        recipient_id = settings.admin_id
        if await db.is_blocked(recipient_id):
            await message.answer("ارسال پیام در حال حاضر در دسترس نیست.")
            return
        if not await db.check_rate(cipher.fingerprint(message.from_user.id), settings.rate_limit_per_hour):
            await db.clear_pending_recipient(message.from_user.id)
            await message.answer("محدودیت ارسال ساعتی پر شده است.")
            return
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
            ticket_ref = await db.record_inbound_conversation_message(
                message.from_user.id, recipient_id, copied.message_id, message.content_type
            )
            # Keep sender details compact and attached to the forwarded message.
            import html

            display_name = html.escape(message.from_user.full_name)
            username = (
                f" · @{html.escape(message.from_user.username)}"
                if message.from_user.username
                else ""
            )
            identity_text = (
                f'👤 <a href="tg://user?id={message.from_user.id}">{display_name}</a>'
                f"{username} · <code>{message.from_user.id}</code>\n"
                f"🎫 پیگیری: <code>{ticket_ref}</code>"
            )
            try:
                await bot.send_message(
                    settings.admin_id,
                    identity_text,
                    parse_mode="HTML",
                    reply_to_message_id=copied.message_id,
                )
            except Exception:
                log.warning("sender_identity_notice_delivery_failed")
            # Successful delivery stays silent to the sender.
        except Exception:
            log.warning("anonymous_delivery_failed")
            await message.answer("ارسال انجام نشد. کمی بعد دوباره تلاش کن.")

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
