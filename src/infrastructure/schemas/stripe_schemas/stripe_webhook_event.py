from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class StripeWebhookEventData(BaseModel):
    """Contenedor `data` de un evento de webhook de Stripe."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    object: dict[str, Any] = Field(default_factory=dict)


class StripeWebhookEvent(BaseModel):
    """Subconjunto tipado del payload de webhook de Stripe.

    Solo modela los campos necesarios para verificar y normalizar el evento;
    el payload completo se conserva en el DTO para auditoría.
    """

    model_config = ConfigDict(extra="ignore", frozen=True)

    id: str
    type: str
    created: int = Field(ge=0)
    livemode: bool
    data: StripeWebhookEventData
