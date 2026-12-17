"""Subscription request bodies. Money is BIGINT paisa on the wire."""

from typing import Literal

from pydantic import BaseModel, Field


class SubscriptionAssignIn(BaseModel):
    plan: Literal["pilot", "starter", "growth", "multi_branch"]


class SubscriptionPaymentIn(BaseModel):
    method: Literal["fonepay", "connectips"]
    bank_ref: str = Field(min_length=3, max_length=100)
    amount_paisa: int = Field(gt=0)
