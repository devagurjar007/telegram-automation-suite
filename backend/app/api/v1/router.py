"""Aggregate v1 API router."""

from fastapi import APIRouter

from app.api.v1 import (
    advanced,
    auth,
    bots,
    comm_mod,
    core_bot,
    education,
    forms_support,
    health,
    shop,
    system,
    users,
    webhooks,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(bots.router)
api_router.include_router(core_bot.router)
api_router.include_router(forms_support.router)
api_router.include_router(education.router)
api_router.include_router(shop.router)
api_router.include_router(comm_mod.router)
api_router.include_router(advanced.router)
api_router.include_router(webhooks.router)
api_router.include_router(users.router)
api_router.include_router(system.router)
