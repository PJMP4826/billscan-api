from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from src.domain.enums.payment_provider import PaymentProvider
from src.domain.enums.payment_status import PaymentStatus
from src.domain.enums.plan_code import PlanCode

_ALLOWED_CURRENCY = "mxn"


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
    raise ValueError(f"Unsupported payment provider: {value!r}.")


def _validate_provider_payment_id(value: str) -> str:
    if not isinstance(value, str) or not value.strip(): # type: ignore
        raise ValueError("provider_payment_id must not be empty.")
    return value.strip()


def _validate_checkout_token(value: str) -> str:
    if not isinstance(value, str) or not value.strip(): # type: ignore
        raise ValueError("checkout_token must not be empty.")
    return value


@dataclass
class Payment:
    """Intento de pago de un plan pagado a través de un proveedor de pagos.

    `contracted_invoices_limit` es el snapshot del límite contratado al crear el pago; no
    se recalcula desde el catálogo después de la compra.
    `SUCCEEDED` y `CANCELED` son estados terminales (no retroceden).
    `FAILED` puede pasar a `SUCCEEDED` si un evento más reciente del mismo
    pago lo confirma. `REVIEW` es terminal en el MVP.

    `checkout_token` es un token opaco emitido por el proveedor para completar
    el checkout en el cliente; no debe registrarse en logs.
    """

    plan_code: PlanCode
    amount_centavos: int
    contracted_invoices_limit: int
    provider: PaymentProvider
    user_id: str | None = None
    currency: str = _ALLOWED_CURRENCY
    status: PaymentStatus = PaymentStatus.PENDING
    provider_payment_id: str | None = None
    checkout_token: str | None = None
    idempotency_key: str | None = None
    failure_code: str | None = None
    failure_message: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict) # type: ignore
    period_start: datetime | None = None
    period_end: datetime | None = None
    last_event_at: datetime | None = None
    confirmed_at: datetime | None = None
    failed_at: datetime | None = None
    canceled_at: datetime | None = None
    id: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "plan_code", PlanCode(self.plan_code))
        object.__setattr__(self, "status", PaymentStatus(self.status))
        object.__setattr__(self, "provider", _coerce_provider(self.provider))
        self._validate()

    def _validate(self) -> None:
        if self.plan_code.is_free:
            raise ValueError("Payments are only valid for paid plans.")
        if isinstance(self.amount_centavos, bool) or not isinstance(
            self.amount_centavos, int
        ): # type: ignore
            raise ValueError(
                f"amount_centavos must be an integer, got {self.amount_centavos!r}."
            )
        if self.amount_centavos <= 0:
            raise ValueError(
                f"amount_centavos must be positive, got {self.amount_centavos}."
            )

        if isinstance(self.contracted_invoices_limit, bool) or not isinstance(
            self.contracted_invoices_limit, int
        ): # type: ignore
            raise ValueError(
                f"contracted_invoices_limit must be an integer, got {self.contracted_invoices_limit!r}."
            )
        if self.contracted_invoices_limit <= 0:
            raise ValueError(
                f"contracted_invoices_limit must be positive, got {self.contracted_invoices_limit}."
            )

        if not isinstance(self.currency, str) or self.currency.strip().lower() != _ALLOWED_CURRENCY: # type: ignore
            raise ValueError("Only MXN currency is allowed.")
        object.__setattr__(self, "currency", _ALLOWED_CURRENCY)

        if self.provider_payment_id is not None:
            object.__setattr__(
                self,
                "provider_payment_id",
                _validate_provider_payment_id(self.provider_payment_id),
            )
        if self.checkout_token is not None:
            object.__setattr__(
                self,
                "checkout_token",
                _validate_checkout_token(self.checkout_token),
            )

        if not isinstance(self.metadata, dict): # type: ignore
            raise ValueError("metadata must be a dictionary.")

        if (self.period_start is None) != (self.period_end is None):
            raise ValueError("period_start and period_end must both be set or both be null.")
        if self.period_start is not None and self.period_end is not None:
            _require_aware(self.period_start, "period_start")
            _require_aware(self.period_end, "period_end")
            if self.period_end <= self.period_start:
                raise ValueError("period_end must be after period_start.")

        for field_name in ("last_event_at", "confirmed_at", "failed_at", "canceled_at"):
            value = getattr(self, field_name)
            if value is not None:
                _require_aware(value, field_name)

        if self.status is PaymentStatus.SUCCEEDED:
            if self.confirmed_at is None or self.period_start is None or self.period_end is None:
                raise ValueError(
                    "A SUCCEEDED payment requires confirmed_at, period_start and period_end."
                )
        elif self.status is PaymentStatus.FAILED:
            if self.failed_at is None:
                raise ValueError("A FAILED payment requires failed_at.")
        elif self.status is PaymentStatus.CANCELED:
            if self.canceled_at is None:
                raise ValueError("A CANCELED payment requires canceled_at.")

    @property
    def is_succeeded(self) -> bool:
        return self.status is PaymentStatus.SUCCEEDED

    @property
    def is_terminal(self) -> bool:
        return self.status.is_terminal

    def attach_provider_payment(
        self,
        provider_payment_id: str,
        checkout_token: str | None = None,
    ) -> None:
        """Asocia la referencia emitida por el proveedor al intento de pago."""

        self.provider_payment_id = _validate_provider_payment_id(provider_payment_id)
        if checkout_token is not None:
            checkout_token = _validate_checkout_token(checkout_token)
        self.checkout_token = checkout_token

    def is_event_newer(self, event_occurred_at: datetime) -> bool:
        """Indica si un evento es posterior al último evento aplicado.

        Evita que eventos fuera de orden retrocedan un estado terminal.
        """

        _require_aware(event_occurred_at, "event_occurred_at")
        if self.last_event_at is None:
            return True
        return event_occurred_at > self.last_event_at

    def _touch_event(self, event_occurred_at: datetime | None) -> None:
        if event_occurred_at is not None:
            _require_aware(event_occurred_at, "event_occurred_at")
            self.last_event_at = event_occurred_at

    def mark_succeeded(
        self,
        period_start: datetime,
        period_end: datetime,
        confirmed_at: datetime,
        event_occurred_at: datetime | None = None,
    ) -> bool:
        """Marca el pago como `SUCCEEDED`; devuelve `False` si se ignora."""

        if self.status is PaymentStatus.SUCCEEDED:
            return False
        if self.status in (PaymentStatus.CANCELED, PaymentStatus.REVIEW):
            return False

        _require_aware(period_start, "period_start")
        _require_aware(period_end, "period_end")
        _require_aware(confirmed_at, "confirmed_at")
        if period_end <= period_start:
            raise ValueError("period_end must be after period_start.")

        self.status = PaymentStatus.SUCCEEDED
        self.period_start = period_start
        self.period_end = period_end
        self.confirmed_at = confirmed_at
        self._touch_event(event_occurred_at)
        return True

    def mark_failed(
        self,
        failed_at: datetime,
        *,
        failure_code: str | None = None,
        failure_message: str | None = None,
        event_occurred_at: datetime | None = None,
    ) -> bool:
        """Marca el pago como `FAILED`; solo desde estados en progreso."""

        if not self.status.is_in_progress:
            return False
        _require_aware(failed_at, "failed_at")
        self.status = PaymentStatus.FAILED
        self.failed_at = failed_at
        self.failure_code = failure_code
        self.failure_message = failure_message
        self._touch_event(event_occurred_at)
        return True

    def mark_canceled(
        self,
        canceled_at: datetime,
        *,
        event_occurred_at: datetime | None = None,
    ) -> bool:
        """Marca el pago como `CANCELED`; solo desde estados en progreso."""

        if not self.status.is_in_progress:
            return False
        _require_aware(canceled_at, "canceled_at")
        self.status = PaymentStatus.CANCELED
        self.canceled_at = canceled_at
        self._touch_event(event_occurred_at)
        return True

    def mark_review(
        self, *, event_occurred_at: datetime | None = None
    ) -> bool:
        """Marca el pago en `REVIEW`; no activa ni fija fechas de periodo."""

        if not self.status.is_in_progress:
            return False
        self.status = PaymentStatus.REVIEW
        self._touch_event(event_occurred_at)
        return True
