"""Domain services for Milestone 2: Welcomes, Menus (Bot API 9.4 styles), Templates, Auto-Replies, Segments & Basic Analytics."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.models.bots import TelegramUpdate
from app.models.core_bot import (
    AutoReplyLog,
    AutoReplyRule,
    Menu,
    MenuClickEvent,
    MenuItem,
    MessageTemplate,
    WelcomeMessage,
)
from app.models.system import OwnerSettings, StaffUser
from app.models.users import TelegramUser, UserTag, UserTagAssignment
from app.schemas.core_bot import (
    AutoReplyCreateRequest,
    AutoReplyUpdateRequest,
    BasicAnalyticsOut,
    MenuCreateRequest,
    MenuItemInput,
    MenuItemOut,
    MenuOut,
    MenuUpdateRequest,
    SegmentFilters,
    TemplateCreateRequest,
    TemplateUpdateRequest,
    WelcomeCreateRequest,
    WelcomeUpdateRequest,
)
from app.services.audit_service import AuditService

VALID_BUTTON_STYLES = {"default", "primary", "success", "danger"}


def slugify(value: str, max_len: int = 64) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9\u0900-\u097F]+", "-", value.strip().lower()).strip("-")
    return cleaned[:max_len] or "item"


def render_placeholders(template: str, context: dict[str, Any]) -> str:
    """Safely substitute known {placeholders} without raising on unknown braces."""
    result = template
    for key, val in context.items():
        result = result.replace("{" + key + "}", "" if val is None else str(val))
    return result


def validate_menu_integrity(menu: Menu, existing_menu_ids: set[int]) -> list[str]:
    """Return list of broken-link, duplicate-callback, or empty-action warnings."""
    issues: list[str] = []
    seen_callbacks: set[str] = set()
    for item in menu.items:
        if item.callback_data:
            if item.callback_data in seen_callbacks:
                issues.append(f"Duplicate callback_data '{item.callback_data}' on button '{item.label}'")
            seen_callbacks.add(item.callback_data)
            if len(item.callback_data.encode("utf-8")) > 64:
                issues.append(f"callback_data exceeds 64 bytes on button '{item.label}'")
        if item.action_type == "url" and not item.action_value.startswith(("https://", "http://", "tg://")):
            issues.append(f"Button '{item.label}' has invalid URL '{item.action_value}'")
        if item.action_type == "menu":
            if not item.target_menu_id or item.target_menu_id not in existing_menu_ids:
                issues.append(f"Button '{item.label}' points to a missing submenu")
    return issues


def serialize_menu(menu: Menu, existing_menu_ids: set[int] | None = None) -> MenuOut:
    ids = existing_menu_ids if existing_menu_ids is not None else {menu.id}
    return MenuOut(
        id=menu.id,
        bot_id=menu.bot_id,
        slug=menu.slug,
        name=menu.name,
        title_text=menu.title_text,
        parent_menu_id=menu.parent_menu_id,
        is_home=menu.is_home,
        is_enabled=menu.is_enabled,
        show_back_button=menu.show_back_button,
        show_home_button=menu.show_home_button,
        visibility_tag_slugs=list(menu.visibility_tag_slugs or []),
        items=[
            MenuItemOut(
                id=i.id,
                menu_id=i.menu_id,
                label=i.label,
                row_index=i.row_index,
                col_index=i.col_index,
                action_type=i.action_type,
                action_value=i.action_value,
                callback_data=i.callback_data,
                target_menu_id=i.target_menu_id,
                style=i.style,
                icon_custom_emoji_id=i.icon_custom_emoji_id,
                visibility_tag_slugs=list(i.visibility_tag_slugs or []),
                is_enabled=i.is_enabled,
                click_count=i.click_count,
            )
            for i in menu.items
        ],
        validation_issues=validate_menu_integrity(menu, ids),
        updated_at=menu.updated_at,
    )


def _make_inline_button(
    *,
    text: str,
    url: str | None = None,
    callback_data: str | None = None,
    style: str = "default",
    icon_custom_emoji_id: str | None = None,
) -> InlineKeyboardButton:
    """Build an aiogram InlineKeyboardButton honoring Bot API 9.4 `style` when supported."""
    kwargs: dict[str, Any] = {"text": text}
    if url:
        kwargs["url"] = url
    else:
        kwargs["callback_data"] = callback_data or "noop"
    fields = getattr(InlineKeyboardButton, "model_fields", {})
    if style in VALID_BUTTON_STYLES and style != "default" and "style" in fields:
        kwargs["style"] = style
    if icon_custom_emoji_id and "icon_custom_emoji_id" in fields:
        kwargs["icon_custom_emoji_id"] = icon_custom_emoji_id
    return InlineKeyboardButton(**kwargs)


def build_menu_markup(menu: Menu, user_tag_slugs: set[str] | None = None) -> InlineKeyboardMarkup:
    """Build Telegram InlineKeyboardMarkup from a Menu, respecting visibility tags, Back/Home, and styles."""
    tags = user_tag_slugs or set()
    rows_map: dict[int, list[InlineKeyboardButton]] = defaultdict(list)

    for item in sorted(menu.items, key=lambda x: (x.row_index, x.col_index, x.id)):
        if not item.is_enabled:
            continue
        req = set(item.visibility_tag_slugs or [])
        if req and not (req & tags):
            continue
        if item.action_type == "url":
            btn = _make_inline_button(
                text=item.label,
                url=item.action_value,
                style=item.style,
                icon_custom_emoji_id=item.icon_custom_emoji_id,
            )
        else:
            cb = item.callback_data or f"mi:{menu.id}:{item.id}"
            btn = _make_inline_button(
                text=item.label,
                callback_data=cb[:64],
                style=item.style,
                icon_custom_emoji_id=item.icon_custom_emoji_id,
            )
        rows_map[item.row_index].append(btn)

    keyboard = [rows_map[k] for k in sorted(rows_map)]

    nav_row: list[InlineKeyboardButton] = []
    if menu.show_back_button and menu.parent_menu_id:
        nav_row.append(_make_inline_button(text="⬅ Back", callback_data=f"nav:menu:{menu.parent_menu_id}"))
    if menu.show_home_button and not menu.is_home:
        nav_row.append(_make_inline_button(text="🏠 Home", callback_data="nav:home"))
    if nav_row:
        keyboard.append(nav_row)

    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def _is_within_time_window(from_hhmm: str | None, to_hhmm: str | None, tz_name: str, now_utc: datetime | None = None) -> bool:
    if not from_hhmm or not to_hhmm:
        return True
    now_local = (now_utc or datetime.now(UTC)).astimezone(ZoneInfo(tz_name))
    cur = now_local.hour * 60 + now_local.minute
    fh, fm = map(int, from_hhmm.split(":"))
    th, tm = map(int, to_hhmm.split(":"))
    start = fh * 60 + fm
    end = th * 60 + tm
    if start <= end:
        return start <= cur <= end
    # Overnight window (e.g. 22:00 - 06:00)
    return cur >= start or cur <= end


# ---------- Welcome Message Service ----------
class WelcomeService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.audit = AuditService(session)

    async def list_welcomes(self, bot_id: int | None = None) -> list[WelcomeMessage]:
        stmt = select(WelcomeMessage).where(WelcomeMessage.deleted_at.is_(None))
        if bot_id is not None:
            stmt = stmt.where(WelcomeMessage.bot_id == bot_id)
        stmt = stmt.order_by(WelcomeMessage.bot_id.asc(), WelcomeMessage.is_default.desc(), WelcomeMessage.id.desc())
        return list((await self.session.execute(stmt)).scalars().all())

    async def create(self, data: WelcomeCreateRequest, actor: StaffUser) -> WelcomeMessage:
        welcome = WelcomeMessage(
            bot_id=data.bot_id,
            name=data.name.strip(),
            audience=data.audience,
            audience_tag_slug=data.audience_tag_slug,
            language=data.language,
            text=data.text,
            media_type=data.media_type,
            media_url=data.media_url,
            media_file_id=data.media_file_id,
            buttons=[b.model_dump() for b in data.buttons],
            open_menu_id=data.open_menu_id,
            confirmation_text=data.confirmation_text,
            status="draft",
            version=1,
            is_default=data.is_default,
        )
        self.session.add(welcome)
        await self.session.flush()
        await self.audit.log(
            action="welcome.created",
            target_type="welcome_message",
            target_id=str(welcome.id),
            actor=actor,
            details={"name": welcome.name, "audience": welcome.audience, "language": welcome.language},
        )
        await self.session.commit()
        return welcome

    async def update(self, welcome: WelcomeMessage, data: WelcomeUpdateRequest, actor: StaffUser) -> WelcomeMessage:
        payload = data.model_dump(exclude_unset=True)
        content_changed = False
        for k, v in payload.items():
            if k == "buttons" and v is not None:
                v = [b.model_dump() if hasattr(b, "model_dump") else b for b in v]
                content_changed = True
            if k in ("text", "media_url", "media_type", "confirmation_text"):
                content_changed = True
            if k == "status" and v == "published":
                welcome.published_at = utcnow()
            setattr(welcome, k, v)
        if content_changed:
            welcome.version += 1

        await self.audit.log(
            action="welcome.updated",
            target_type="welcome_message",
            target_id=str(welcome.id),
            actor=actor,
            details={"version": welcome.version, "status": welcome.status},
        )
        await self.session.commit()
        await self.session.refresh(welcome)
        return welcome

    async def resolve_for_user(
        self,
        *,
        bot_id: int,
        is_new: bool,
        language: str,
        user_tag_slugs: set[str],
    ) -> WelcomeMessage | None:
        stmt = (
            select(WelcomeMessage)
            .where(
                WelcomeMessage.bot_id == bot_id,
                WelcomeMessage.deleted_at.is_(None),
                WelcomeMessage.status == "published",
            )
            .order_by(WelcomeMessage.is_default.desc(), WelcomeMessage.version.desc(), WelcomeMessage.id.desc())
        )
        candidates = list((await self.session.execute(stmt)).scalars().all())
        if not candidates:
            return None

        lang = "hi" if (language or "").startswith("hi") else "en"

        def _score(w: WelcomeMessage) -> int:
            # Filter out incompatible audiences/languages
            if w.language not in ("any", lang):
                return -1
            if w.audience == "new" and not is_new:
                return -1
            if w.audience == "returning" and is_new:
                return -1
            if w.audience == "tag" and (not w.audience_tag_slug or w.audience_tag_slug not in user_tag_slugs):
                return -1
            score = 0
            if w.audience == "tag":
                score += 40
            elif w.audience in ("new", "returning"):
                score += 30
            elif w.audience == "all":
                score += 10
            if w.language == lang:
                score += 10
            if w.is_default:
                score += 5
            return score

        ranked = [(s, w) for w in candidates if (s := _score(w)) >= 0]
        if not ranked:
            return None
        ranked.sort(key=lambda pair: (pair[0], pair[1].published_at or pair[1].updated_at), reverse=True)
        return ranked[0][1]


# ---------- Menu Builder Service ----------
class MenuService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.audit = AuditService(session)

    async def list_menus(self, bot_id: int | None = None) -> list[Menu]:
        stmt = select(Menu).where(Menu.deleted_at.is_(None))
        if bot_id is not None:
            stmt = stmt.where(Menu.bot_id == bot_id)
        stmt = stmt.order_by(Menu.is_home.desc(), Menu.id.asc())
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_menu(self, menu_id: int) -> Menu | None:
        stmt = select(Menu).where(Menu.id == menu_id, Menu.deleted_at.is_(None))
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_home_menu(self, bot_id: int) -> Menu | None:
        stmt = (
            select(Menu)
            .where(
                Menu.bot_id == bot_id,
                Menu.deleted_at.is_(None),
                Menu.is_home.is_(True),
                Menu.is_enabled.is_(True),
            )
            .order_by(Menu.id.asc())
        )
        return (await self.session.execute(stmt)).scalars().first()

    async def create(self, data: MenuCreateRequest, actor: StaffUser) -> Menu:
        slug = slugify(data.slug or data.name, 80)
        exists = (
            await self.session.execute(
                select(Menu).where(Menu.bot_id == data.bot_id, Menu.slug == slug, Menu.deleted_at.is_(None))
            )
        ).scalar_one_or_none()
        if exists is not None:
            raise HTTPException(status_code=409, detail=f"Menu slug '{slug}' already exists for this bot")

        if data.is_home:
            # Ensure a single home menu per bot
            for m in await self.list_menus(data.bot_id):
                m.is_home = False

        menu = Menu(
            bot_id=data.bot_id,
            slug=slug,
            name=data.name.strip(),
            title_text=data.title_text,
            parent_menu_id=data.parent_menu_id,
            is_home=data.is_home,
            is_enabled=data.is_enabled,
            show_back_button=data.show_back_button,
            show_home_button=data.show_home_button,
            visibility_tag_slugs=data.visibility_tag_slugs,
        )
        self.session.add(menu)
        await self.session.flush()
        await self.audit.log(
            action="menu.created",
            target_type="menu",
            target_id=str(menu.id),
            actor=actor,
            details={"name": menu.name, "slug": menu.slug, "is_home": menu.is_home},
        )
        await self.session.commit()
        await self.session.refresh(menu)
        return menu

    async def update(self, menu: Menu, data: MenuUpdateRequest, actor: StaffUser) -> Menu:
        if data.is_home is True:
            for other in await self.list_menus(menu.bot_id):
                if other.id != menu.id:
                    other.is_home = False
        for k, v in data.model_dump(exclude_unset=True).items():
            setattr(menu, k, v)
        await self.audit.log(
            action="menu.updated",
            target_type="menu",
            target_id=str(menu.id),
            actor=actor,
            details={"name": menu.name, "is_enabled": menu.is_enabled},
        )
        await self.session.commit()
        await self.session.refresh(menu)
        return menu

    async def duplicate(self, source: Menu, actor: StaffUser) -> Menu:
        new_slug = f"{source.slug[:68]}-copy-{int(utcnow().timestamp()) % 10000}"
        clone = Menu(
            bot_id=source.bot_id,
            slug=new_slug,
            name=f"{source.name} (Copy)",
            title_text=source.title_text,
            parent_menu_id=source.parent_menu_id,
            is_home=False,
            is_enabled=False,
            show_back_button=source.show_back_button,
            show_home_button=source.show_home_button,
            visibility_tag_slugs=list(source.visibility_tag_slugs or []),
        )
        self.session.add(clone)
        await self.session.flush()
        for idx, item in enumerate(source.items):
            cb = f"mi:{clone.id}:{idx}" if item.action_type != "url" else None
            self.session.add(
                MenuItem(
                    menu_id=clone.id,
                    label=item.label,
                    row_index=item.row_index,
                    col_index=item.col_index,
                    action_type=item.action_type,
                    action_value=item.action_value,
                    callback_data=cb,
                    target_menu_id=item.target_menu_id,
                    style=item.style,
                    icon_custom_emoji_id=item.icon_custom_emoji_id,
                    visibility_tag_slugs=list(item.visibility_tag_slugs or []),
                    is_enabled=item.is_enabled,
                )
            )
        await self.audit.log(
            action="menu.duplicated",
            target_type="menu",
            target_id=str(clone.id),
            actor=actor,
            details={"source_menu_id": source.id},
        )
        await self.session.commit()
        await self.session.refresh(clone)
        return clone

    async def replace_items(self, menu: Menu, items: list[MenuItemInput], actor: StaffUser) -> Menu:
        seen_cb: set[str] = set()
        for idx, item in enumerate(items):
            cb = item.callback_data.strip() if item.callback_data else None
            if item.action_type != "url":
                if not cb:
                    cb = f"mi:{menu.id}:{idx}"
                if len(cb.encode("utf-8")) > 64:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Button '{item.label}' callback_data exceeds Telegram's 64-byte limit",
                    )
                if cb in seen_cb:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Duplicate callback_data '{cb}' detected in menu",
                    )
                seen_cb.add(cb)
            elif not item.action_value.startswith(("https://", "http://", "tg://")):
                raise HTTPException(
                    status_code=400,
                    detail=f"URL button '{item.label}' must start with https://, http://, or tg://",
                )

            if item.action_type == "menu" and item.target_menu_id:
                target = await self.get_menu(item.target_menu_id)
                if target is None or target.bot_id != menu.bot_id:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Button '{item.label}' targets a non-existent or cross-bot submenu",
                    )

        await self.session.execute(delete(MenuItem).where(MenuItem.menu_id == menu.id))
        await self.session.flush()
        for idx, item in enumerate(items):
            cb = None if item.action_type == "url" else (item.callback_data.strip() if item.callback_data else f"mi:{menu.id}:{idx}")
            self.session.add(
                MenuItem(
                    menu_id=menu.id,
                    label=item.label.strip(),
                    row_index=item.row_index,
                    col_index=item.col_index,
                    action_type=item.action_type,
                    action_value=item.action_value,
                    callback_data=cb,
                    target_menu_id=item.target_menu_id,
                    style=item.style,
                    icon_custom_emoji_id=item.icon_custom_emoji_id,
                    visibility_tag_slugs=item.visibility_tag_slugs,
                    is_enabled=item.is_enabled,
                )
            )
        await self.audit.log(
            action="menu.items_updated",
            target_type="menu",
            target_id=str(menu.id),
            actor=actor,
            details={"item_count": len(items)},
        )
        await self.session.commit()
        await self.session.refresh(menu)
        return menu

    async def record_click(self, *, bot_id: int, menu_item: MenuItem, telegram_user_id: int) -> None:
        menu_item.click_count += 1
        self.session.add(
            MenuClickEvent(
                bot_id=bot_id,
                menu_id=menu_item.menu_id,
                menu_item_id=menu_item.id,
                telegram_user_id=telegram_user_id,
                clicked_at=utcnow(),
            )
        )
        await self.session.commit()

    async def find_item_by_callback(self, bot_id: int, callback_data: str) -> tuple[Menu, MenuItem] | None:
        stmt = (
            select(Menu, MenuItem)
            .join(MenuItem, MenuItem.menu_id == Menu.id)
            .where(
                Menu.bot_id == bot_id,
                Menu.deleted_at.is_(None),
                Menu.is_enabled.is_(True),
                MenuItem.callback_data == callback_data,
                MenuItem.is_enabled.is_(True),
            )
        )
        row = (await self.session.execute(stmt)).first()
        return (row[0], row[1]) if row else None


# ---------- Templates Service ----------
class TemplateService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.audit = AuditService(session)

    async def list_all(self) -> list[MessageTemplate]:
        stmt = (
            select(MessageTemplate)
            .where(MessageTemplate.deleted_at.is_(None))
            .order_by(MessageTemplate.category.asc(), MessageTemplate.name.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def create(self, data: TemplateCreateRequest, actor: StaffUser) -> MessageTemplate:
        slug = slugify(data.slug or data.name, 80)
        exists = (
            await self.session.execute(
                select(MessageTemplate).where(
                    MessageTemplate.slug == slug, MessageTemplate.deleted_at.is_(None)
                )
            )
        ).scalar_one_or_none()
        if exists:
            raise HTTPException(status_code=409, detail=f"Template slug '{slug}' already exists")
        tpl = MessageTemplate(
            slug=slug,
            name=data.name.strip(),
            category=data.category.strip(),
            language=data.language,
            text=data.text,
            media_type=data.media_type,
            media_url=data.media_url,
            buttons=[b.model_dump() for b in data.buttons],
            is_enabled=data.is_enabled,
        )
        self.session.add(tpl)
        await self.session.flush()
        await self.audit.log(
            action="template.created",
            target_type="message_template",
            target_id=slug,
            actor=actor,
            details={"name": tpl.name, "category": tpl.category},
        )
        await self.session.commit()
        return tpl

    async def update(self, tpl: MessageTemplate, data: TemplateUpdateRequest, actor: StaffUser) -> MessageTemplate:
        for k, v in data.model_dump(exclude_unset=True).items():
            if k == "buttons" and v is not None:
                v = [b.model_dump() if hasattr(b, "model_dump") else b for b in v]
            setattr(tpl, k, v)
        await self.audit.log(
            action="template.updated",
            target_type="message_template",
            target_id=tpl.slug,
            actor=actor,
            details={"name": tpl.name, "is_enabled": tpl.is_enabled},
        )
        await self.session.commit()
        await self.session.refresh(tpl)
        return tpl


# ---------- Auto-Reply Service ----------
class AutoReplyService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.audit = AuditService(session)

    async def list_rules(self, bot_id: int | None = None) -> list[AutoReplyRule]:
        stmt = select(AutoReplyRule).where(AutoReplyRule.deleted_at.is_(None))
        if bot_id is not None:
            stmt = stmt.where(AutoReplyRule.bot_id == bot_id)
        stmt = stmt.order_by(AutoReplyRule.priority.asc(), AutoReplyRule.id.asc())
        return list((await self.session.execute(stmt)).scalars().all())

    async def create(self, data: AutoReplyCreateRequest, actor: StaffUser) -> AutoReplyRule:
        if data.match_type != "fallback" and not [t for t in data.triggers if t.strip()]:
            raise HTTPException(
                status_code=400, detail="At least one trigger phrase is required (unless match_type is 'fallback')"
            )
        rule = AutoReplyRule(
            bot_id=data.bot_id,
            name=data.name.strip(),
            match_type=data.match_type,
            triggers=[t.strip() for t in data.triggers if t.strip()],
            case_sensitive=data.case_sensitive,
            priority=data.priority,
            required_tag_slug=data.required_tag_slug,
            language=data.language,
            response_text=data.response_text,
            media_type=data.media_type,
            media_url=data.media_url,
            buttons=[b.model_dump() for b in data.buttons],
            open_menu_id=data.open_menu_id,
            delay_seconds=data.delay_seconds,
            active_from_hhmm=data.active_from_hhmm,
            active_to_hhmm=data.active_to_hhmm,
            is_enabled=data.is_enabled,
        )
        self.session.add(rule)
        await self.session.flush()
        await self.audit.log(
            action="auto_reply.created",
            target_type="auto_reply_rule",
            target_id=str(rule.id),
            actor=actor,
            details={"name": rule.name, "match_type": rule.match_type, "priority": rule.priority},
        )
        await self.session.commit()
        return rule

    async def update(self, rule: AutoReplyRule, data: AutoReplyUpdateRequest, actor: StaffUser) -> AutoReplyRule:
        for k, v in data.model_dump(exclude_unset=True).items():
            if k == "buttons" and v is not None:
                v = [b.model_dump() if hasattr(b, "model_dump") else b for b in v]
            if k == "triggers" and v is not None:
                v = [t.strip() for t in v if t.strip()]
            setattr(rule, k, v)
        await self.audit.log(
            action="auto_reply.updated",
            target_type="auto_reply_rule",
            target_id=str(rule.id),
            actor=actor,
            details={"name": rule.name, "is_enabled": rule.is_enabled},
        )
        await self.session.commit()
        await self.session.refresh(rule)
        return rule

    async def match_rule(
        self,
        *,
        bot_id: int,
        text: str,
        user_language: str,
        user_tag_slugs: set[str],
        is_bot_sender: bool = False,
        record_hit: bool = True,
        telegram_user_id: int = 0,
        now_utc: datetime | None = None,
    ) -> tuple[AutoReplyRule, str] | None:
        """Evaluate rules by priority; prevents bot-to-bot loops by ignoring bot senders."""
        if is_bot_sender or not text.strip():
            return None

        owner_settings = await self.session.get(OwnerSettings, 1)
        tz_name = owner_settings.default_timezone if owner_settings else "Asia/Kolkata"

        stmt = (
            select(AutoReplyRule)
            .where(
                AutoReplyRule.bot_id == bot_id,
                AutoReplyRule.deleted_at.is_(None),
                AutoReplyRule.is_enabled.is_(True),
            )
            .order_by(AutoReplyRule.priority.asc(), AutoReplyRule.id.asc())
        )
        rules = list((await self.session.execute(stmt)).scalars().all())
        lang = "hi" if (user_language or "").startswith("hi") else "en"
        fallback_rule: AutoReplyRule | None = None

        for rule in rules:
            if rule.language not in ("any", lang):
                continue
            if rule.required_tag_slug and rule.required_tag_slug not in user_tag_slugs:
                continue
            if not _is_within_time_window(rule.active_from_hhmm, rule.active_to_hhmm, tz_name, now_utc):
                continue

            if rule.match_type == "fallback":
                if fallback_rule is None:
                    fallback_rule = rule
                continue

            candidate = text.strip() if rule.case_sensitive else text.strip().lower()
            for trig in rule.triggers or []:
                t = trig.strip() if rule.case_sensitive else trig.strip().lower()
                if not t:
                    continue
                matched = False
                if rule.match_type == "exact" and candidate == t:
                    matched = True
                elif rule.match_type == "contains" and t in candidate:
                    matched = True
                elif rule.match_type == "command":
                    cmd = candidate.split()[0].split("@")[0] if candidate.startswith("/") else ""
                    if cmd and (cmd == t or cmd == f"/{t.lstrip('/')}"):
                        matched = True

                if matched:
                    if record_hit:
                        rule.hit_count += 1
                        self.session.add(
                            AutoReplyLog(
                                bot_id=bot_id,
                                rule_id=rule.id,
                                telegram_user_id=telegram_user_id,
                                matched_text=text[:500],
                                matched_trigger=trig[:200],
                                created_at=utcnow(),
                            )
                        )
                        await self.session.commit()
                    return rule, trig

        if fallback_rule is not None:
            if record_hit:
                fallback_rule.hit_count += 1
                self.session.add(
                    AutoReplyLog(
                        bot_id=bot_id,
                        rule_id=fallback_rule.id,
                        telegram_user_id=telegram_user_id,
                        matched_text=text[:500],
                        matched_trigger="__fallback__",
                        created_at=utcnow(),
                    )
                )
                await self.session.commit()
            return fallback_rule, "__fallback__"
        return None


# ---------- Dynamic User Segments ----------
async def count_segment_users(session: AsyncSession, raw_filters: dict[str, Any]) -> int:
    f = SegmentFilters.model_validate(raw_filters or {})
    stmt = select(func.count(func.distinct(TelegramUser.id))).where(TelegramUser.deleted_at.is_(None))
    if f.bot_id is not None:
        stmt = stmt.where(TelegramUser.bot_id == f.bot_id)
    if f.exclude_blocked:
        stmt = stmt.where(TelegramUser.is_blocked.is_(False))
    if f.exclude_banned:
        stmt = stmt.where(TelegramUser.is_banned.is_(False))
    if f.language == "hi":
        stmt = stmt.where(TelegramUser.language_code.ilike("hi%"))
    elif f.language == "en":
        stmt = stmt.where(TelegramUser.language_code.ilike("en%"))
    if f.active_within_days is not None:
        cutoff = datetime.now(UTC) - timedelta(days=f.active_within_days)
        stmt = stmt.where(TelegramUser.last_seen_at >= cutoff)
    if f.start_param_prefix:
        stmt = stmt.where(TelegramUser.start_param.ilike(f"{f.start_param_prefix}%"))
    if f.min_messages is not None:
        stmt = stmt.where(TelegramUser.message_count >= f.min_messages)
    if f.tag_slugs:
        stmt = (
            stmt.join(UserTagAssignment, UserTagAssignment.user_id == TelegramUser.id)
            .join(UserTag, UserTag.id == UserTagAssignment.tag_id)
            .where(UserTag.slug.in_(f.tag_slugs))
        )
    return int((await session.execute(stmt)).scalar_one())


# ---------- Basic Bot Analytics ----------
async def get_basic_analytics(session: AsyncSession, bot_id: int | None = None) -> BasicAnalyticsOut:
    owner_settings = await session.get(OwnerSettings, 1)
    tz_name = owner_settings.default_timezone if owner_settings else "Asia/Kolkata"
    tz = ZoneInfo(tz_name)
    now_utc = datetime.now(UTC)
    seven_days_ago = now_utc - timedelta(days=7)

    user_base = select(TelegramUser).where(TelegramUser.deleted_at.is_(None))
    upd_base = select(TelegramUpdate).where(TelegramUpdate.received_at >= seven_days_ago)
    if bot_id is not None:
        user_base = user_base.where(TelegramUser.bot_id == bot_id)
        upd_base = upd_base.where(TelegramUpdate.bot_id == bot_id)

    total_users = int(
        (await session.execute(select(func.count()).select_from(user_base.subquery()))).scalar_one()
    )
    new_users_7d = int(
        (
            await session.execute(
                select(func.count()).select_from(
                    user_base.where(TelegramUser.first_seen_at >= seven_days_ago).subquery()
                )
            )
        ).scalar_one()
    )
    active_users_7d = int(
        (
            await session.execute(
                select(func.count()).select_from(
                    user_base.where(TelegramUser.last_seen_at >= seven_days_ago).subquery()
                )
            )
        ).scalar_one()
    )
    blocked_users = int(
        (
            await session.execute(
                select(func.count()).select_from(
                    user_base.where(TelegramUser.is_blocked.is_(True)).subquery()
                )
            )
        ).scalar_one()
    )
    updates_received_7d = int(
        (await session.execute(select(func.count()).select_from(upd_base.subquery()))).scalar_one()
    )
    updates_failed_7d = int(
        (
            await session.execute(
                select(func.count()).select_from(
                    upd_base.where(TelegramUpdate.status == "failed").subquery()
                )
            )
        ).scalar_one()
    )

    # Daily new users over last 7 days in owner TZ
    recent_users = (
        await session.execute(user_base.where(TelegramUser.first_seen_at >= seven_days_ago))
    ).scalars().all()
    buckets: dict[str, int] = {}
    for i in range(6, -1, -1):
        day = (now_utc.astimezone(tz) - timedelta(days=i)).strftime("%Y-%m-%d")
        buckets[day] = 0
    for u in recent_users:
        dt = u.first_seen_at.replace(tzinfo=UTC) if u.first_seen_at.tzinfo is None else u.first_seen_at
        key = dt.astimezone(tz).strftime("%Y-%m-%d")
        if key in buckets:
            buckets[key] += 1
    daily_new_users = [{"date": k, "count": v} for k, v in buckets.items()]

    # Top clicked menu buttons
    btn_stmt = select(MenuItem.id, MenuItem.label, MenuItem.click_count, Menu.name).join(
        Menu, Menu.id == MenuItem.menu_id
    ).where(Menu.deleted_at.is_(None), MenuItem.click_count > 0)
    if bot_id is not None:
        btn_stmt = btn_stmt.where(Menu.bot_id == bot_id)
    btn_rows = (
        await session.execute(btn_stmt.order_by(MenuItem.click_count.desc()).limit(10))
    ).all()
    top_menu_buttons = [
        {"id": r[0], "label": r[1], "clicks": r[2], "menu_name": r[3]} for r in btn_rows
    ]

    # Top auto-replies
    ar_stmt = select(AutoReplyRule.id, AutoReplyRule.name, AutoReplyRule.hit_count).where(
        AutoReplyRule.deleted_at.is_(None), AutoReplyRule.hit_count > 0
    )
    if bot_id is not None:
        ar_stmt = ar_stmt.where(AutoReplyRule.bot_id == bot_id)
    ar_rows = (
        await session.execute(ar_stmt.order_by(AutoReplyRule.hit_count.desc()).limit(10))
    ).all()
    top_auto_replies = [{"id": r[0], "name": r[1], "hits": r[2]} for r in ar_rows]

    # Top start parameters
    sp_stmt = select(TelegramUser.start_param, func.count(TelegramUser.id)).where(
        TelegramUser.deleted_at.is_(None),
        TelegramUser.start_param.is_not(None),
        TelegramUser.start_param != "",
    )
    if bot_id is not None:
        sp_stmt = sp_stmt.where(TelegramUser.bot_id == bot_id)
    sp_rows = (
        await session.execute(
            sp_stmt.group_by(TelegramUser.start_param)
            .order_by(func.count(TelegramUser.id).desc())
            .limit(10)
        )
    ).all()
    top_start_params = [{"start_param": r[0], "users": int(r[1])} for r in sp_rows]

    return BasicAnalyticsOut(
        timezone=tz_name,
        total_users=total_users,
        new_users_7d=new_users_7d,
        active_users_7d=active_users_7d,
        blocked_users=blocked_users,
        updates_received_7d=updates_received_7d,
        updates_failed_7d=updates_failed_7d,
        daily_new_users=daily_new_users,
        top_menu_buttons=top_menu_buttons,
        top_auto_replies=top_auto_replies,
        top_start_params=top_start_params,
        notes=[
            "All metrics come directly from persisted database records and Bot API events.",
            "Telegram does not provide read receipts; button clicks and replies are the observable engagement signals.",
        ],
    )
