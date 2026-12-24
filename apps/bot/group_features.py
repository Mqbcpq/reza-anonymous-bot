"""Group features for the Reza Telegram bot.

Group traffic is kept separate from the private anonymous inbox. Message bodies are
never persisted here; only bounded counters and keyed hashes are stored.
"""
from __future__ import annotations

import hashlib
import logging
import re
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from aiogram import F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, ChatPermissions
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

from core.ai import generate_reply

log = logging.getLogger("reza.groups")

FEATURES = [
    "گفتگوی AI با منشن", "پاسخ AI به Reply", "حافظه کوتاه مکالمه", "تشخیص زبان", "ترجمه",
    "خلاصه بحث", "پرسش و پاسخ عمومی", "کمک نگارشی", "تحلیل عکس", "تولید تصویر",
    "خوشامدگویی", "خداحافظی", "اطلاعات عمومی عضو", "اخطار مرحله‌ای", "محدودیت موقت",
    "مسدودسازی مدیر", "رفع مسدودیت", "تأیید ورود", "آمار اعضای فعال", "سوابق مدیریتی",
    "تشخیص پیام تکراری", "تشخیص سیل پیام", "تشخیص تبلیغات", "بررسی لینک مشکوک", "تشخیص فریب",
    "تشخیص توهین", "تشخیص محتوای نامناسب", "شناسایی اسپمر", "محافظت موج ورود", "گزارش امنیتی",
    "نظرسنجی", "رأی‌گیری", "پیشنهاد و انتقاد", "پرسش و پاسخ اعضا", "بازی متنی",
    "مسابقه اطلاعات عمومی", "امتیاز فعالیت", "رتبه‌بندی فعالیت", "یادآوری رویداد", "زمان‌بندی پیام",
    "پنل تنظیمات", "تنظیم مستقل گروه", "کنترل AI", "مدیران مجاز", "گزارش روزانه",
    "آمار پیام‌ها", "سوابق اخطارها", "کلمات ممنوعه", "پشتیبان تنظیمات", "بازیابی تنظیمات",
]
DEFAULT_FLAGS = {
    "ai_mention": True, "ai_reply": True, "welcome": True, "goodbye": True,
    "duplicate_guard": False, "flood_guard": False, "link_guard": False,
    "profanity_guard": False, "member_approval": False,
}
WINDOWS: dict[tuple[int, int], deque[tuple[float, str]]] = defaultdict(deque)
FLOOD_LIMIT = 7
FLOOD_WINDOW = 8.0
DUPLICATE_WINDOW = 90.0
URL_RE = re.compile(r"https?://|t\.me/|www\.", re.I)
BAD_WORDS = {"کیر", "کص", "کسکش", "جنده", "مادرجنده"}

async def _ensure_group(db, chat_id: int) -> dict:
    pool = db.require_pool()
    await pool.execute(
        """INSERT INTO bot_groups(chat_id, title, feature_flags)
           VALUES($1,'', $2::jsonb) ON CONFLICT(chat_id) DO NOTHING""",
        chat_id, __import__("json").dumps(DEFAULT_FLAGS),
    )
    row = await pool.fetchrow(
        "SELECT feature_flags FROM bot_groups WHERE chat_id=$1", chat_id
    )
    flags = dict(DEFAULT_FLAGS)
    if row and row["feature_flags"]:
        flags.update(dict(row["feature_flags"]))
    return flags

async def _set_flag(db, chat_id: int, name: str, enabled: bool) -> None:
    await db.require_pool().execute(
        """UPDATE bot_groups SET feature_flags=jsonb_set(
             COALESCE(feature_flags,'{}'::jsonb), ARRAY[$2], to_jsonb($3::boolean), true
           ), updated_at=now() WHERE chat_id=$1""", chat_id, name, enabled,
    )

async def _is_admin(bot, chat_id: int, user_id: int) -> bool:
    try:
        member = await bot.get_chat_member(chat_id, user_id)
        return member.status in {"creator", "administrator"}
    except Exception:
        return False

async def _event(db, chat_id: int, kind: str) -> None:
    await db.require_pool().execute(
        """INSERT INTO bot_group_events(chat_id,event_type,event_count)
           VALUES($1,$2,1)
           ON CONFLICT(chat_id,event_type,event_date)
           DO UPDATE SET event_count=bot_group_events.event_count+1""",
        chat_id, kind,
    )

async def _warn(db, chat_id: int, user_id: int, reason: str) -> int:
    row = await db.require_pool().fetchrow(
        """INSERT INTO bot_group_warnings(chat_id,user_id,reason)
           VALUES($1,$2,$3) RETURNING
           (SELECT count(*) FROM bot_group_warnings
            WHERE chat_id=$1 AND user_id=$2 AND created_at > now()-interval '30 days') AS n""",
        chat_id, user_id, reason[:80],
    )
    return int(row["n"])

def register_group_handlers(dp, bot, db, settings) -> None:
    @dp.my_chat_member()
    async def group_membership(update) -> None:
        chat = update.chat
        if chat.type not in {"group", "supergroup"}:
            return
        status = update.new_chat_member.status
        if status in {"member", "administrator"}:
            await _ensure_group(db, chat.id)
            await db.require_pool().execute(
                "UPDATE bot_groups SET title=$2, updated_at=now() WHERE chat_id=$1",
                chat.id, (chat.title or "")[:200],
            )
            log.info("group_bot_added chat_id=%s", chat.id)

    @dp.message(Command("group_setup"))
    async def group_setup(message: Message) -> None:
        if message.chat.type not in {"group", "supergroup"}:
            await message.answer("این دستور را داخل گروه اجرا کن.")
            return
        if not message.from_user or not await _is_admin(bot, message.chat.id, message.from_user.id):
            await message.answer("فقط مدیر گروه می‌تواند راه‌اندازی را انجام دهد.")
            return
        await _ensure_group(db, message.chat.id)
        me = await bot.get_me()
        try:
            member = await bot.get_chat_member(message.chat.id, me.id)
            if member.status != "administrator":
                await message.answer("برای اجرای مدیریت خودکار، ربات را مدیر گروه کن و دسترسی حذف پیام و محدودکردن اعضا را بده.")
                return
        except Exception:
            pass
        await message.answer(
            "✅ زیرساخت گروه ثبت شد. پنل: /group_panel\n"
            "هوش مصنوعی با منشن یا Reply فعال می‌شود. برای مدیریت خودکار، دسترسی‌های لازم ربات را فعال کن."
        )

    @dp.message(Command("group_panel"))
    async def group_panel(message: Message) -> None:
        if message.chat.type not in {"group", "supergroup"}:
            await message.answer("پنل گروه فقط داخل گروه در دسترس است.")
            return
        if not message.from_user or not await _is_admin(bot, message.chat.id, message.from_user.id):
            await message.answer("فقط مدیر گروه به پنل دسترسی دارد.")
            return
        flags = await _ensure_group(db, message.chat.id)
        rows = []
        for key, title in [
            ("ai_mention", "گفتگوی هوشمند"), ("ai_reply", "پاسخ به Reply"),
            ("welcome", "خوشامدگویی"), ("goodbye", "خداحافظی"),
            ("duplicate_guard", "ضدپیام تکراری"), ("flood_guard", "ضدسیل پیام"),
            ("link_guard", "کنترل لینک"), ("profanity_guard", "فیلتر واژگان"),
            ("member_approval", "تأیید ورود"),
        ]:
            rows.append([InlineKeyboardButton(
                text=f"{'🟢' if flags.get(key) else '⚪'} {title}",
                callback_data=f"grp:{key}:{0 if flags.get(key) else 1}",
            )])
        await message.answer("⚙️ تنظیمات این گروه", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))

    @dp.callback_query(F.data.startswith("grp:"))
    async def group_toggle(callback: CallbackQuery) -> None:
        if not callback.message or callback.message.chat.type not in {"group", "supergroup"}:
            await callback.answer("گروه پیدا نشد.", show_alert=True)
            return
        chat_id = callback.message.chat.id
        if not callback.from_user or not await _is_admin(bot, chat_id, callback.from_user.id):
            await callback.answer("فقط مدیر گروه می‌تواند تنظیمات را تغییر دهد.", show_alert=True)
            return
        try:
            _, key, raw = callback.data.split(":")
            if key not in DEFAULT_FLAGS:
                raise ValueError()
            enabled = raw == "1"
            await _ensure_group(db, chat_id)
            await _set_flag(db, chat_id, key, enabled)
            await callback.answer("تنظیم ذخیره شد.")
            flags = await _ensure_group(db, chat_id)
            rows = []
            for flag, title in [
                ("ai_mention", "گفتگوی هوشمند"), ("ai_reply", "پاسخ به Reply"),
                ("welcome", "خوشامدگویی"), ("goodbye", "خداحافظی"),
                ("duplicate_guard", "ضدپیام تکراری"), ("flood_guard", "ضدسیل پیام"),
                ("link_guard", "کنترل لینک"), ("profanity_guard", "فیلتر واژگان"),
                ("member_approval", "تأیید ورود"),
            ]:
                rows.append([InlineKeyboardButton(
                    text=f"{'🟢' if flags.get(flag) else '⚪'} {title}",
                    callback_data=f"grp:{flag}:{0 if flags.get(flag) else 1}",
                )])
            await callback.message.edit_reply_markup(
                reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
            )
        except Exception:
            await callback.answer("تغییر تنظیم انجام نشد.", show_alert=True)

    @dp.message(Command("group_stats"))
    async def group_stats(message: Message) -> None:
        if message.chat.type not in {"group", "supergroup"}:
            return
        if not message.from_user or not await _is_admin(bot, message.chat.id, message.from_user.id):
            await message.answer("فقط مدیر گروه می‌تواند آمار را ببیند.")
            return
        rows = await db.require_pool().fetch(
            """SELECT event_type, sum(event_count) AS total FROM bot_group_events
               WHERE chat_id=$1 AND event_date >= current_date-6
               GROUP BY event_type ORDER BY event_type""", message.chat.id,
        )
        lines = [f"• {r['event_type']}: {r['total']}" for r in rows] or ["هنوز آماری ثبت نشده است."]
        await message.answer("📊 آمار هفت روز اخیر\n" + "\n".join(lines))

    @dp.message(Command("warn"))
    async def group_warn(message: Message) -> None:
        if message.chat.type not in {"group", "supergroup"} or not message.reply_to_message:
            return
        if not message.from_user or not await _is_admin(bot, message.chat.id, message.from_user.id):
            await message.answer("فقط مدیر گروه می‌تواند اخطار بدهد.")
            return
        target = message.reply_to_message.from_user
        if not target or target.is_bot:
            return
        count = await _warn(db, message.chat.id, target.id, "manual")
        await _event(db, message.chat.id, "warning")
        await message.answer(f"⚠️ اخطار برای {target.full_name} ثبت شد. تعداد اخطارهای ۳۰ روز اخیر: {count}")

    @dp.message(Command("mute"))
    async def group_mute(message: Message) -> None:
        if message.chat.type not in {"group", "supergroup"} or not message.reply_to_message:
            return
        if not message.from_user or not await _is_admin(bot, message.chat.id, message.from_user.id):
            await message.answer("فقط مدیر گروه می‌تواند محدودیت اعمال کند.")
            return
        target = message.reply_to_message.from_user
        if not target or target.is_bot:
            return
        try:
            await bot.restrict_chat_member(
                message.chat.id, target.id,
                permissions=ChatPermissions(can_send_messages=False),
                until_date=datetime.now(timezone.utc)+timedelta(minutes=10),
            )
            await _event(db, message.chat.id, "mute")
            await message.answer(f"🔇 محدودیت ۱۰ دقیقه‌ای برای {target.full_name} اعمال شد.")
        except (TelegramBadRequest, TelegramForbiddenError):
            await message.answer("ربات دسترسی محدودکردن این عضو را ندارد یا هدف مدیر گروه است.")

    @dp.message(Command("unmute"))
    async def group_unmute(message: Message) -> None:
        if message.chat.type not in {"group", "supergroup"} or not message.reply_to_message:
            return
        if not message.from_user or not await _is_admin(bot, message.chat.id, message.from_user.id):
            await message.answer("فقط مدیر گروه می‌تواند محدودیت را بردارد.")
            return
        target = message.reply_to_message.from_user
        if not target:
            return
        try:
            await bot.restrict_chat_member(
                message.chat.id, target.id,
                permissions=ChatPermissions(can_send_messages=True, can_send_audios=True,
                    can_send_documents=True, can_send_photos=True, can_send_videos=True,
                    can_send_video_notes=True, can_send_voice_notes=True, can_send_polls=True,
                    can_send_other_messages=True, can_add_web_page_previews=True),
            )
            await message.answer("محدودیت عضو برداشته شد.")
        except (TelegramBadRequest, TelegramForbiddenError):
            await message.answer("برداشتن محدودیت انجام نشد؛ دسترسی ربات را بررسی کن.")


    @dp.message(Command("ban"))
    async def group_ban(message: Message) -> None:
        if message.chat.type not in {"group", "supergroup"} or not message.reply_to_message:
            await message.answer("برای مسدودسازی، روی پیام عضو Reply کن و /ban را بفرست.")
            return
        if not message.from_user or not await _is_admin(bot, message.chat.id, message.from_user.id):
            await message.answer("فقط مدیر گروه می‌تواند عضو را مسدود کند.")
            return
        target = message.reply_to_message.from_user
        if not target or target.is_bot or await _is_admin(bot, message.chat.id, target.id):
            await message.answer("این عضو قابل مسدودسازی نیست.")
            return
        try:
            await bot.ban_chat_member(message.chat.id, target.id)
            await _event(db, message.chat.id, "ban")
            await message.answer(f"عضو {target.full_name} مسدود شد.")
        except (TelegramBadRequest, TelegramForbiddenError):
            await message.answer("ربات اجازه مسدودسازی این عضو را ندارد.")

    @dp.message(Command("unban"))
    async def group_unban(message: Message) -> None:
        if message.chat.type not in {"group", "supergroup"}:
            return
        if not message.from_user or not await _is_admin(bot, message.chat.id, message.from_user.id):
            await message.answer("فقط مدیر گروه می‌تواند رفع مسدودی کند.")
            return
        try:
            target_id = int((message.text or "").split(maxsplit=1)[1])
            await bot.unban_chat_member(message.chat.id, target_id, only_if_banned=True)
            await _event(db, message.chat.id, "unban")
            await message.answer("مسدودی عضو برداشته شد.")
        except (ValueError, IndexError):
            await message.answer("شناسه عددی عضو را وارد کن: /unban 123456789")
        except (TelegramBadRequest, TelegramForbiddenError):
            await message.answer("رفع مسدودی انجام نشد.")

    @dp.message(Command("warnings"))
    async def group_warnings(message: Message) -> None:
        if message.chat.type not in {"group", "supergroup"} or not message.reply_to_message:
            await message.answer("برای دیدن سوابق، روی پیام عضو Reply کن و /warnings را بفرست.")
            return
        if not message.from_user or not await _is_admin(bot, message.chat.id, message.from_user.id):
            await message.answer("فقط مدیر گروه می‌تواند سوابق اخطار را ببیند.")
            return
        target = message.reply_to_message.from_user
        if not target:
            return
        rows = await db.require_pool().fetch(
            """SELECT reason, created_at FROM bot_group_warnings
               WHERE chat_id=$1 AND user_id=$2 ORDER BY created_at DESC LIMIT 10""",
            message.chat.id, target.id,
        )
        if not rows:
            await message.answer("برای این عضو اخطاری ثبت نشده است.")
            return
        lines = [f"• {row['reason']} — {row['created_at'].strftime('%Y-%m-%d %H:%M UTC')}" for row in rows]
        await message.answer(f"سوابق اخطار {target.full_name}:\n" + "\n".join(lines))

    @dp.message(Command("poll"))
    async def group_poll(message: Message) -> None:
        if message.chat.type not in {"group", "supergroup"}:
            return
        raw = (message.text or "").partition(" ")[2]
        parts = [part.strip() for part in raw.split("|") if part.strip()]
        if len(parts) < 3 or len(parts) > 11:
            await message.answer("ساخت نظرسنجی: /poll سؤال | گزینه اول | گزینه دوم (حداکثر ۱۰ گزینه)")
            return
        try:
            await bot.send_poll(message.chat.id, parts[0][:300], [x[:100] for x in parts[1:]], is_anonymous=True)
            await _event(db, message.chat.id, "poll_created")
        except (TelegramBadRequest, TelegramForbiddenError):
            await message.answer("ساخت نظرسنجی انجام نشد.")

    @dp.message(Command("suggest"))
    async def group_suggest(message: Message) -> None:
        if message.chat.type not in {"group", "supergroup"}:
            return
        suggestion = (message.text or "").partition(" ")[2].strip()
        if not suggestion:
            await message.answer("فرمت: /suggest متن پیشنهاد")
            return
        if len(suggestion) > 1200:
            await message.answer("پیشنهاد خیلی طولانی است؛ حداکثر ۱۲۰۰ نویسه.")
            return
        await bot.send_message(
            settings.admin_id,
            f"💡 پیشنهاد گروه\nگروه: {message.chat.title or message.chat.id}\n"
            f"فرستنده: {message.from_user.full_name if message.from_user else 'نامشخص'}\n\n{suggestion}",
        )
        await message.answer("پیشنهاد برای مدیر ربات ارسال شد.")
        await _event(db, message.chat.id, "suggestion")

    @dp.message(Command("leaderboard"))
    async def group_leaderboard(message: Message) -> None:
        if message.chat.type not in {"group", "supergroup"}:
            return
        rows = await db.require_pool().fetch(
            """SELECT user_id, points FROM bot_group_points
               WHERE chat_id=$1 ORDER BY points DESC LIMIT 10""", message.chat.id,
        )
        if not rows:
            await message.answer("هنوز امتیازی ثبت نشده است.")
            return
        lines = []
        for rank, row in enumerate(rows, 1):
            try:
                member = await bot.get_chat_member(message.chat.id, int(row["user_id"]))
                label = member.user.full_name
            except Exception:
                label = f"عضو {row['user_id']}"
            lines.append(f"{rank}. {label}: {row['points']}")
        await message.answer("🏆 رتبه‌بندی فعالیت گروه\n" + "\n".join(lines))

    @dp.message(F.chat.type.in_({"group", "supergroup"}))
    async def group_message(message: Message) -> None:
        if not message.from_user or message.from_user.is_bot:
            return
        chat_id, user_id = message.chat.id, message.from_user.id
        flags = await _ensure_group(db, chat_id)
        await db.require_pool().execute(
            """UPDATE bot_groups SET title=$2, message_count=message_count+1,
               updated_at=now() WHERE chat_id=$1""", chat_id, (message.chat.title or "")[:200],
        )
        await _event(db, chat_id, "message")
        await db.require_pool().execute(
            """INSERT INTO bot_group_points(chat_id,user_id,points,last_active_at)
               VALUES($1,$2,1,now())
               ON CONFLICT(chat_id,user_id) DO UPDATE
               SET points=bot_group_points.points+1,last_active_at=now()""",
            chat_id, user_id,
        )
        if message.new_chat_members and flags.get("welcome"):
            names = ", ".join(m.full_name for m in message.new_chat_members[:5])
            await message.answer(f"خوش آمدید {names} 🌟")
            return
        if message.left_chat_member and flags.get("goodbye"):
            await message.answer(f"{message.left_chat_member.full_name} از گروه خارج شد.")
            return
        if message.text and message.text.startswith("/"):
            return

        now = time.monotonic()
        text_value = (message.text or message.caption or "").strip()
        digest = hashlib.sha256(text_value.casefold().encode("utf-8")).hexdigest() if text_value else ""
        window = WINDOWS[(chat_id, user_id)]
        while window and now - window[0][0] > max(FLOOD_WINDOW, DUPLICATE_WINDOW):
            window.popleft()
        if digest and flags.get("duplicate_guard") and any(
            old_digest == digest and now - stamp <= DUPLICATE_WINDOW for stamp, old_digest in window
        ):
            try:
                await message.delete()
                await _event(db, chat_id, "duplicate_removed")
            except (TelegramBadRequest, TelegramForbiddenError):
                pass
            return
        window.append((now, digest))
        recent = [stamp for stamp, _ in window if now - stamp <= FLOOD_WINDOW]
        if flags.get("flood_guard") and len(recent) >= FLOOD_LIMIT:
            try:
                await message.delete()
                count = await _warn(db, chat_id, user_id, "flood")
                await _event(db, chat_id, "flood_detected")
                await message.answer(f"⚠️ {message.from_user.full_name}، ارسال پیام‌های پیاپی متوقف شد. اخطار: {count}")
            except (TelegramBadRequest, TelegramForbiddenError):
                log.info("group_flood_action_unavailable chat_id=%s", chat_id)
            return
        if flags.get("link_guard") and URL_RE.search(text_value):
            # Link filtering is opt-in and removes links from non-admin members only.
            if not await _is_admin(bot, chat_id, user_id):
                try:
                    await message.delete()
                    await _event(db, chat_id, "link_removed")
                    await message.answer("ارسال لینک در این گروه مجاز نیست.")
                except (TelegramBadRequest, TelegramForbiddenError):
                    pass
                return
        if flags.get("profanity_guard") and any(word in text_value.casefold() for word in BAD_WORDS):
            if not await _is_admin(bot, chat_id, user_id):
                try:
                    await message.delete()
                    await _warn(db, chat_id, user_id, "profanity")
                    await _event(db, chat_id, "profanity_removed")
                    await message.answer("⚠️ پیام به‌دلیل واژگان نامناسب حذف شد.")
                except (TelegramBadRequest, TelegramForbiddenError):
                    pass
                return

        me = await bot.get_me()
        mentioned = f"@{me.username}".casefold() in text_value.casefold() if me.username else False
        replied_to_bot = bool(
            message.reply_to_message and message.reply_to_message.from_user
            and message.reply_to_message.from_user.id == me.id
        )
        if (mentioned and flags.get("ai_mention")) or (replied_to_bot and flags.get("ai_reply")):
            if not await db.ai_is_enabled() or not settings.ai_text_ready:
                await message.reply("دستیار هوشمند گروه فعلاً توسط مدیر ربات فعال نشده است.")
                return
            prompt = text_value
            if me.username:
                prompt = re.sub(re.escape(f"@{me.username}"), "", prompt, flags=re.I).strip()
            try:
                answer, needs_owner = await generate_reply(
                    settings, prompt, conversation_id=f"group:{chat_id}:{user_id}",
                )
                if needs_owner:
                    await message.reply("این درخواست به بررسی مدیر نیاز دارد.")
                else:
                    await message.reply(answer[:3900])
                    await _event(db, chat_id, "ai_reply")
            except Exception:
                log.exception("group_ai_reply_failed chat_id=%s", chat_id)
                await message.reply("پاسخ‌گویی هوشمند فعلاً با خطا روبه‌رو شده است.")
