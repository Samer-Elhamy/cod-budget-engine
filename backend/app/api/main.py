from __future__ import annotations

from fastapi import APIRouter

from backend.app.api.routes import (
    admin,
    experiments,
    health,
    leads,
    login,
    stores,
    system,
    users,
)

api_router = APIRouter()
api_router.include_router(login.router)
api_router.include_router(users.router)
api_router.include_router(stores.router)
api_router.include_router(stores.rec_router)
api_router.include_router(system.router)
api_router.include_router(admin.router)
api_router.include_router(leads.router)
api_router.include_router(experiments.router)
api_router.include_router(health.router)