from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from src.domain.enums.payment_environment import PaymentEnvironment
from src.domain.enums.payment_event_outcome import PaymentEventOutcome
from src.domain.enums.payment_provider import PaymentProvider


def _require_aware(value: datetime, field_name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware.")


def _coerce_provider(value: PaymentProvider | str) -> PaymentProvider:
    if isinstance(value, PaymentProvider):
        return value
    if isinstance(value, str): # type: ignore
        try:
            return PaymentProvider(value.strip().lower())
        except ValueError:
            pass
    raise ValueError(f"Unsupported payment event provider: {value!r}.")


def _coerce_environment(value: PaymentEnvironment | str) -> PaymentEnvironment:
    if isinstance(value, PaymentEnvironment):
        return value
    if isinstance(value, str): # type: ignore
        try:
            return PaymentEnvironment(value.strip().upper())
        except ValueError:
            pass
    raise ValueError(f"Unsupported payment environment: {value!r}.")


def _coerce_outcome(value: PaymentEventOutcome | str) -> PaymentEventOutcome:
    if isinstance(value, PaymentEventOutcome):
        return value
    if isinstance(value, str): # type: ignore
        try:
            return PaymentEventOutcome(value.strip().upper())
        except ValueError:
            pass
    raise ValueError(f"Unsupported payment event outcome: {value!r}.")


@dataclass
class PaymentEvent:
    """Registro durable de un evento de pago para idempotencia y auditoría.

    El `provider_event_id` es único por proveedor: un evento ya registrado no
    se reprocesa. El evento se persiste antes de aplicar efectos de negocio.
    `event_type` conserva el nombre crudo del proveedor; su significado de
    negocio se traduce en memoria a `PaymentEventKind` y no se persiste.
    """

    provider_event_id: str
    provider: PaymentProvider
    event_type: str
    occurred_at: datetime
    environment: PaymentEnvironment
    payload: dict[str, Any] = field(default_factory=dict) # type: ignore
    payment_id: int | None = None
    outcome: PaymentEventOutcome = PaymentEventOutcome.RECEIVED
    received_at: datetime | None = None
    processed_at: datetime | None = None
    id: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.provider_event_id, str) or not self.provider_event_id.strip(): # type: ignore
            raise ValueError("provider_event_id must not be empty.")
        if not isinstance(self.event_type, str) or not self.event_type.strip(): # type: ignore
            raise ValueError("event_type must not be empty.")
        _require_aware(self.occurred_at, "occurred_at")

        object.__setattr__(self, "provider", _coerce_provider(self.provider))
        object.__setattr__(self, "environment", _coerce_environment(self.environment))
        object.__setattr__(self, "outcome", _coerce_outcome(self.outcome))

        if not isinstance(self.payload, dict): # type: ignore
            raise ValueError("payload must be a dictionary.")

        if self.received_at is not None:
            _require_aware(self.received_at, "received_at")
        if self.processed_at is not None:
            _require_aware(self.processed_at, "processed_at")
            if self.outcome is PaymentEventOutcome.RECEIVED:
                raise ValueError("A processed event cannot have outcome RECEIVED.")

    def mark_processed(self, processed_at: datetime) -> None:
        _require_aware(processed_at, "processed_at")
        self.outcome = PaymentEventOutcome.PROCESSED
        self.processed_at = processed_at

    def mark_ignored(self, processed_at: datetime) -> None:
        _require_aware(processed_at, "processed_at")
        self.outcome = PaymentEventOutcome.IGNORED
        self.processed_at = processed_at

    def mark_failed(self, processed_at: datetime) -> None:
        _require_aware(processed_at, "processed_at")
        self.outcome = PaymentEventOutcome.FAILED
        self.processed_at = processed_at
