from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

StripeManagedPaymentEventType = Literal[
    "payment_intent.succeeded",
    "payment_intent.payment_failed",
    "payment_intent.canceled",
]


class StripePaymentEventType(BaseModel):
    """Tipo de evento de pago de Stripe que BillScan procesa explícitamente.

    Es un schema de infraestructura: el dominio no conoce los nombres de
    eventos de Stripe. Cualquier tipo fuera de este catálogo (incluidos
    `charge.refunded` y `charge.dispute.created`) no es válido aquí y se
    trata como desconocido o ignorado.
    """

    model_config = ConfigDict(frozen=True)

    value: StripeManagedPaymentEventType

    @classmethod
    def from_provider_type(
        cls, event_type: str | None
    ) -> StripePaymentEventType | None:
        """Resuelve el tipo de evento de Stripe, o `None` si no se maneja."""

        if not isinstance(event_type, str) or not event_type.strip():
            return None
        try:
            return cls(value=event_type.strip())
        except ValidationError:
            return None
