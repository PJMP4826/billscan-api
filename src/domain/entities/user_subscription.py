from dataclasses import dataclass
from datetime import datetime

from src.domain.enums.plan_code import PlanCode
from src.domain.enums.subscription_status import SubscriptionStatus


def _require_aware(value: datetime, field_name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware.")


@dataclass
class UserSubscription:
    """Estado actual de la suscripción de un usuario.

    Es la fuente de verdad de elegibilidad, estado, periodo y límite contratado
    del periodo actual. Un usuario que ya pagó alguna vez conserva
    `first_paid_at` de forma irreversible y nunca vuelve al plan gratuito.
    `REVIEW` es un estado de pago, no de suscripción: no cambia esta entidad.
    """

    user_id: str
    plan_code: PlanCode = PlanCode.FREE
    status: SubscriptionStatus = SubscriptionStatus.ACTIVE
    current_period_start: datetime | None = None
    current_period_end: datetime | None = None
    first_paid_at: datetime | None = None
    contracted_invoices_limit: int | None = None
    id: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "plan_code", PlanCode(self.plan_code))
        object.__setattr__(self, "status", SubscriptionStatus(self.status))

        if not isinstance(self.user_id, str) or not self.user_id.strip(): # type: ignore
            raise ValueError("user_id must not be empty.")

        self._validate_period()
        self._validate_invariants()

    def _validate_period(self) -> None:
        start = self.current_period_start
        end = self.current_period_end
        if (start is None) != (end is None):
            raise ValueError(
                "current_period_start and current_period_end must both be set "
                "or both be null."
            )
        if start is not None and end is not None:
            _require_aware(start, "current_period_start")
            _require_aware(end, "current_period_end")
            if end <= start:
                raise ValueError("current_period_end must be after current_period_start.")
        if self.first_paid_at is not None:
            _require_aware(self.first_paid_at, "first_paid_at")

    def _validate_invariants(self) -> None:
        if self.plan_code.is_free:
            if (
                self.current_period_start is not None
                or self.current_period_end is not None
                or self.first_paid_at is not None
                or self.contracted_invoices_limit is not None
            ):
                raise ValueError(
                    "A FREE subscription cannot have period dates, first_paid_at "
                    "or contracted_invoices_limit."
                )
            if self.status is not SubscriptionStatus.ACTIVE:
                raise ValueError("A FREE subscription must be ACTIVE.")
            return

        if self.current_period_start is None or self.current_period_end is None:
            raise ValueError("A paid subscription must have a current period.")
        if self.first_paid_at is None:
            raise ValueError("A paid subscription must have first_paid_at.")
        if isinstance(self.contracted_invoices_limit, bool) or not isinstance(
            self.contracted_invoices_limit, int
        ) or self.contracted_invoices_limit <= 0: # type: ignore
            raise ValueError(
                "A paid subscription requires a positive contracted_invoices_limit."
            )

    @property
    def is_paid(self) -> bool:
        return self.plan_code.is_paid

    @property
    def is_active(self) -> bool:
        return self.status is SubscriptionStatus.ACTIVE

    @property
    def is_free_eligible(self) -> bool:
        """Un usuario es elegible al trial gratuito si nunca ha pagado."""

        return self.first_paid_at is None

    def is_expired_at(self, now: datetime) -> bool:
        """Indica si la suscripción está vencida en el instante `now`."""

        _require_aware(now, "now")
        if self.status is SubscriptionStatus.EXPIRED:
            return True
        return self.current_period_end is not None and now >= self.current_period_end

    def activate_paid(
        self,
        plan_code: PlanCode,
        period_start: datetime,
        period_end: datetime,
        confirmed_at: datetime,
        contracted_invoices_limit: int,
    ) -> None:
        """Activa un plan pagado a partir de un pago confirmado.

        Copia el snapshot `contracted_invoices_limit` del pago y fija `first_paid_at` solo
        la primera vez. Un pago en `REVIEW` no debe llamar a este método.
        """

        plan_code = PlanCode(plan_code)
        if plan_code.is_free:
            raise ValueError("Cannot activate a FREE plan as a paid plan.")
        _require_aware(period_start, "period_start")
        _require_aware(period_end, "period_end")
        _require_aware(confirmed_at, "confirmed_at")
        if period_end <= period_start:
            raise ValueError("period_end must be after period_start.")
        if isinstance(contracted_invoices_limit, bool) or not isinstance(
            contracted_invoices_limit, int
        ) or contracted_invoices_limit <= 0: # type: ignore
            raise ValueError("contracted_invoices_limit must be a positive integer.")

        self.plan_code = plan_code
        self.status = SubscriptionStatus.ACTIVE
        self.current_period_start = period_start
        self.current_period_end = period_end
        self.contracted_invoices_limit = contracted_invoices_limit
        if self.first_paid_at is None:
            self.first_paid_at = confirmed_at
        self._validate_invariants()

    def expire(self, now: datetime | None = None) -> None:
        """Marca la suscripción como vencida al terminar el periodo.

        No hay periodo de gracia. Un usuario vencido conserva el último plan
        pagado y nunca vuelve a FREE.
        """

        if self.status is SubscriptionStatus.EXPIRED:
            return
        if not self.is_paid:
            raise ValueError("A FREE subscription cannot expire.")
        if now is not None:
            _require_aware(now, "now")
            if self.current_period_end is not None and now < self.current_period_end:
                raise ValueError("Cannot expire before current_period_end.")
        self.status = SubscriptionStatus.EXPIRED
