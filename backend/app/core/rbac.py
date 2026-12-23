"""Granular permission catalog and default staff roles (single-owner model)."""

from __future__ import annotations

from enum import StrEnum


class Permission(StrEnum):
    # Owner-only master controls (NEVER granted to staff roles by default)
    SETTINGS_OWNER_ONLY = "settings.owner_only"
    STAFF_MANAGE = "staff.manage"
    BOTS_MANAGE = "bots.manage"
    BOTS_TOKENS_ROTATE = "bots.tokens.rotate"
    BACKUPS_MANAGE = "backups.manage"
    PAYMENTS_REFUND = "payments.refund"

    # Read / operational permissions
    OVERVIEW_VIEW = "overview.view"
    BOTS_VIEW = "bots.view"
    USERS_VIEW = "users.view"
    USERS_EDIT = "users.edit"
    USERS_BAN = "users.ban"
    USERS_EXPORT = "users.export"
    AUDIT_VIEW = "audit.view"
    DIAGNOSTICS_VIEW = "diagnostics.view"

    # Future milestone permissions registered early so RBAC is stable
    INBOX_VIEW = "inbox.view"
    INBOX_REPLY = "inbox.reply"
    FORMS_VIEW = "forms.view"
    FORMS_MANAGE = "forms.manage"
    COURSES_VIEW = "courses.view"
    COURSES_MANAGE = "courses.manage"
    TESTS_VIEW = "tests.view"
    TESTS_MANAGE = "tests.manage"
    SHOP_VIEW = "shop.view"
    SHOP_MANAGE = "shop.manage"
    ORDERS_VIEW = "orders.view"
    ORDERS_FULFIL = "orders.fulfil"
    BROADCAST_MANAGE = "broadcast.manage"
    MODERATION_MANAGE = "moderation.manage"


OWNER_ONLY_PERMISSIONS: frozenset[str] = frozenset(
    {
        Permission.SETTINGS_OWNER_ONLY.value,
        Permission.STAFF_MANAGE.value,
        Permission.BOTS_TOKENS_ROTATE.value,
        Permission.BACKUPS_MANAGE.value,
    }
)

ALL_PERMISSIONS: list[tuple[str, str]] = [
    (Permission.OVERVIEW_VIEW.value, "View overview metrics"),
    (Permission.BOTS_VIEW.value, "View connected bots (without secrets)"),
    (Permission.BOTS_MANAGE.value, "Update bot profiles and non-secret settings"),
    (Permission.BOTS_TOKENS_ROTATE.value, "Register bots and rotate tokens (owner-only)"),
    (Permission.USERS_VIEW.value, "View student/user directory"),
    (Permission.USERS_EDIT.value, "Edit user tags, profiles, and internal notes"),
    (Permission.USERS_BAN.value, "Ban or unban users"),
    (Permission.USERS_EXPORT.value, "Export user records"),
    (Permission.AUDIT_VIEW.value, "View activity and audit logs"),
    (Permission.DIAGNOSTICS_VIEW.value, "View system health and diagnostics"),
    (Permission.SETTINGS_OWNER_ONLY.value, "Modify global owner settings (owner-only)"),
    (Permission.STAFF_MANAGE.value, "Manage staff accounts and roles (owner-only)"),
    (Permission.BACKUPS_MANAGE.value, "Create and restore backups (owner-only)"),
    (Permission.PAYMENTS_REFUND.value, "Issue Telegram Stars refunds"),
    (Permission.INBOX_VIEW.value, "View assigned support conversations"),
    (Permission.INBOX_REPLY.value, "Reply to support conversations"),
    (Permission.FORMS_VIEW.value, "View form submissions"),
    (Permission.FORMS_MANAGE.value, "Create and edit forms"),
    (Permission.COURSES_VIEW.value, "View courses and content"),
    (Permission.COURSES_MANAGE.value, "Create and edit courses and lessons"),
    (Permission.TESTS_VIEW.value, "View quizzes, tests, and results"),
    (Permission.TESTS_MANAGE.value, "Manage question bank and tests"),
    (Permission.SHOP_VIEW.value, "View digital shop products"),
    (Permission.SHOP_MANAGE.value, "Manage digital shop products"),
    (Permission.ORDERS_VIEW.value, "View orders and Stars ledger"),
    (Permission.ORDERS_FULFIL.value, "Manually fulfil orders"),
    (Permission.BROADCAST_MANAGE.value, "Create and send broadcasts"),
    (Permission.MODERATION_MANAGE.value, "Manage filters and moderation"),
]

DEFAULT_ROLES: dict[str, dict[str, object]] = {
    "owner": {
        "name": "Owner",
        "description": "Primary immutable owner with unrestricted access to all modules.",
        "is_system": True,
        "permissions": [p.value for p in Permission],
    },
    "support_agent": {
        "name": "Support Agent",
        "description": "Handles student support tickets, replies, and basic user lookup.",
        "is_system": True,
        "permissions": [
            Permission.OVERVIEW_VIEW.value,
            Permission.USERS_VIEW.value,
            Permission.INBOX_VIEW.value,
            Permission.INBOX_REPLY.value,
            Permission.FORMS_VIEW.value,
        ],
    },
    "content_manager": {
        "name": "Content Manager",
        "description": "Manages courses, subjects, chapters, lessons, and study resources.",
        "is_system": True,
        "permissions": [
            Permission.OVERVIEW_VIEW.value,
            Permission.COURSES_VIEW.value,
            Permission.COURSES_MANAGE.value,
            Permission.USERS_VIEW.value,
            Permission.SHOP_VIEW.value,
        ],
    },
    "test_manager": {
        "name": "Test Manager",
        "description": "Manages question bank, MCQ imports, quizzes, and mock test results.",
        "is_system": True,
        "permissions": [
            Permission.OVERVIEW_VIEW.value,
            Permission.TESTS_VIEW.value,
            Permission.TESTS_MANAGE.value,
            Permission.COURSES_VIEW.value,
            Permission.USERS_VIEW.value,
        ],
    },
    "moderator": {
        "name": "Moderator",
        "description": "Moderates community chats, filters, and spam bans.",
        "is_system": True,
        "permissions": [
            Permission.OVERVIEW_VIEW.value,
            Permission.USERS_VIEW.value,
            Permission.USERS_BAN.value,
            Permission.MODERATION_MANAGE.value,
            Permission.INBOX_VIEW.value,
        ],
    },
}


def has_permission(is_owner: bool, granted: set[str], required: str) -> bool:
    """Backend authorization check. Only primary owner satisfies owner-only permissions."""
    if is_owner:
        return True
    if required in OWNER_ONLY_PERMISSIONS:
        return False
    return required in granted
