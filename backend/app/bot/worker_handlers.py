"""Working Bot handlers (M1 + M2): user sync, welcomes, menus/callbacks, auto-replies, owner gates."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from aiogram import Router
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.models.bots import ConnectedBot
from app.models.system import OwnerSettings
from app.services.audit_service import AuditService
from app.services.core_bot_service import (
    AutoReplyService,
    MenuService,
    WelcomeService,
    build_menu_markup,
    render_placeholders,
)
from app.services.form_service import FormService
from app.services.stats_service import get_overview_stats
from app.services.support_service import SupportMessenger, SupportService
from app.services.user_service import UserService

logger = logging.getLogger(__name__)


@dataclass
class BotReply:
    text: str
    reply_markup: InlineKeyboardMarkup | None = None
    edit_message: bool = False


async def _load_user_tag_slugs(session: AsyncSession, user_id: int) -> set[str]:
    from sqlalchemy import select

    from app.models.users import UserTag, UserTagAssignment

    rows = (
        await session.execute(
            select(UserTag.slug)
            .join(UserTagAssignment, UserTagAssignment.tag_id == UserTag.id)
            .where(UserTagAssignment.user_id == user_id)
        )
    ).all()
    return {str(r[0]) for r in rows}


async def handle_working_bot_message_rich(
    message: Message,
    *,
    session: AsyncSession,
    bot_record: ConnectedBot,
    settings: Settings,
    support_messenger: SupportMessenger | None = None,
) -> BotReply:
    """Process a working-bot message and return text + optional InlineKeyboardMarkup."""
    from_user = message.from_user
    if from_user is None:
        return BotReply(text="")

    text = (message.text or "").strip()
    parts = text.split(maxsplit=1) if text.startswith("/") else []
    cmd = parts[0].split("@")[0].lower() if parts else ""
    arg = parts[1].strip() if len(parts) > 1 else None

    user_service = UserService(session)
    user, is_new = await user_service.upsert_from_telegram(
        bot_id=bot_record.id,
        telegram_user_id=int(from_user.id),
        username=from_user.username,
        first_name=from_user.first_name or "",
        last_name=from_user.last_name or "",
        language_code=from_user.language_code,
        is_premium=bool(getattr(from_user, "is_premium", False)),
        is_bot_account=bool(from_user.is_bot),
        start_param=arg if cmd == "/start" else None,
        increment_messages=True,
    )

    if user.is_banned:
        return BotReply(
            text="Your access to this bot has been restricted. Contact support if you believe this is an error."
        )

    is_owner = int(from_user.id) == int(settings.owner_telegram_id)
    user_tags = await _load_user_tag_slugs(session, user.id)
    lang = from_user.language_code or "en"
    bot_settings = bot_record.settings
    owner_settings = await session.get(OwnerSettings, 1)

    if cmd == "/admin" or cmd in ("/users", "/broadcast", "/ban", "/unban", "/export", "/backup"):
        if not is_owner:
            await AuditService(session).log(
                action="bot.unauthorized_admin_command",
                target_type="connected_bot",
                target_id=str(bot_record.id),
                actor_telegram_id=int(from_user.id),
                actor_label=f"tg:{from_user.id}",
                details={"command": cmd},
            )
            await session.commit()
            return BotReply(text="You are not authorized to run administrative commands.")

        if cmd == "/admin":
            stats = await get_overview_stats(session)
            return BotReply(
                text=(
                    f"<b>Owner Admin Summary ({bot_record.name})</b>\n"
                    f"• Users: {stats.total_users} ({stats.new_users_today} new today)\n"
                    f"• Blocked: {stats.blocked_users} | Banned: {stats.banned_users}\n"
                    "Full configuration is available in your private web dashboard."
                )
            )
        return BotReply(
            text=f"Command {cmd} is verified for owner access and will be expanded in upcoming milestones."
        )

    if cmd == "/start":
        if bot_settings and not bot_settings.welcome_enabled:
            return BotReply(text="Welcome! Use /help to see available commands.")

        ctx_vars = {
            "first_name": from_user.first_name or "there",
            "username": f"@{from_user.username}" if from_user.username else "",
            "user_id": from_user.id,
            "ref": user.start_param or "",
            "course": (user.profile.exam_target if user.profile else "") or "",
            "batch": (user.profile.batch_label if user.profile else "") or "",
        }
        welcome = await WelcomeService(session).resolve_for_user(
            bot_id=bot_record.id,
            is_new=is_new,
            language=lang,
            user_tag_slugs=user_tags,
        )
        menu_svc = MenuService(session)
        markup: InlineKeyboardMarkup | None = None
        if welcome is not None:
            rendered = render_placeholders(welcome.text, ctx_vars)
            if welcome.open_menu_id:
                linked = await menu_svc.get_menu(welcome.open_menu_id)
                if linked and linked.is_enabled:
                    markup = build_menu_markup(linked, user_tags)
        else:
            template = (
                bot_settings.welcome_text
                if bot_settings and bot_settings.welcome_text
                else "Welcome {first_name}! Use /help to explore commands or /support to reach us."
            )
            rendered = render_placeholders(template, ctx_vars)
            home = await menu_svc.get_home_menu(bot_record.id)
            if home is not None:
                markup = build_menu_markup(home, user_tags)

        if is_new:
            await AuditService(session).log(
                action="user.started_bot",
                target_type="telegram_user",
                target_id=str(user.id),
                actor_telegram_id=int(from_user.id),
                actor_label=f"tg:{from_user.id}",
                details={"bot_id": bot_record.id, "start_param": user.start_param},
            )
            await session.commit()
        return BotReply(text=rendered, reply_markup=markup)

    if cmd == "/menu":
        home = await MenuService(session).get_home_menu(bot_record.id)
        if home is None:
            return BotReply(text="No menu is configured yet. Create one in Menu Builder.")
        return BotReply(text=home.title_text, reply_markup=build_menu_markup(home, user_tags))

    if cmd == "/help":
        return BotReply(
            text=(
                "<b>Available Commands</b>\n"
                "• /start — Start or return to the welcome screen\n"
                "• /menu — Open the interactive menu\n"
                "• /help — Show this help message\n"
                "• /support — Contact support\n"
                "• /paysupport — Payment & Telegram Stars refund support\n"
                "• /terms — Terms & refund policy"
            )
        )

    if cmd == "/courses":
        from sqlalchemy import select

        from app.models.education import Course

        courses = (
            await session.execute(
                select(Course).where(Course.deleted_at.is_(None), Course.status == "published").order_by(Course.id.desc())
            )
        ).scalars().all()
        if not courses:
            return BotReply(text="No published courses are available yet.")
        lines = ["<b>Published Courses</b>"]
        for c in courses[:15]:
            price = "Free" if c.price_stars == 0 else f"{c.price_stars} Stars (XTR)"
            lines.append(f"• <b>{c.title}</b> ({c.language}) — {price}")
        return BotReply(text="\n".join(lines))

    if cmd == "/mycourses":
        from sqlalchemy import select

        from app.models.education import Course, Enrolment

        rows = (
            await session.execute(
                select(Course.title, Enrolment.status)
                .join(Enrolment, Enrolment.course_id == Course.id)
                .where(Enrolment.telegram_user_id == int(from_user.id), Enrolment.status == "active")
            )
        ).all()
        if not rows:
            return BotReply(text="You are not enrolled in any courses yet. Use /courses to browse.")
        lines = ["<b>My Courses</b>"] + [f"• {title} ({st})" for title, st in rows]
        return BotReply(text="\n".join(lines))

    if cmd == "/tests":
        from sqlalchemy import select

        from app.models.education import Test

        tests = (
            await session.execute(
                select(Test).where(Test.deleted_at.is_(None), Test.status == "published").order_by(Test.id.desc())
            )
        ).scalars().all()
        if not tests:
            return BotReply(text="No published tests are available yet.")
        lines = ["<b>Available Tests</b>"]
        for t in tests[:15]:
            lines.append(f"• <b>{t.title}</b> — {t.duration_minutes} mins (Neg: -{t.negative_marks})")
        return BotReply(text="\n".join(lines))

    if cmd == "/shop":
        from sqlalchemy import select

        from app.models.shop import Product

        products = (
            await session.execute(
                select(Product).where(Product.deleted_at.is_(None), Product.status == "active").order_by(Product.featured.desc(), Product.id.desc())
            )
        ).scalars().all()
        if not products:
            return BotReply(text="Our digital shop has no active items yet. Check back soon!")
        lines = ["<b>Digital Shop (Telegram Stars — XTR)</b>"]
        for p in products[:15]:
            sub_lbl = " / 30d" if p.is_subscription_30d else ""
            lines.append(f"• <b>{p.name}</b> — {p.price_stars} ⭐ XTR{sub_lbl}")
        lines.append("\nAll digital purchases follow /terms. Payment support: /paysupport")
        return BotReply(text="\n".join(lines))

    if cmd in ("/unsubscribe", "/optout", "/subscribe"):
        from sqlalchemy import select

        from app.models.users import UserPreferences

        prefs = (
            await session.execute(select(UserPreferences).where(UserPreferences.user_id == user.id))
        ).scalar_one_or_none()
        opt_in = cmd == "/subscribe"
        if prefs is None:
            session.add(UserPreferences(user_id=user.id, broadcast_opt_in=opt_in))
        else:
            prefs.broadcast_opt_in = opt_in
        await session.commit()
        return BotReply(
            text="You are now subscribed to announcements." if opt_in else "You have unsubscribed from non-essential broadcasts. Send /subscribe anytime to opt back in."
        )

    if cmd == "/form" and arg:
        form_svc = FormService(session)
        form = await form_svc.get_by_slug(bot_record.id, arg.strip().lower())
        if form is None:
            return BotReply(text="Form not found or currently disabled.")
        prompt = await form_svc.start_bot_form(form, int(from_user.id))
        return BotReply(text=prompt)

    if cmd == "/support":
        sup_svc = SupportService(session, messenger=support_messenger)
        body = arg or "User opened a support request via /support"
        await sup_svc.record_inbound_message(
            bot=bot_record,
            telegram_user_id=int(from_user.id),
            user_label=f"{from_user.first_name or ''} {from_user.last_name or ''}".strip(),
            text=body,
            telegram_message_id=getattr(message, "message_id", None),
        )
        return BotReply(
            text="Your support request has been received. Our team will reply here soon."
        )

    if cmd == "/paysupport":
        return BotReply(
            text=(
                "<b>Payment & Stars (XTR) Support</b>\n"
                "If you have any issue with a Telegram Stars purchase or refund request, "
                "please reply with your order reference or contact the owner. "
                "Eligible digital purchases are handled under /terms."
            )
        )

    if cmd == "/terms":
        terms = (
            owner_settings.support_terms_text
            if owner_settings and owner_settings.support_terms_text
            else "Digital goods and services inside Telegram use Telegram Stars (XTR) only."
        )
        return BotReply(text=f"<b>Terms & Refund Policy</b>\n{terms}")

    # Milestone 3: Continue any active multi-step form session before auto-replies
    if not cmd or cmd in ("/cancel", "/skip"):
        form_svc = FormService(session)
        active_sub = await form_svc.get_active_submission(bot_record.id, int(from_user.id))
        if active_sub is not None:
            doc = getattr(message, "document", None)
            file_id = getattr(doc, "file_id", None) if doc else None
            reply_txt = await form_svc.handle_bot_form_input(
                sub=active_sub, text=text, file_id=file_id
            )
            return BotReply(text=reply_txt)

    # Milestone 2: Evaluate priority-ordered Auto-Replies (with loop prevention)
    ar_match = await AutoReplyService(session).match_rule(
        bot_id=bot_record.id,
        text=text,
        user_language=lang,
        user_tag_slugs=user_tags,
        is_bot_sender=bool(from_user.is_bot),
        record_hit=True,
        telegram_user_id=int(from_user.id),
    )
    if ar_match is not None:
        rule, _ = ar_match
        rendered = render_placeholders(
            rule.response_text,
            {
                "first_name": from_user.first_name or "there",
                "username": f"@{from_user.username}" if from_user.username else "",
                "user_id": from_user.id,
                "ref": user.start_param or "",
            },
        )
        markup = None
        if rule.open_menu_id:
            linked = await MenuService(session).get_menu(rule.open_menu_id)
            if linked and linked.is_enabled:
                markup = build_menu_markup(linked, user_tags)
        return BotReply(text=rendered, reply_markup=markup)

    # Milestone 3: Record unmatched user messages in the Support Inbox (and mirror to Forum Topic if configured)
    if not from_user.is_bot and text:
        await SupportService(session, messenger=support_messenger).record_inbound_message(
            bot=bot_record,
            telegram_user_id=int(from_user.id),
            user_label=f"{from_user.first_name or ''} {from_user.last_name or ''}".strip(),
            text=text,
            telegram_message_id=getattr(message, "message_id", None),
        )

    return BotReply(
        text="Message received! Use /menu or /help to explore available options."
    )


async def handle_working_bot_message(
    message: Message,
    *,
    session: AsyncSession,
    bot_record: ConnectedBot,
    settings: Settings,
) -> str:
    """Compatibility helper returning just the reply text."""
    return (
        await handle_working_bot_message_rich(
            message, session=session, bot_record=bot_record, settings=settings
        )
    ).text


async def handle_working_bot_callback(
    *,
    callback_data: str,
    from_user_id: int,
    session: AsyncSession,
    bot_record: ConnectedBot,
) -> BotReply:
    """Handle inline menu navigation, Back/Home, and tracked button clicks."""
    user_svc = UserService(session)
    user = await user_svc.repo.get_by_bot_and_tg_id(bot_record.id, from_user_id)
    if user and user.is_banned:
        return BotReply(text="Your access to this bot has been restricted.")

    user_tags = await _load_user_tag_slugs(session, user.id) if user else set()
    menu_svc = MenuService(session)

    if callback_data == "nav:home":
        home = await menu_svc.get_home_menu(bot_record.id)
        if home is None:
            return BotReply(text="Home menu is currently unavailable.")
        return BotReply(text=home.title_text, reply_markup=build_menu_markup(home, user_tags), edit_message=True)

    if callback_data.startswith("nav:menu:"):
        try:
            target_id = int(callback_data.split(":", 2)[2])
        except ValueError:
            return BotReply(text="Invalid menu reference.")
        target = await menu_svc.get_menu(target_id)
        if target is None or target.bot_id != bot_record.id or not target.is_enabled:
            return BotReply(text="That menu is no longer available.")
        return BotReply(text=target.title_text, reply_markup=build_menu_markup(target, user_tags), edit_message=True)

    found = await menu_svc.find_item_by_callback(bot_record.id, callback_data)
    if found is None:
        return BotReply(text="This button is no longer active.")

    menu, item = found
    await menu_svc.record_click(bot_id=bot_record.id, menu_item=item, telegram_user_id=from_user_id)

    if item.action_type == "home":
        home = await menu_svc.get_home_menu(bot_record.id)
        if home:
            return BotReply(text=home.title_text, reply_markup=build_menu_markup(home, user_tags), edit_message=True)
    if item.action_type == "back" and menu.parent_menu_id:
        parent = await menu_svc.get_menu(menu.parent_menu_id)
        if parent and parent.is_enabled:
            return BotReply(text=parent.title_text, reply_markup=build_menu_markup(parent, user_tags), edit_message=True)
    if item.action_type == "menu" and item.target_menu_id:
        target = await menu_svc.get_menu(item.target_menu_id)
        if target and target.bot_id == bot_record.id and target.is_enabled:
            return BotReply(text=target.title_text, reply_markup=build_menu_markup(target, user_tags), edit_message=True)
    if item.action_type == "message":
        return BotReply(text=item.action_value or item.label, reply_markup=build_menu_markup(menu, user_tags))
    if item.action_type == "form":
        form_svc = FormService(session)
        form = await form_svc.get_by_slug(bot_record.id, item.action_value.strip().lower())
        if form is None:
            return BotReply(text="That form is currently unavailable.")
        prompt = await form_svc.start_bot_form(form, from_user_id)
        return BotReply(text=prompt)

    return BotReply(
        text=f"Selected: {item.label}. Full {item.action_type} module opens in an upcoming milestone.",
        reply_markup=build_menu_markup(menu, user_tags),
    )


def build_working_router(
    settings: Settings,
    bot_record: ConnectedBot,
    session_factory,
) -> Router:
    router = Router(name=f"working_router_{bot_record.id}")

    from aiogram import F
    from aiogram.types import PreCheckoutQuery

    from app.services.shop_service import ShopService

    @router.pre_checkout_query()
    async def on_pre_checkout(query: PreCheckoutQuery) -> None:
        async with session_factory() as session:
            ok, err_msg = await ShopService(session).validate_pre_checkout_query(
                order_ref=query.invoice_payload,
                telegram_user_id=int(query.from_user.id),
                currency=query.currency,
                total_amount=int(query.total_amount),
            )
        await query.answer(ok=ok, error_message=err_msg if not ok else None)

    @router.message(F.successful_payment)
    async def on_successful_payment(message: Message) -> None:
        sp = message.successful_payment
        if sp is None or message.from_user is None:
            return
        async with session_factory() as session:
            _, order, is_dup = await ShopService(session).process_successful_payment(
                bot_id=bot_record.id,
                order_ref=sp.invoice_payload,
                telegram_user_id=int(message.from_user.id),
                currency=sp.currency,
                total_amount=int(sp.total_amount),
                telegram_payment_charge_id=sp.telegram_payment_charge_id,
                provider_payment_charge_id=sp.provider_payment_charge_id or None,
                is_subscription_payment=bool(getattr(sp, "is_recurring", False)),
            )
        if not is_dup:
            await message.answer(
                f"Payment received ({sp.total_amount} Stars XTR) for order <b>{order.order_ref}</b>! "
                f"Fulfilment status: {order.fulfilment_status}."
            )

    @router.message()
    async def on_message(message: Message) -> None:
        async with session_factory() as session:
            fresh_bot = await session.get(ConnectedBot, bot_record.id)
            if fresh_bot is None or not fresh_bot.is_enabled:
                return
            reply = await handle_working_bot_message_rich(
                message,
                session=session,
                bot_record=fresh_bot,
                settings=settings,
            )
        if reply.text:
            await message.answer(reply.text, reply_markup=reply.reply_markup)

    @router.callback_query()
    async def on_callback(query: CallbackQuery) -> None:
        await query.answer()
        if not query.data or not query.from_user:
            return
        async with session_factory() as session:
            fresh_bot = await session.get(ConnectedBot, bot_record.id)
            if fresh_bot is None or not fresh_bot.is_enabled:
                return
            reply = await handle_working_bot_callback(
                callback_data=query.data,
                from_user_id=int(query.from_user.id),
                session=session,
                bot_record=fresh_bot,
            )
        if query.message and reply.text:
            if reply.edit_message:
                try:
                    await query.message.edit_text(reply.text, reply_markup=reply.reply_markup)
                    return
                except Exception:
                    pass
            await query.message.answer(reply.text, reply_markup=reply.reply_markup)

    return router
