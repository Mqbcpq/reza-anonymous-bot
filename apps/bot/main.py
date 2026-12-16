import asyncio
import logging
import json
from datetime import datetime, timezone

from aiogram import Bot, Dispatcher, F
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.filters import Command, CommandStart
from aiogram.types import BufferedInputFile, Message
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
    await db.ensure_owner_admin(settings.admin_id)
    cipher = RouteCipher(settings)
    market = MarketProvider()
    bot = Bot(settings.bot_token.get_secret_value())
    dp = Dispatcher()

    @dp.message(CommandStart())
    async def start(message: Message) -> None:
        await db.ensure_user(message.from_user.id)
        start_payload = (message.text or "").partition(" ")[2].strip()
        if start_payload.startswith("ref_") and start_payload[4:].isdigit():
            await db.record_referral(int(start_payload[4:]), message.from_user.id, start_payload[:32])
        # User identity is disclosed to the owner and any explicitly authorized support admins.
        if await db.admin_role(message.from_user.id):
            await message.answer(
                "دسترسی مدیریتی فعال است. این ربات ناشناس نیست؛ اطلاعات عمومی فرستنده برای صاحب ربات و مدیران پشتیبانی مجاز ارسال می‌شود."
            )
            return
        if await db.is_blocked(message.from_user.id):
            await message.answer("دسترسی ارسال برای این حساب مسدود است.")
            return
        await db.add_audit(message.from_user.id, f"identity_notice_v{await db.current_identity_notice_version()}_seen")
        await message.answer(
            "توجه 🖌️\nبرای حفظ امنیت و شفافیت، مشخصات عمومی حساب کاربری شما (نام نمایشی، "
            "نام کاربری در صورت وجود، شناسه عددی و لینک پروفایل تلگرام) همراه پیام برای صاحب ربات "
            "و مدیران پشتیبانی مجاز ارسال می‌شود. شماره تلفن و ایمیل شما به‌طور خودکار دریافت نمی‌شود.\n"\
            "اطلاعیه‌های مدیریتی برای کاربران ثبت‌شده ارسال می‌شود؛ هر زمان بخواهید می‌توانید از تنظیمات خاموششان کنید.\nلطفاً پیام خود را مجدداً ارسال کنید."
        )
        if not await db.check_rate(cipher.fingerprint(message.from_user.id), settings.rate_limit_per_hour):
            await message.answer("محدودیت ارسال ساعتی پر شده است.")
            return
        await db.set_pending_recipient(message.from_user.id, settings.admin_id)
        await message.answer(
            "حالا پیام یا رسانه‌ات را بفرست؛ صاحب ربات و مدیران مجاز آن را دریافت می‌کنند. "
            "برای لغو، /stop را بفرست."
        )

    @dp.message(Command("help"))
    async def help_command(message: Message) -> None:
        await message.answer(
            "راهنمای ربات\n"
            "/myid — دریافت لینک عمومی ربات برای ارسال پیام\n"
            "/send — آماده‌سازی ارسال پیام به صاحب ربات\n"
            "/block — مسدودسازی فرستنده با Reply به پیام\n"
            "/report — گزارش پیام با Reply به پیام\n"
            "/privacy — توضیح حریم خصوصی\n"
            "/ticket — پیگیری آخرین درخواست\n"
            "/preferences — تنظیمات اعلان‌ها\n"
            "/announcements on|off — روشن/خاموش کردن اطلاعیه‌ها\n"
            "/saved — مدیریت پاسخ‌های آماده مدیر\n"
            "/admins — فهرست مدیران (فقط مالک)\n"
            "/admin_add ID role — افزودن مدیر\n"
            "/admin_remove ID — حذف دسترسی مدیر\n"
            "/admin_notifications — اعلان‌های مدیران\n"
            "/admin_email ID email — اتصال حساب OAuth مدیر\n"
            "/schedule — زمان‌بندی اطلاعیه با Reply و زمان ISO\n"
            "/feedback 1..5 — ثبت بازخورد\n"
            "/poll question | option1 | option2 — نظرسنجی\n"
            "/polls — وضعیت نظرسنجی‌ها\n"
            "/language fa|en — انتخاب زبان\n"
            "/profile — پروفایل و وضعیت درخواست‌ها\n"
            "/data_export — دریافت نسخه اطلاعات ذخیره‌شده\n"
            "/delete_data — درخواست حذف اطلاعات شخصی\n"
            "/referral — ساخت لینک دعوت اختصاصی\n"
            "/notifications — مرکز اعلان‌ها\n"
            "/stop — لغو ارسال پیام\n"
            "/price — مشاهده نرخ‌های بازار\n"
            "پیام‌ها همراه اطلاعات عمومی حساب فرستنده برای صاحب ربات و مدیران مجاز ارسال می‌شوند؛ لینک /myid را به اشتراک بگذار."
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
            f"زبان: {prefs['language']}\nاعلان پاسخ: {'روشن' if prefs['reply_notifications'] else 'خاموش'}\n"
            "برای تغییر: /announcements off|on و /reply_notifications off|on"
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
        if await db.admin_role(message.from_user.id):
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

    @dp.message(Command("stop"))
    async def stop_sending(message: Message) -> None:
        await db.clear_pending_recipient(message.from_user.id)
        await message.answer("فرآیند ارسال لغو شد. هر زمان خواستی دوباره /send را بفرست.")

    @dp.message(Command("language"))
    async def set_language(message: Message) -> None:
        choice = (message.text or "").partition(" ")[2].strip().lower()
        if choice not in {"fa", "en"}:
            await message.answer("روش استفاده: /language fa یا /language en")
            return
        await db.ensure_user(message.from_user.id)
        await db.set_user_language(message.from_user.id, choice)
        await message.answer("زبان فارسی ذخیره شد." if choice == "fa" else "English preference saved. Some bot messages are still Persian during rollout.")

    @dp.message(Command("poll"))
    async def create_poll(message: Message) -> None:
        if settings.staging_mode:
            await message.answer("ارسال نظرسنجی در حالت آزمایشی غیرفعال است.")
            return
        if await db.admin_role(message.from_user.id) not in {"owner", "supervisor"}:
            return
        parts = (message.text or "").partition(" ")[2].split("|")
        if len(parts) < 3 or len(parts) > 11:
            await message.answer("روش استفاده: /poll سوال | گزینه اول | گزینه دوم (۲ تا ۱۰ گزینه)")
            return
        question = parts[0].strip()
        options = [item.strip() for item in parts[1:]]
        if not question or len(question) > 300 or any(not item or len(item) > 100 for item in options):
            await message.answer("سوال حداکثر ۳۰۰ و هر گزینه حداکثر ۱۰۰ نویسه باشد.")
            return
        poll_job_id = await db.enqueue_poll(message.from_user.id, question, options)
        await db.add_audit(message.from_user.id, "poll_created")
        await message.answer(
            f"نظرسنجی ناشناس با شناسه {poll_job_id} در صف ارسال قرار گرفت. "
            "برای کاربرانِ دریافت‌کننده اطلاعیه‌ها ارسال می‌شود."
        )

    @dp.message(Command("polls"))
    async def list_polls(message: Message) -> None:
        if await db.admin_role(message.from_user.id) not in {"owner", "supervisor", "analyst"}:
            return
        items = await db.dashboard_polls()
        await message.answer("\n".join(
            f"#{item['id']} · {item['status']} · تحویل {item['delivered']}/{item['recipients']} · {item['question']}"
            for item in items
        ) or "نظرسنجی‌ای ثبت نشده است.")

    @dp.message(Command("reply_notifications"))
    async def set_reply_notifications(message: Message) -> None:
        choice = (message.text or "").partition(" ")[2].strip().lower()
        if choice not in {"on", "off"}:
            await message.answer("روش استفاده: /reply_notifications on یا /reply_notifications off")
            return
        await db.ensure_user(message.from_user.id)
        enabled = choice == "on"
        await db.set_reply_notifications(message.from_user.id, enabled)
        await message.answer("اعلان‌های پاسخ فعال شد." if enabled else "ثبت اعلان در مرکز اعلان‌ها غیرفعال شد؛ خود پاسخ تلگرامی همچنان به تو می‌رسد.")

    @dp.message(Command("notifications"))
    async def notifications(message: Message) -> None:
        await db.ensure_user(message.from_user.id)
        choice = (message.text or "").partition(" ")[2].strip().lower()
        if choice == "read":
            count = await db.mark_notifications_read(message.from_user.id)
            await message.answer(f"{count} اعلان به‌عنوان خوانده‌شده علامت خورد.")
            return
        items = await db.user_notifications(message.from_user.id)
        labels = {"announcement_delivered": "اطلاعیه تحویل شد",
                  "poll_delivered": "نظرسنجی ارسال شد",
                  "support_reply": "پاسخ پشتیبانی دریافت شد"}
        lines = [
            f"{'✓' if item['read'] else '●'} {labels.get(item['type'], item['type'])} · {item['created_at']}"
            for item in items
        ]
        await message.answer("\n".join(lines) + "\n\nبرای خوانده‌شدن همه: /notifications read" if lines else "اعلانی ثبت نشده است.")

    @dp.message(Command("profile"))
    async def profile(message: Message) -> None:
        await db.ensure_user(message.from_user.id)
        prefs = await db.get_user_preferences(message.from_user.id)
        ticket = await db.user_latest_conversation(message.from_user.id)
        referrals = await db.referral_count(message.from_user.id)
        status = ticket["status"] if ticket else "بدون درخواست"
        ref = ticket["public_ref"] if ticket else "—"
        await message.answer(
            f"پروفایل کاربری\nشناسه تلگرام: {message.from_user.id}\n"
            f"زبان: {prefs['language']}\n"
            f"اطلاعیه‌ها: {'خاموش' if prefs['announcement_opt_out'] else 'روشن'}\n"
            f"اعلان پاسخ: {'روشن' if prefs['reply_notifications'] else 'خاموش'}\n"
            f"آخرین درخواست: {ref} · {status}\n"
            f"دعوت‌های ثبت‌شده: {referrals}"
        )

    @dp.message(Command("data_export"))
    async def data_export(message: Message) -> None:
        await db.ensure_user(message.from_user.id)
        try:
            data = await db.export_user_data(message.from_user.id)
            payload = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
            await message.answer_document(
                BufferedInputFile(payload, filename="my-telegram-bot-data.json"),
                caption="نسخه اطلاعات فراداده‌ای ثبت‌شده برای حساب تو. متن و رسانه پیام‌ها در دیتابیس این سرویس ذخیره نمی‌شود.",
            )
        except Exception as exc:
            log.warning("user_data_export_failed error_type=%s", type(exc).__name__)
            await message.answer("تهیه خروجی اطلاعات فعلاً انجام نشد؛ کمی بعد دوباره تلاش کن.")

    @dp.message(Command("delete_data"))
    async def delete_user_data(message: Message) -> None:
        choice = (message.text or "").partition(" ")[2].strip().lower()
        if choice != "confirm":
            await message.answer(
                "این کار حساب ثبت‌شده، تنظیمات، درخواست‌ها، بازخوردها، اعلان‌ها و مسیرهای پاسخ مرتبط با حسابت را حذف می‌کند. "
                "برای تأیید نهایی بنویس: /delete_data confirm"
            )
            return
        user_id = message.from_user.id
        if await db.admin_role(user_id):
            await message.answer("حذف اطلاعات حساب مدیر از این مسیر مجاز نیست.")
            return
        fingerprint = cipher.fingerprint(user_id)
        try:
            legacy_v3 = []
            legacy_v2 = []
            legacy_reports = []
            for route in await db.legacy_reply_routes_v3():
                try:
                    if cipher.decrypt_user_id(route["encrypted_sender_id"]) == user_id:
                        legacy_v3.append((route["chat_id"], route["message_id"]))
                except Exception:
                    continue
            for route in await db.legacy_reply_routes_v2():
                try:
                    if cipher.decrypt_user_id(route["encrypted_sender_id"]) == user_id:
                        legacy_v2.append(route["message_id"])
                except Exception:
                    continue
            for report in await db.legacy_moderation_reports():
                try:
                    if cipher.decrypt_user_id(report["encrypted_reported_user_id"]) == user_id:
                        legacy_reports.append(report["id"])
                except Exception:
                    continue
            erased = await db.erase_user_data(
                user_id, fingerprint, legacy_v3, legacy_v2, legacy_reports
            )
            if erased:
                await message.answer("اطلاعات ثبت‌شده و مسیرهای پاسخ قابل‌شناسایی حساب تو حذف شدند. اگر حساب را دوباره استفاده کنی، ثبت‌نام تازه‌ای ایجاد می‌شود.")
            else:
                await message.answer("درخواست حذف انجام نشد.")
        except Exception as exc:
            log.warning("user_data_erasure_failed error_type=%s", type(exc).__name__)
            await message.answer("حذف کامل اطلاعات فعلاً انجام نشد؛ هیچ موفقیتی اعلام نمی‌کنم. لطفاً بعداً دوباره تلاش کن.")

    @dp.message(Command("referral"))
    async def referral_link(message: Message) -> None:
        me = await bot.get_me()
        if not me.username:
            await message.answer("ساخت لینک دعوت فعلاً ممکن نیست.")
            return
        await message.answer(
            f"لینک دعوت اختصاصی تو:\nhttps://t.me/{me.username}?start=ref_{message.from_user.id}\n"
            "اگر کسی با این لینک ربات را Start کند، فقط شناسه دعوت‌کننده و دعوت‌شده برای آمار دعوت ثبت می‌شود."
        )

    @dp.message(Command("admin_notifications"))
    async def admin_notifications(message: Message) -> None:
        if not await db.admin_role(message.from_user.id):
            return
        choice = (message.text or "").partition(" ")[2].strip().lower()
        if choice == "read":
            count = await db.mark_admin_notifications_read(message.from_user.id)
            await message.answer(f"{count} اعلان مدیریتی خوانده‌شده علامت خورد.")
            return
        items = await db.list_admin_notifications(message.from_user.id)
        lines = [f"{'✓' if item['read'] else '●'} {item['summary']} · {item['created_at']}" for item in items]
        await message.answer("\n".join(lines) + "\n\nبرای خوانده‌شدن همه: /admin_notifications read" if lines else "اعلان مدیریتی ثبت نشده است.")

    @dp.message(Command("feedback"))
    async def feedback(message: Message) -> None:
        parts = (message.text or "").partition(" ")[2].strip().split(maxsplit=1)
        if not parts or not parts[0].isdigit() or not 1 <= int(parts[0]) <= 5:
            await message.answer("روش استفاده: /feedback 5 تجربه‌ات عالی بود")
            return
        await db.ensure_user(message.from_user.id)
        feedback_id = await db.add_feedback(
            message.from_user.id, int(parts[0]), parts[1] if len(parts) > 1 else ""
        )
        await message.answer(
            f"بازخوردت با شناسه {feedback_id} ثبت شد. امتیاز و متنی که خودت فرستادی برای بهبود خدمات ذخیره می‌شود."
        )

    @dp.message(Command("admins"))
    async def list_admins(message: Message) -> None:
        if await db.admin_role(message.from_user.id) != "owner":
            return
        admins = await db.dashboard_admins()
        await message.answer("\n".join(
            f"{x['telegram_user_id']} · {x['role']} · {'فعال' if x['active'] else 'غیرفعال'}"
            for x in admins
        ) or "مدیری ثبت نشده است.")

    @dp.message(Command("admin_add"))
    async def add_admin_command(message: Message) -> None:
        if await db.admin_role(message.from_user.id) != "owner":
            return
        parts = (message.text or "").split()
        if len(parts) != 3 or not parts[1].isdigit() or parts[2] not in {"supervisor", "support_agent", "analyst"}:
            await message.answer("روش استفاده: /admin_add TELEGRAM_ID supervisor|support_agent|analyst")
            return
        admin_id = int(parts[1])
        if admin_id <= 0 or admin_id == settings.admin_id:
            await message.answer("شناسه مدیر نامعتبر است.")
            return
        try:
            await bot.send_message(admin_id, f"برای شما دعوت دسترسی مدیریتی ارسال شده است. نقش پیشنهادی: {parts[2]}\nپس از شروع ربات، مالک می‌تواند دسترسی را فعال کند.")
        except Exception:
            await message.answer("این کاربر هنوز ربات را Start نکرده است؛ ابتدا باید ربات را باز کند.")
            return
        await db.add_admin(admin_id, parts[2], message.from_user.id)
        await db.add_audit(message.from_user.id, "admin_account_added")
        await message.answer("مدیر با موفقیت اضافه شد.")

    @dp.message(Command("admin_email"))
    async def set_admin_email_command(message: Message) -> None:
        if await db.admin_role(message.from_user.id) != "owner":
            return
        parts = (message.text or "").split()
        if len(parts) != 3 or not parts[1].isdigit():
            await message.answer("روش استفاده: /admin_email TELEGRAM_ID verified@email.com")
            return
        email = parts[2].strip().lower()
        if len(email) > 254 or email.count("@") != 1 or "." not in email.rsplit("@", 1)[-1]:
            await message.answer("نشانی ایمیل معتبر نیست.")
            return
        updated = await db.set_admin_email(int(parts[1]), email)
        if updated:
            await db.add_audit(message.from_user.id, "admin_dashboard_email_updated")
            await message.answer("ایمیل مدیر ثبت شد. مالک باید این ایمیل را به ADMIN_EMAILS پنل اضافه کند تا ورود OAuth فعال شود.")
        else:
            await message.answer("مدیر فعال پیدا نشد یا تغییر ایمیل مالک از این دستور مجاز نیست.")

    @dp.message(Command("admin_remove"))
    async def remove_admin_command(message: Message) -> None:
        if await db.admin_role(message.from_user.id) != "owner":
            return
        raw_id = (message.text or "").partition(" ")[2].strip()
        if not raw_id.isdigit() or int(raw_id) == settings.admin_id:
            await message.answer("شناسه مدیر نامعتبر است یا حذف مالک مجاز نیست.")
            return
        removed = await db.remove_admin(int(raw_id))
        if removed:
            await db.add_audit(message.from_user.id, "admin_account_removed")
        await message.answer("دسترسی مدیر غیرفعال شد." if removed else "مدیر فعال پیدا نشد.")

    @dp.message(Command("saved"))
    async def saved_replies(message: Message) -> None:
        if await db.admin_role(message.from_user.id) not in {"owner", "supervisor", "support_agent"}:
            return
        payload = (message.text or "").partition(" ")[2].strip()
        if payload == "list" or not payload:
            items = await db.list_saved_replies(message.from_user.id)
            if not items:
                await message.answer("پاسخ آماده‌ای ثبت نشده. نمونه: /saved add thanks | تشکر | ممنون از پیامت.")
                return
            await message.answer("\n".join(f"/saved use {x['shortcut']} — {x['title']}" for x in items))
            return
        if payload.startswith("add "):
            parts = payload[4:].split("|", 2)
            if len(parts) != 3:
                await message.answer("روش استفاده: /saved add shortcut | title | message")
                return
            shortcut, title, body = (x.strip() for x in parts)
            if not shortcut or len(shortcut) > 32 or not shortcut.replace("_", "").replace("-", "").isalnum():
                await message.answer("میان‌بر باید حروف/عدد و حداکثر ۳۲ نویسه باشد.")
                return
            if not title or len(title) > 80 or not body or len(body) > 3000:
                await message.answer("عنوان حداکثر ۸۰ و متن پاسخ حداکثر ۳۰۰۰ نویسه باشد.")
                return
            await db.save_reply(message.from_user.id, shortcut, title, body)
            await db.add_audit(message.from_user.id, "saved_reply_created")
            await message.answer("پاسخ آماده ذخیره شد.")
            return
        if payload.startswith("use "):
            shortcut = payload[4:].strip()
            item = await db.get_saved_reply(message.from_user.id, shortcut)
            await message.answer(item["body"] if item else "این پاسخ آماده پیدا نشد.")
            return
        if payload.startswith("delete "):
            shortcut = payload[7:].strip()
            deleted = await db.delete_saved_reply(message.from_user.id, shortcut)
            await message.answer("پاسخ آماده حذف شد." if deleted else "پاسخ آماده پیدا نشد.")
            return
        await message.answer("دستورها: /saved list، /saved add shortcut | title | body، /saved use shortcut، /saved delete shortcut")

    @dp.message(Command("schedule"))
    async def schedule_announcement(message: Message) -> None:
        if settings.staging_mode:
            await message.answer("زمان‌بندی ارسال عمومی در حالت آزمایشی غیرفعال است.")
            return
        if await db.admin_role(message.from_user.id) not in {"owner", "supervisor"}:
            return
        if message.chat.type != "private" or message.reply_to_message is None:
            await message.answer("روی پیام یا رسانه‌ای که می‌خواهی منتشر شود Reply کن و بنویس:\n/schedule 2026-12-20T18:00:00+03:30")
            return
        raw_time = (message.text or "").partition(" ")[2].strip()
        try:
            scheduled_at = datetime.fromisoformat(raw_time)
            if scheduled_at.tzinfo is None or scheduled_at.utcoffset() is None:
                raise ValueError("timezone required")
            scheduled_at = scheduled_at.astimezone(timezone.utc)
            now = datetime.now(timezone.utc)
            if not now < scheduled_at <= now.replace(year=now.year + 1):
                raise ValueError("time out of range")
        except ValueError:
            await message.answer("زمان باید ISO 8601 همراه منطقه زمانی باشد و حداکثر تا یک سال آینده تنظیم شود.")
            return
        schedule_id = await db.enqueue_scheduled_announcement(
            message.from_user.id, message.chat.id,
            message.reply_to_message.message_id, scheduled_at,
        )
        if schedule_id is None:
            await message.answer("این پیام قبلاً زمان‌بندی شده است.")
        else:
            await db.add_audit(message.from_user.id, "announcement_scheduled")
            await message.answer(f"اطلاعیه با شناسه {schedule_id} زمان‌بندی شد. زمان ثبت‌شده UTC: {scheduled_at.isoformat()}")

    @dp.message(Command("schedule_list"))
    async def schedule_list(message: Message) -> None:
        if await db.admin_role(message.from_user.id) not in {"owner", "supervisor"}:
            return
        items = await db.list_scheduled_announcements()
        await message.answer("\n".join(
            f"#{x['id']} · {x['status']} · {x['scheduled_at']}" for x in items
        ) or "اطلاعیه زمان‌بندی‌شده‌ای وجود ندارد.")

    @dp.message(Command("schedule_cancel"))
    async def schedule_cancel(message: Message) -> None:
        if await db.admin_role(message.from_user.id) not in {"owner", "supervisor"}:
            return
        raw_id = (message.text or "").partition(" ")[2].strip()
        if not raw_id.isdigit():
            await message.answer("روش استفاده: /schedule_cancel 123")
            return
        cancelled = await db.cancel_scheduled_announcement(int(raw_id), message.from_user.id)
        await message.answer("زمان‌بندی لغو شد." if cancelled else "زمان‌بندی پیدا نشد یا قبلاً پردازش شده است.")

    @dp.message(Command("automation"))
    async def automation(message: Message) -> None:
        if await db.admin_role(message.from_user.id) not in {"owner", "supervisor"}:
            return
        parts = (message.text or "").partition(" ")[2].strip().split()
        if not parts or parts[0] == "list":
            rules = await db.list_automation_rules()
            await message.answer("\n".join(
                f"#{r['id']} · {r['action_type']}={r['action_value']} · نوع پیام: {r['message_type'] or 'همه'}"
                for r in rules
            ) or "قانون اتوماسیونی ثبت نشده است.")
            return
        if parts[0] == "add" and len(parts) in {3, 4}:
            action = {"priority": "set_priority", "category": "set_category", "notify": "notify_admins"}.get(parts[1])
            if not action:
                await message.answer("عملیات مجاز: priority، category یا notify")
                return
            value = "notify" if action == "notify_admins" else parts[2]
            message_type = parts[3] if len(parts) == 4 and parts[3] != "any" else None
            try:
                rule_id = await db.add_automation_rule(message.from_user.id, action, value, message_type)
            except ValueError as exc:
                await message.answer(str(exc))
                return
            await db.add_audit(message.from_user.id, "automation_rule_created")
            await message.answer(f"قانون اتوماسیون #{rule_id} ثبت شد.")
            return
        if parts[0] == "delete" and len(parts) == 2 and parts[1].isdigit():
            deleted = await db.delete_automation_rule(int(parts[1]))
            if deleted:
                await db.add_audit(message.from_user.id, "automation_rule_deleted")
            await message.answer("قانون حذف شد." if deleted else "قانون پیدا نشد.")
            return
        await message.answer(
            "دستورها:\n/automation list\n/automation add priority urgent voice\n"
            "/automation add category media photo\n/automation add notify notify text\n"
            "/automation delete ID"
        )

    @dp.message(Command("rate_limit"))
    async def rate_limit(message: Message) -> None:
        if await db.admin_role(message.from_user.id) != "owner":
            return
        choice = (message.text or "").partition(" ")[2].strip().lower()
        if choice == "status" or not choice:
            current = await db.get_rate_limit(settings.rate_limit_per_hour)
            await message.answer(f"محدودیت فعلی: {current} پیام در ساعت برای هر کاربر.")
            return
        if not choice.isdigit() or not 1 <= int(choice) <= 500:
            await message.answer("عدد باید بین ۱ تا ۵۰۰ باشد. نمونه: /rate_limit 20")
            return
        await db.set_rate_limit(int(choice), message.from_user.id)
        await db.add_audit(message.from_user.id, "rate_limit_updated")
        await message.answer(f"محدودیت ضداسپم روی {int(choice)} پیام در ساعت تنظیم شد.")

    @dp.message(Command("maintenance"))
    async def maintenance(message: Message) -> None:
        if await db.admin_role(message.from_user.id) != "owner":
            return
        choice = (message.text or "").partition(" ")[2].strip().lower()
        if choice not in {"on", "off", "status"}:
            await message.answer("روش استفاده: /maintenance on|off|status")
            return
        if choice == "status":
            enabled = await db.maintenance_mode()
        else:
            enabled = choice == "on"
            await db.set_maintenance_mode(enabled, message.from_user.id)
            await db.add_audit(message.from_user.id, "maintenance_enabled" if enabled else "maintenance_disabled")
        await message.answer("حالت تعمیرات فعال است." if enabled else "حالت تعمیرات غیرفعال است.")

    @dp.message(Command("unsubscribe"))
    async def unsubscribe_announcements(message: Message) -> None:
        # Keep the legacy command as a working opt-out alias. The worker also
        # rechecks this preference immediately before every queued delivery.
        await db.ensure_user(message.from_user.id)
        await db.set_announcement_opt_out(message.from_user.id, True)
        await db.add_audit(message.from_user.id, "announcement_opt_out")
        await message.answer(
            "دریافت اطلاعیه‌های مدیریتی غیرفعال شد. "
            "برای فعال‌سازی دوباره از /announcements on استفاده کن."
        )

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
            "حریم خصوصی: این ربات ناشناس نیست. صاحب ربات و مدیران پشتیبانی مجاز نام نمایشی، نام کاربری در صورت وجود، "
            "شناسه عددی و لینک پروفایل عمومی فرستنده را می‌بینند. شماره تلفن و ایمیل خودکار دریافت نمی‌شود. "
            "متن و رسانه پیام‌ها در دیتابیس برنامه ذخیره نمی‌شوند؛ فقط فراداده‌ای مانند نوع پیام، زمان، "
            "وضعیت و شناسه پیگیری مکالمه نگهداری می‌شود. شناسه لازم برای پاسخ به‌صورت "
            f"رمزگذاری‌شده و حداکثر تا {settings.reply_route_ttl_days} روز نگهداری می‌شود. "
            "در صورت تغییر فهرست مدیران مجاز، پیش از ارسال بعدی دوباره اطلاع‌رسانی می‌شود. دریافت اطلاعیه‌ها اختیاری است و با /announcements off غیرفعال می‌شود. " 
            "بازخوردی که با /feedback می‌فرستی تا ۳۶۵ روز ذخیره می‌شود. " 
            "آمار دعوت فقط با لینک اختیاری /referral و به‌صورت شناسه دعوت‌کننده/دعوت‌شده ثبت می‌شود. با /data_export نسخه اطلاعاتت را بگیر؛ /delete_data و سپس /delete_data confirm حذف حساب را اجرا می‌کند."
        )

    @dp.message(Command("send"))
    async def send_command(message: Message) -> None:
        if settings.staging_mode and not await db.admin_role(message.from_user.id):
            await message.answer("این نسخه در حالت آزمایشی است و ارسال پیام کاربران غیرفعال است.")
            return
        await db.ensure_user(message.from_user.id)
        if await db.is_blocked(message.from_user.id):
            await message.answer("دسترسی ارسال برای این حساب مسدود است.")
            return
        if not await db.check_rate(cipher.fingerprint(message.from_user.id), settings.rate_limit_per_hour):
            await message.answer("محدودیت ارسال ساعتی پر شده است.")
            return
        await db.set_pending_recipient(message.from_user.id, settings.admin_id)
        await message.answer("حالا پیام یا رسانه‌ات را بفرست؛ صاحب ربات و مدیران مجاز آن را دریافت می‌کنند.")

    @dp.message(Command("broadcast"))
    async def admin_broadcast(message: Message) -> None:
        if settings.staging_mode:
            await message.answer("ارسال عمومی در حالت آزمایشی غیرفعال است.")
            return
        if await db.admin_role(message.from_user.id) not in {"owner", "supervisor"}:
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
        if await db.admin_role(message.from_user.id) not in {"owner", "supervisor"}:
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
        if await db.admin_role(message.from_user.id) not in {"owner", "supervisor"}:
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
        if await db.admin_role(message.from_user.id) not in {"owner", "supervisor", "support_agent"}:
            await message.answer("مسدودسازی فرستنده فقط در دسترس مدیران پشتیبانی است. برای گزارش پیام نامناسب از /report استفاده کن.")
            return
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
            reported_user_id = cipher.decrypt_user_id(route)
            report_id = await db.add_report(
                message.from_user.id, route, message.reply_to_message.message_id,
                cipher.fingerprint(reported_user_id),
            )
            await db.add_audit(message.from_user.id, "anonymous_message_reported")
            await bot.send_message(settings.admin_id, f"گزارش جدید ثبت شد. شناسه گزارش: {report_id}")
            await message.answer("گزارش ثبت شد. ممنون که اطلاع دادی.")
        except Exception:
            await message.answer("ثبت گزارش انجام نشد.")

    @dp.message(F.reply_to_message)
    async def reply_to_anonymous(message: Message) -> None:
        # Only owner, supervisor, and support-agent roles may reply to a routed sender.
        # Replies from other users are treated as ordinary anonymous messages by the next handler.
        if await db.admin_role(message.from_user.id) not in {"owner", "supervisor", "support_agent"}:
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
                cipher.fingerprint(message.from_user.id),
            )
            await db.mark_conversation_replied(
                other_user_id, settings.admin_id, message.from_user.id
            )
            recipient_preferences = await db.get_user_preferences(other_user_id)
            if recipient_preferences["reply_notifications"]:
                await db.add_notification(
                    other_user_id, "support_reply", {"message_id": copied.message_id},
                    f"reply:{copied.message_id}",
                )
        except Exception:
            log.warning("anonymous_reply_failed")
            await message.reply("ارسال پاسخ انجام نشد؛ ممکن است مسیر پاسخ منقضی شده باشد.")


    @dp.message(F.chat.type == "private")
    async def anonymous_message(message: Message) -> None:
        if await db.admin_role(message.from_user.id):
            return
        if settings.staging_mode:
            await message.answer("این ربات در حالت آزمایشی است و پیام کاربران عادی را ارسال نمی‌کند.")
            return
        if await db.is_blocked(message.from_user.id):
            await message.answer("دسترسی این حساب به ارسال پیام ناشناس مسدود است.")
            return
        if await db.maintenance_mode():
            await message.answer("ربات موقتاً در حالت تعمیرات است؛ بعداً دوباره تلاش کن.")
            return
        # Existing users must see the identity disclosure once before any message is forwarded.
        if not await db.identity_notice_seen(message.from_user.id):
            await message.answer(
                "توجه 🖌️\nبرای حفظ امنیت و شفافیت، مشخصات عمومی حساب کاربری شما (نام نمایشی، "
                "نام کاربری در صورت وجود، شناسه عددی و لینک پروفایل تلگرام) همراه پیام برای صاحب ربات "
                "و مدیران پشتیبانی مجاز ارسال می‌شود. شماره تلفن و ایمیل خودکار دریافت نمی‌شود.\nلطفاً پیام خود را مجدداً ارسال کنید."
            )
            await db.add_audit(message.from_user.id, f"identity_notice_v{await db.current_identity_notice_version()}_seen")
            return
        recipient_id = settings.admin_id
        if await db.is_blocked(recipient_id):
            await message.answer("ارسال پیام در حال حاضر در دسترس نیست.")
            return
        if not await db.check_rate(cipher.fingerprint(message.from_user.id), settings.rate_limit_per_hour):
            await db.clear_pending_recipient(message.from_user.id)
            await message.answer("محدودیت ارسال ساعتی پر شده است.")
            return
        copied = None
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
                cipher.fingerprint(message.from_user.id),
            )
            await db.add_message_event(
                cipher.fingerprint(message.from_user.id),
                cipher.fingerprint(recipient_id),
                copied.message_id,
            )
            ticket_ref = await db.record_inbound_conversation_message(
                message.from_user.id, recipient_id, copied.message_id, message.content_type
            )
            try:
                await db.apply_ticket_automation(ticket_ref, message.content_type)
            except Exception as exc:
                log.warning("ticket_automation_failed error_type=%s", type(exc).__name__)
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
            except Exception as exc:
                log.warning("owner_identity_notice_delivery_failed error_type=%s", type(exc).__name__)
            for extra_admin_id in await db.active_admin_ids():
                if extra_admin_id == settings.admin_id:
                    continue
                try:
                    extra_copy = await bot.copy_message(
                        chat_id=extra_admin_id,
                        from_chat_id=message.chat.id,
                        message_id=message.message_id,
                    )
                    await db.save_route(
                        extra_admin_id, extra_copy.message_id,
                        cipher.encrypt_user_id(message.from_user.id),
                        settings.reply_route_ttl_days,
                        cipher.fingerprint(message.from_user.id),
                    )
                    await bot.send_message(
                        extra_admin_id, identity_text, parse_mode="HTML",
                        reply_to_message_id=extra_copy.message_id,
                    )
                except Exception as exc:
                    log.warning("admin_message_delivery_failed admin_id=%s error_type=%s",
                                extra_admin_id, type(exc).__name__)
            try:
                await message.answer(
                    f"پیامت با موفقیت به مدیران مجاز ارسال شد. شناسه پیگیری: {ticket_ref}"
                )
            except Exception as exc:
                log.warning("sender_delivery_receipt_failed error_type=%s", type(exc).__name__)
        except Exception as exc:
            log.warning("anonymous_delivery_failed error_type=%s", type(exc).__name__)
            if copied is not None:
                await message.answer(
                    "پیام به صاحب ربات رسید، اما ثبت مسیر پاسخ یا شناسه پیگیری با مشکل روبه‌رو شد. "
                    "لطفاً فعلاً پیام را دوباره ارسال نکن."
                )
            else:
                await message.answer("ارسال انجام نشد. کمی بعد دوباره تلاش کن.")

    @dp.channel_post()
    async def channel_post(message: Message) -> None:
        await db.enqueue_channel_post(message.chat.id, message.message_id)

    async def bot_heartbeat() -> None:
        while True:
            try:
                await db.worker_heartbeat("telegram_bot")
            except Exception as exc:
                log.warning("bot_heartbeat_failed error_type=%s", type(exc).__name__)
            await asyncio.sleep(60)

    heartbeat_task = asyncio.create_task(bot_heartbeat())
    try:
        await dp.start_polling(
            bot,
            allowed_updates=dp.resolve_used_update_types(),
            close_bot_session=True,
        )
    finally:
        heartbeat_task.cancel()
        await asyncio.gather(heartbeat_task, return_exceptions=True)
        await market.close()
        await db.close()


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except ValidationError:
        log.error("Required configuration is missing or invalid; check Render environment variables.")
