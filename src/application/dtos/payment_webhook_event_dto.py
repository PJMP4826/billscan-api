from dataclasses import dataclass
from datetime import datetime
from typing import Any

from src.domain.enums.payment_environment import PaymentEnvironment
from src.domain.enums.payment_event_kind import PaymentEventKind
from src.domain.enums.payment_provider import PaymentProvider


@dataclass
class PaymentWebhookEventDto:
    """Evento de webhook normalizado e independiente del proveedor.

    `event_type` conserva el nombre crudo del proveedor para auditoría.
    `kind` es la interpretación de negocio que se usa en memoria; no se
    persiste en `payment_events`.
    """

    provider: PaymentProvider
    provider_event_id: str
    event_type: str
    kind: PaymentEventKind
    occurred_at: datetime
    environment: PaymentEnvironment
    payload: dict[str, Any]
    provider_payment_id: str | None = None
    payment_id: int | None = None
    confirmed_at: datetime | None = None
    amount_centavos: int | None = None
    currency: str | None = None
    failure_code: str | None = None
    failure_message: str | None = None
