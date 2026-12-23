"""Comprehensive Milestone 2 integration tests: welcomes, menus (Bot API 9.4 styles), callbacks, templates, auto-replies, segments, analytics."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.worker_handlers import (
    handle_working_bot_callback,
    handle_working_bot_message_rich,
)
from app.config import Settings
from app.core.crypto import SecretCipher
from app.repositories.staff_repo import StaffRepository
from app.schemas.bots import BotCreateRequest
from app.services.bot_service import BotService
from tests.conftest import FakeTelegramVerifier


def _fake_msg(user_id: int, text: str, first_name: str = "रोहित", lang: str = "hi", is_bot: bool = False):
    return SimpleNamespace(
        text=text,
        from_user=SimpleNamespace(
            id=user_id,
            first_name=first_name,
            last_name="वर्मा",
            username="rohit_prep",
            language_code=lang,
            is_bot=is_bot,
            is_premium=False,
        ),
    )


@pytest.mark.asyncio
async def test_m2_api_welcomes_menus_templates_autoreplies_segments_analytics(app_client) -> None:
    client: AsyncClient = app_client[0]

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "owner@test.example.com", "password": "OwnerStrongPass!2026"},
    )
    csrf = login.json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf}

    bot = (
        await client.post(
            "/api/v1/bots",
            json={
                "name": "Study Core Bot",
                "role": "working",
                "bot_token": "7444555666:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw_core2",
                "mode": "polling",
            },
            headers=headers,
        )
    ).json()
    bot_id = bot["id"]

    # 1. Menu Builder: create Home menu + submenu, validate duplicate callback rejection
    home = (
        await client.post(
            "/api/v1/menus",
            json={"bot_id": bot_id, "name": "Main Menu", "title_text": "नमस्ते! चुनें:", "is_home": True},
            headers=headers,
        )
    ).json()
    sub = (
        await client.post(
            "/api/v1/menus",
            json={"bot_id": bot_id, "name": "Courses Submenu", "title_text": "Courses:", "parent_menu_id": home["id"]},
            headers=headers,
        )
    ).json()

    dup_cb = await client.put(
        f"/api/v1/menus/{home['id']}/items",
        json={
            "items": [
                {"label": "A", "callback_data": "same_cb", "action_type": "message", "action_value": "hi"},
                {"label": "B", "callback_data": "same_cb", "action_type": "message", "action_value": "hi2"},
            ]
        },
        headers=headers,
    )
    assert dup_cb.status_code == 400

    saved_home = await client.put(
        f"/api/v1/menus/{home['id']}/items",
        json={
            "items": [
                {
                    "label": "Courses",
                    "row_index": 0,
                    "col_index": 0,
                    "action_type": "menu",
                    "target_menu_id": sub["id"],
                    "callback_data": "open_courses",
                    "style": "primary",
                },
                {
                    "label": "Website",
                    "row_index": 0,
                    "col_index": 1,
                    "action_type": "url",
                    "action_value": "https://example.com",
                    "style": "success",
                },
            ]
        },
        headers=headers,
    )
    assert saved_home.status_code == 200
    assert saved_home.json()["validation_issues"] == []

    # Duplicate menu works cleanly
    cloned = await client.post(f"/api/v1/menus/{home['id']}/duplicate", headers=headers)
    assert cloned.status_code == 201
    assert cloned.json()["is_home"] is False

    # 2. Welcome Message draft → preview → publish (increments version on content edit)
    wm = (
        await client.post(
            "/api/v1/welcomes",
            json={
                "bot_id": bot_id,
                "name": "New Hindi Welcome",
                "audience": "new",
                "language": "hi",
                "text": "स्वागत है {first_name}! (Ref: {ref})",
                "open_menu_id": home["id"],
                "is_default": True,
            },
            headers=headers,
        )
    ).json()
    assert wm["status"] == "draft"
    assert wm["version"] == 1

    prev = await client.post("/api/v1/welcomes/preview", json={"text": wm["text"]}, headers=headers)
    assert "अनन्या" in prev.json()["rendered_text"]

    pub = await client.patch(
        f"/api/v1/welcomes/{wm['id']}",
        json={"status": "published", "text": "नमस्ते {first_name}! Batch: {ref}"},
        headers=headers,
    )
    assert pub.status_code == 200
    assert pub.json()["status"] == "published"
    assert pub.json()["version"] == 2

    # 3. Templates CRUD
    tpl = await client.post(
        "/api/v1/templates",
        json={"name": "Receipt Info", "category": "shop", "language": "en", "text": "Thanks {first_name}!"},
        headers=headers,
    )
    assert tpl.status_code == 201

    # 4. Auto-Reply rules: priority, contains, command, fallback + test preview
    ar_low = await client.post(
        "/api/v1/auto-replies",
        json={
            "bot_id": bot_id,
            "name": "General Price",
            "match_type": "contains",
            "triggers": ["fee", "price"],
            "priority": 50,
            "response_text": "See courses for Stars (XTR) pricing.",
        },
        headers=headers,
    )
    assert ar_low.status_code == 201

    await client.post(
        "/api/v1/auto-replies",
        json={
            "bot_id": bot_id,
            "name": "Fallback",
            "match_type": "fallback",
            "priority": 999,
            "response_text": "Fallback reply!",
        },
        headers=headers,
    )

    test_hit = await client.post(
        "/api/v1/auto-replies/test",
        json={"bot_id": bot_id, "sample_text": "What is the course FEE?"},
        headers=headers,
    )
    assert test_hit.json()["matched"] is True
    assert test_hit.json()["rule"]["name"] == "General Price"

    test_fb = await client.post(
        "/api/v1/auto-replies/test",
        json={"bot_id": bot_id, "sample_text": "random unmatched text"},
        headers=headers,
    )
    assert test_fb.json()["rule"]["name"] == "Fallback"

    # 5. Dynamic Segments preview & create
    seg = await client.post(
        "/api/v1/segments",
        json={
            "name": "Active Hindi Users",
            "description": "Students using Hindi",
            "filters": {"language": "hi", "exclude_blocked": True, "exclude_banned": True},
        },
        headers=headers,
    )
    assert seg.status_code == 201
    assert seg.json()["matching_users"] == 0

    # 6. Basic Analytics returns real observable structure
    an = await client.get("/api/v1/analytics/basic")
    assert an.status_code == 200
    assert len(an.json()["daily_new_users"]) == 7


@pytest.mark.asyncio
async def test_m2_bot_runtime_welcome_menu_callback_and_autoreply_loop_guard(
    db_session: AsyncSession,
    test_settings: Settings,
    test_cipher: SecretCipher,
) -> None:
    from app.schemas.core_bot import (
        AutoReplyCreateRequest,
        MenuCreateRequest,
        MenuItemInput,
        WelcomeCreateRequest,
        WelcomeUpdateRequest,
    )
    from app.services.core_bot_service import AutoReplyService, MenuService, WelcomeService

    owner = await StaffRepository(db_session).get_primary_owner()
    assert owner is not None

    bot = await BotService(
        db_session, test_settings, test_cipher, verifier=FakeTelegramVerifier()
    ).register_bot(
        BotCreateRequest(
            name="Runtime M2 Bot",
            role="working",
            bot_token="7555666777:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw_rt2xx",
            mode="polling",
        ),
        actor=owner,
    )

    menu_svc = MenuService(db_session)
    home = await menu_svc.create(
        MenuCreateRequest(bot_id=bot.id, name="Home", title_text="मुख्य मेन्यू:", is_home=True),
        owner,
    )
    sub = await menu_svc.create(
        MenuCreateRequest(
            bot_id=bot.id,
            name="Syllabus",
            title_text="पाठ्यक्रम सूची",
            parent_menu_id=home.id,
            show_back_button=True,
            show_home_button=True,
        ),
        owner,
    )
    await menu_svc.replace_items(
        home,
        [
            MenuItemInput(
                label="Syllabus",
                action_type="menu",
                target_menu_id=sub.id,
                callback_data="go_syllabus",
                style="primary",
            )
        ],
        owner,
    )

    wm_svc = WelcomeService(db_session)
    wm = await wm_svc.create(
        WelcomeCreateRequest(
            bot_id=bot.id,
            name="HI New Welcome",
            audience="new",
            language="hi",
            text="स्वागत {first_name}! ref={ref}",
            open_menu_id=home.id,
        ),
        owner,
    )
    await wm_svc.update(wm, WelcomeUpdateRequest(status="published"), owner)

    await AutoReplyService(db_session).create(
        AutoReplyCreateRequest(
            bot_id=bot.id,
            name="Timing FAQ",
            match_type="contains",
            triggers=["timing"],
            response_text="Classes run 7 PM IST.",
        ),
        owner,
    )

    # New Hindi user starts bot → gets published welcome + attached Home menu with Bot API 9.4 style
    r1 = await handle_working_bot_message_rich(
        _fake_msg(900111222, "/start ref_ig"),
        session=db_session,
        bot_record=bot,
        settings=test_settings,
    )
    assert "रोहित" in r1.text
    assert "ref_ig" in r1.text
    assert r1.reply_markup is not None
    assert r1.reply_markup.inline_keyboard[0][0].style == "primary"

    # Callback click navigates to submenu & records click
    cb_sub = await handle_working_bot_callback(
        callback_data="go_syllabus",
        from_user_id=900111222,
        session=db_session,
        bot_record=bot,
    )
    assert "पाठ्यक्रम सूची" in cb_sub.text
    assert cb_sub.edit_message is True

    # Back button returns to Home menu
    cb_back = await handle_working_bot_callback(
        callback_data=f"nav:menu:{home.id}",
        from_user_id=900111222,
        session=db_session,
        bot_record=bot,
    )
    assert "मुख्य मेन्यू" in cb_back.text

    # Auto-reply fires for normal user
    r_ar = await handle_working_bot_message_rich(
        _fake_msg(900111222, "What is class timing?"),
        session=db_session,
        bot_record=bot,
        settings=test_settings,
    )
    assert "7 PM IST" in r_ar.text

    # Loop prevention: bot sender does NOT trigger auto-reply
    r_bot = await handle_working_bot_message_rich(
        _fake_msg(900111333, "What is class timing?", is_bot=True),
        session=db_session,
        bot_record=bot,
        settings=test_settings,
    )
    assert "7 PM IST" not in r_bot.text
