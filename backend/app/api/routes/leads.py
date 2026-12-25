from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlmodel import Session

from backend.app.api.deps import SessionDep
from backend.app.models import Lead, Message

router = APIRouter(tags=["leads"])


class LeadCreate(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    phone: str = Field(min_length=8, max_length=32)
    store_url: str | None = None
    track: Literal["tool", "managed"]


@router.post("/leads", response_model=Message)
def create_lead(session: SessionDep, body: LeadCreate) -> Message:
    session.add(Lead(**body.model_dump()))
    session.commit()
    return Message(message="تم استلام طلب العرض التجريبي")