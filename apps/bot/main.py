import asyncio
import logging
import time

from aiogram import Bot, Dispatcher, F
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from pydantic import ValidationError

from core.config import Settings
from core.db import Database
from core.privacy import RouteCipher
from core.market import MarketProvider
from core.ai import generate_reply, generate_vision_reply
from core.artifacts import is_image_request, is_image_edit_request, is_file_request, requested_file_name, make_text_file, generate_image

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
    # Keep only each sender's latest image briefly so a follow-up text can edit it.
    recent_images: dict[int, tuple[bytes, str, float]] = {}

    @dp.message(CommandStart())
    async def start(message: Message) -> None:
        await db.ensure_user(message.from_user.id)
        # This bot accepts anonymous messages for the configured owner only.
        if message.from_user.id == settings.admin_id:
            await message.answer(
                "پنل صاحب ربات فعال است. این ربات ناشناس نیست و مشخصات عمومی فرستنده را به تو نشان می‌دهد.\n"
                "دستیار هوش مصنوعی به‌صورت پیش‌فرض فعال است و نیازی به /ai_on ندارد. اگر در یک گفتگو دستی پاسخ بدهی، AI همان گفتگو موقتاً متوقف می‌شود؛ برای فعال‌سازی دوباره روی پیام همان مخاطب Reply کن و /ai_resume را بفرست."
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
            "دستیار هوش مصنوعی به‌صورت پیش‌فرض فعال است؛ متن پیام‌ها و عکس‌هایی که برای تحلیل یا ویرایش می‌فرستید، برای سرویس هوش مصنوعی NVIDIA ارسال می‌شوند. اطلاعات حساب شما برای مدل ارسال نمی‌شود.\n"\
            "همچنین اطلاعیه‌های مدیریتی برای کاربران ثبت‌شده ارسال می‌شود.\nلطفاً پیام خود را مجدداً ارسال کنید."
        )
        await db.set_pending_recipient(message.from_user.id, settings.admin_id)
        await message.answer(
            "حالا متن، عکس، ویدئو، ویس، پیام صوتی، فایل یا سند بفرست؛ فقط صاحب ربات آن را دریافت می‌کند. "
            "برای لغو، /stop را بفرست."
        )



    @dp.message(Command("ai_on"))
    async def ai_on(message: Message) -> None:
        if message.from_user.id != settings.admin_id:
            return
        if not settings.ai_api_key:
            await message.answer(
                "برای فعال‌سازی، ابتدا AI_API_KEY را در بخش Secrets سرویس اجراکننده (GitHub Actions یا Render) ثبت کن. "
                "کلید را داخل چت یا GitHub قرار نده."
            )
            return
        await message.answer("هوش مصنوعی به‌صورت پیش‌فرض فعال است؛ نیازی به /ai_on نیست.")

    @dp.message(Command("ai_off"))
    async def ai_off(message: Message) -> None:
        if message.from_user.id != settings.admin_id:
            return
        await message.answer("خاموش‌کردن سراسری AI حذف شده است. برای توقف AI فقط در یک گفتگو، دستی به همان کاربر Reply بده.")

    @dp.message(Command("ai_status"))
    async def ai_status(message: Message) -> None:
        if message.from_user.id != settings.admin_id:
            return
        await message.answer(
            "وضعیت AI: فعال به‌صورت پیش‌فرض\n"
            f"کلید API: {'تنظیم شده' if settings.ai_api_key else 'تنظیم نشده'}"
        )

    @dp.message(Command("my_ai_status"))
    async def my_ai_status(message: Message) -> None:
        if message.from_user.id == settings.admin_id:
            await message.answer("برای مدیریت AI مخاطبان، از پاسخ دستی یا /ai_resume استفاده کن.")
            return
        disabled = await db.ai_is_disabled_for(message.from_user.id)
        owner_paused = await db.ai_is_paused_for(message.from_user.id)
        if disabled:
            status = "هوش مصنوعی را برای پیام‌هایت خاموش کرده‌ای."
        elif owner_paused:
            status = "تنظیم شخصی تو روشن است، اما پاسخ‌گویی این گفتگو با پاسخ دستی صاحب ربات موقتاً متوقف شده؛ صاحب ربات باید با Reply و دستور /ai_resume آن را فعال کند."
        elif not settings.ai_api_key:
            status = "تنظیم شخصی تو روشن است، اما سرویس AI به‌دلیل تنظیم‌نشدن کلید API در دسترس نیست."
        else:
            status = "پاسخ‌گویی هوش مصنوعی برای پیام‌های تو روشن است."
        await message.answer(status)

    @dp.message(Command("my_ai_off"))
    async def my_ai_off(message: Message) -> None:
        if message.from_user.id == settings.admin_id:
            return
        await db.ensure_user(message.from_user.id)
        await db.set_ai_consent(message.from_user.id, False)
        recent_images.pop(message.from_user.id, None)
        await db.add_audit(message.from_user.id, "user_ai_disabled")
        await message.answer(
            "هوش مصنوعی برای پیام‌های تو خاموش شد. پیام‌ها همچنان طبق توضیح حریم خصوصی برای صاحب ربات ارسال می‌شوند. "
            "برای روشن‌کردن دوباره /my_ai_on را بفرست."
        )

    @dp.message(Command("my_ai_on"))
    async def my_ai_on(message: Message) -> None:
        if message.from_user.id == settings.admin_id:
            return
        await db.ensure_user(message.from_user.id)
        await db.set_ai_consent(message.from_user.id, True)
        await db.add_audit(message.from_user.id, "user_ai_enabled")
        if await db.ai_is_paused_for(message.from_user.id):
            await message.answer(
                "تنظیم شخصی AI روشن شد؛ اما صاحب ربات قبلاً در این گفتگو پاسخ دستی داده و AI را متوقف کرده است. "
                "برای فعال‌شدن پاسخ خودکار، صاحب ربات باید روی پیام تو Reply کند و /ai_resume بفرستد."
            )
        elif not settings.ai_api_key:
            await message.answer("تنظیم شخصی AI روشن شد، اما سرویس تا زمان تنظیم AI_API_KEY در دسترس نیست.")
        else:
            await message.answer("پاسخ‌گویی هوش مصنوعی برای پیام‌های تو دوباره روشن شد.")

    @dp.message(Command("ai_resume"))
    async def ai_resume(message: Message) -> None:
        if message.from_user.id != settings.admin_id:
            return
        if not message.reply_to_message:
            await message.answer("برای فعال‌کردن دوباره AI، روی پیام همان مخاطب Reply کن و /ai_resume را بفرست.")
            return
        route = await db.get_route(message.chat.id, message.reply_to_message.message_id)
        if not route:
            await message.answer("مسیر این گفتگو پیدا نشد یا منقضی شده است.")
            return
        try:
            user_id = cipher.decrypt_user_id(route)
            await db.resume_ai_for_user(user_id)
            await message.answer("پاسخ‌گویی AI برای این گفتگو دوباره فعال شد.")
        except Exception:
            await message.answer("فعال‌سازی دوباره انجام نشد.")

    @dp.message(Command("help"))
    async def help_command(message: Message) -> None:
        await message.answer(
            "راهنمای ربات\n"
            "/myid — دریافت لینک عمومی ربات برای پیام به صاحب ربات\n"
            "/send — آماده‌سازی ارسال پیام ناشناس به صاحب ربات\n"
            "/stop — توقف حالت ارسال پیام\n"
            "/block — مسدودسازی فرستنده با Reply به پیام\n"
            "/report — گزارش پیام با Reply به پیام\n"
            "/privacy — توضیح حریم خصوصی\n"
            "/my_ai_status — وضعیت هوش مصنوعی برای پیام‌های خودت\n"
            "/my_ai_off — خاموش‌کردن AI برای پیام‌های خودت\n"
            "/my_ai_on — روشن‌کردن دوباره AI برای پیام‌های خودت\n"
            "ارسال متن، عکس، ویدئو، ویس، پیام صوتی، فایل و سند پشتیبانی می‌شود.\n"
            "/ai_resume — فعال‌کردن دوباره AI در گفتگوی انتخاب‌شده (فقط صاحب ربات)\n"
            "/price — مشاهده نرخ‌های بازار\n"
            "پیام‌ها همراه اطلاعات عمومی حساب فرستنده فقط برای صاحب ربات ارسال می‌شوند؛ لینک /myid را به اشتراک بگذار."
        )

    @dp.message(Command("myid"))
    async def myid(message: Message) -> None:
        me = await bot.get_me()
        await message.answer(
            f"لینک عمومی دریافت پیام برای صاحب ربات:\nhttps://t.me/{me.username}"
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
            "متن و رسانه پیام‌ها در دیتابیس برنامه ذخیره نمی‌شوند؛ شناسه لازم برای پاسخ به‌صورت "
            f"رمزگذاری‌شده و حداکثر تا {settings.reply_route_ttl_days} روز نگهداری می‌شود.\n"
            "ارسال متن، عکس، ویدئو، ویس، پیام صوتی، فایل و سند پشتیبانی می‌شود. متن‌ها و عکس‌های ارسالی برای پاسخ‌گویی یا ویرایش، به سرویس هوش مصنوعی NVIDIA فرستاده می‌شوند. "
            "نام و شناسه حساب شما برای مدل ارسال نمی‌شود. با /my_ai_off می‌توانی پردازش هوش مصنوعی پیام‌هایت را متوقف کنی؛ /my_ai_on آن را دوباره فعال می‌کند."
        )

    @dp.message(Command("send"))
    async def send_command(message: Message) -> None:
        await db.ensure_user(message.from_user.id)
        if await db.is_blocked(message.from_user.id):
            await message.answer("دسترسی ارسال برای این حساب مسدود است.")
            return
        await db.set_pending_recipient(message.from_user.id, settings.admin_id)
        await message.answer("حالا متن، عکس، ویدئو، ویس، پیام صوتی، فایل یا سند بفرست؛ فقط صاحب ربات آن را دریافت می‌کند.")

    @dp.message(Command("stop"))
    async def stop_command(message: Message) -> None:
        if message.from_user.id == settings.admin_id:
            return
        await db.clear_pending_recipient(message.from_user.id)
        recent_images.pop(message.from_user.id, None)
        await message.answer("حالت ارسال متوقف شد. برای ارسال دوباره /send را بفرست.")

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
            await db.pause_ai_for_user(other_user_id)
            await db.save_route(
                other_user_id, copied.message_id,
                cipher.encrypt_user_id(message.from_user.id),
                settings.reply_route_ttl_days,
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
                "صاحب ربات، ارسال می‌شود. شماره تلفن و ایمیل شما به‌طور خودکار دریافت نمی‌شود.\n"\
                "دستیار هوش مصنوعی به‌صورت پیش‌فرض فعال است؛ متن پیام‌ها و عکس‌هایی که برای تحلیل یا ویرایش می‌فرستید، برای سرویس هوش مصنوعی NVIDIA ارسال می‌شوند. اطلاعات حساب شما برای مدل ارسال نمی‌شود.\nلطفاً پیام خود را مجدداً ارسال کنید."
            )
            await db.add_audit(message.from_user.id, "identity_notice_seen")
            await db.set_pending_recipient(message.from_user.id, settings.admin_id)
            await message.answer("حالا برای ارسال پیام، آن را دوباره بفرست؛ برای توقف /stop را ارسال کن.")
            return
        recipient_id = await db.get_pending_recipient(message.from_user.id)
        if recipient_id is None:
            await message.answer("حالت ارسال فعال نیست. برای شروع /send را بفرست؛ برای توقف هر زمان /stop را ارسال کن.")
            return
        if await db.is_blocked(recipient_id):
            await message.answer("ارسال پیام در حال حاضر در دسترس نیست.")
            return
        sender_fingerprint = cipher.fingerprint(message.from_user.id)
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
                sender_fingerprint,
                cipher.fingerprint(recipient_id),
                copied.message_id,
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
                f"{username} · <code>{message.from_user.id}</code>"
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
            request_text = message.text or message.caption or ""
            ai_ready = (
                (bool(request_text) or bool(message.photo))
                and not await db.ai_is_paused_for(message.from_user.id)
                and not await db.ai_is_disabled_for(message.from_user.id)
                and bool(settings.ai_api_key)
            )
            if ai_ready and message.photo:
                try:
                    telegram_file = await bot.get_file(message.photo[-1].file_id)
                    photo_stream = await bot.download_file(telegram_file.file_path)
                    photo_bytes = photo_stream.getvalue() if hasattr(photo_stream, "getvalue") else photo_stream.read()
                    mime_type = "image/jpeg"
                    recent_images[message.from_user.id] = (photo_bytes, mime_type, time.monotonic())
                    if is_image_edit_request(request_text):
                        image_key = (
                            settings.image_api_key.get_secret_value()
                            if settings.image_api_key
                            else settings.ai_api_key.get_secret_value()
                        )
                        edited = await generate_image(
                            settings.image_api_url,
                            image_key,
                            request_text or "حسّن الصورة بشكل طبيعي مع الحفاظ على محتواها الأساسي.",
                            image_bytes=photo_bytes,
                            mime_type=mime_type,
                        )
                        await bot.send_photo(message.from_user.id, edited, caption="نسخه ویرایش‌شده آماده شد 🎨")
                        recent_images.pop(message.from_user.id, None)
                    else:
                        vision_answer = await generate_vision_reply(
                            settings, photo_bytes, mime_type,
                            request_text or "این عکس چه چیزی را نشان می‌دهد؟"
                        )
                        await bot.send_message(message.from_user.id, vision_answer)
                except Exception as exc:
                    log.exception("photo_ai_processing_failed")
                    error_detail = str(exc).lower()
                    if "http 503" in error_detail and "content safety screening" in error_detail:
                        sender_notice = (
                            "سرویس بررسی عکس فعلاً از سمت ارائه‌دهنده در دسترس نیست. "
                            "پیامت به مدیر ربات رسیده؛ لطفاً کمی بعد دوباره عکس را بفرست."
                        )
                    else:
                        sender_notice = (
                            "پردازش عکس فعلاً انجام نشد. پیامت به مدیر ربات رسیده؛ "
                            "لطفاً کمی بعد دوباره تلاش کن."
                        )
                    await bot.send_message(message.from_user.id, sender_notice)
                    try:
                        await bot.send_message(
                            settings.admin_id,
                            f"⚠️ پردازش عکس ناموفق بود: {type(exc).__name__}: {str(exc)[:500]}",
                            reply_to_message_id=copied.message_id,
                        )
                    except Exception:
                        log.warning("photo_failure_admin_notice_delivery_failed")
            elif (
                ai_ready
                and request_text
                and is_image_edit_request(request_text)
                and message.from_user.id in recent_images
                and time.monotonic() - recent_images[message.from_user.id][2] < 900
            ):
                try:
                    original_bytes, original_mime, _saved_at = recent_images[message.from_user.id]
                    image_key = (
                        settings.image_api_key.get_secret_value()
                        if settings.image_api_key
                        else settings.ai_api_key.get_secret_value()
                    )
                    edited = await generate_image(
                        settings.image_api_url, image_key, request_text,
                        image_bytes=original_bytes, mime_type=original_mime,
                    )
                    await bot.send_photo(message.from_user.id, edited, caption="نسخه ویرایش‌شده آماده شد 🎨")
                    recent_images.pop(message.from_user.id, None)
                except Exception as exc:
                    log.exception("followup_image_edit_failed")
                    await bot.send_message(
                        message.from_user.id,
                        "ویرایش عکس فعلاً انجام نشد. لطفاً دوباره درخواستت را بفرست."
                    )
            elif ai_ready and is_image_request(request_text):
                try:
                    image_key = (
                        settings.image_api_key.get_secret_value()
                        if settings.image_api_key
                        else settings.ai_api_key.get_secret_value()
                    )
                    photo = await generate_image(
                        settings.image_api_url,
                        image_key,
                        request_text,
                    )
                    await bot.send_photo(message.from_user.id, photo, caption="تصویر ساخته شد 🎨")
                except Exception as exc:
                    log.exception("image_generation_failed")
                    user_message = "ساخت تصویر فعلاً انجام نشد. لطفاً کمی بعد دوباره امتحان کن."
                    await bot.send_message(message.from_user.id, user_message)
                    try:
                        await bot.send_message(
                            settings.admin_id,
                            f"⚠️ ساخت تصویر ناموفق بود: {type(exc).__name__}: {str(exc)[:500]}",
                            reply_to_message_id=copied.message_id,
                        )
                    except Exception:
                        log.warning("image_failure_admin_notice_delivery_failed")
            elif ai_ready and is_file_request(request_text):
                try:
                    file_prompt = (
                        "برای درخواست زیر محتوای کامل و آماده استفاده فایل را تولید کن. "
                        "فقط محتوای فایل را در پاسخ قرار بده؛ مقدمه و توضیح اضافه ننویس.\n\n"
                        + request_text[:5000]
                    )
                    file_text, needs_owner = await generate_reply(
                        settings, file_prompt, conversation_id=message.from_user.id
                    )
                    if needs_owner:
                        await bot.send_message(
                            message.from_user.id,
                            "برای آماده‌کردن این فایل، مدیر ربات باید درخواست را بررسی کند.",
                        )
                    else:
                        document = make_text_file(file_text, requested_file_name(request_text))
                        await bot.send_document(
                            message.from_user.id, document, caption="فایلت آماده شد 📎"
                        )
                except Exception as exc:
                    log.exception("file_generation_failed")
                    await bot.send_message(
                        message.from_user.id,
                        "ساخت فایل فعلاً انجام نشد. لطفاً درخواستت را دوباره یا ساده‌تر بنویس.",
                    )
                    try:
                        await bot.send_message(
                            settings.admin_id,
                            f"⚠️ ساخت فایل ناموفق بود: {type(exc).__name__}: {str(exc)[:500]}",
                            reply_to_message_id=copied.message_id,
                        )
                    except Exception:
                        log.warning("file_failure_admin_notice_delivery_failed")
            elif ai_ready and request_text:
                try:
                    ai_text, needs_owner = await generate_reply(
                        settings, request_text, conversation_id=message.from_user.id
                    )
                    if needs_owner:
                        await bot.send_message(
                            settings.admin_id,
                            "⚠️ این پیام به تصمیم یا پاسخ مستقیم تو نیاز دارد؛ AI پاسخی برای مخاطب نفرستاد.",
                            reply_to_message_id=copied.message_id,
                        )
                        await bot.send_message(
                            message.from_user.id,
                            "پیامت دریافت شد و برای بررسی به مدیر ربات ارجاع داده شد.",
                        )
                    else:
                        await bot.send_message(
                            message.from_user.id,
                            ai_text,
                        )
                except Exception as exc:
                    log.exception("ai_reply_failed")
                    # Include a bounded diagnostic for the owner so provider errors
                    # are actionable; never include request headers or API secrets.
                    diagnostic = f"{type(exc).__name__}: {str(exc)[:700]}"
                    try:
                        await bot.send_message(
                            settings.admin_id,
                            "⚠️ پاسخ خودکار AI ساخته نشد. علت فنی:\n" + diagnostic,
                            reply_to_message_id=copied.message_id,
                        )
                    except Exception:
                        log.exception("ai_failure_admin_notice_delivery_failed")
                    try:
                        await bot.send_message(
                            message.from_user.id,
                            "پیامت دریافت شد، اما پاسخ خودکار هوش مصنوعی موقتاً در دسترس نیست. پیام تو به مدیر ربات رسیده است.",
                        )
                    except Exception:
                        log.exception("ai_failure_sender_notice_delivery_failed")
            # Successful delivery stays silent when AI is not opted in or enabled.
        except Exception as exc:
            # Keep the sender-facing message generic, but retain the real failure
            # and notify the owner so delivery/API/database issues are diagnosable.
            log.exception("anonymous_delivery_failed")
            try:
                await bot.send_message(
                    settings.admin_id,
                    "⚠️ خطای ارسال پیام ناشناس:\n"
                    + f"{type(exc).__name__}: {str(exc)[:700]}",
                )
            except Exception:
                log.exception("anonymous_delivery_admin_diagnostic_failed")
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
