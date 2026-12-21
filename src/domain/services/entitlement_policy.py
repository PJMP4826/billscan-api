from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from src.domain.entities.user_subscription import UserSubscription
from src.domain.enums.plan_code import PlanCode


class EntitlementKind(str, Enum):
    FREE = "FREE"
    PAID_ACTIVE = "PAID_ACTIVE"
    EXPIRED = "EXPIRED"


@dataclass(frozen=True)
class Entitlement:
    kind: EntitlementKind
    plan_code: PlanCode
    period_start: datetime | None
    invoices_limit: int | None
    quota_label: str
    should_persist_expiration: bool = False

    @property
    def is_free(self) -> bool:
        return self.kind is EntitlementKind.FREE

    @property
    def is_paid_active(self) -> bool:
        return self.kind is EntitlementKind.PAID_ACTIVE

    @property
    def is_expired(self) -> bool:
        return self.kind is EntitlementKind.EXPIRED


class EntitlementPolicy:
    """Resuelve la elegibilidad de facturación del usuario.

    FREE usa el límite vigente del catálogo; un plan pagado activo usa el
    snapshot `contracted_invoices_limit` de la suscripción. Un usuario que ya
    pagó y expiró nunca vuelve a FREE.
    """

    def resolve(
        self,
        subscription: UserSubscription,
        *,
        free_invoices_limit: int,
        now: datetime,
    ) -> Entitlement:
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("now must be timezone-aware.")
        if (
            isinstance(free_invoices_limit, bool)
            or not isinstance(free_invoices_limit, int) # type: ignore
            or free_invoices_limit <= 0
        ):
            raise ValueError("free_invoices_limit must be a positive integer.")

        if subscription.plan_code.is_free:
            return Entitlement(
                kind=EntitlementKind.FREE,
                plan_code=subscription.plan_code,
                period_start=None,
                invoices_limit=free_invoices_limit,
                quota_label="gratis",
            )

        if subscription.is_expired_at(now):
            return Entitlement(
                kind=EntitlementKind.EXPIRED,
                plan_code=subscription.plan_code,
                period_start=subscription.current_period_start,
                invoices_limit=None,
                quota_label="de tu plan",
                should_persist_expiration=subscription.is_active,
            )

        return Entitlement(
            kind=EntitlementKind.PAID_ACTIVE,
            plan_code=subscription.plan_code,
            period_start=subscription.current_period_start,
            invoices_limit=subscription.contracted_invoices_limit,
            quota_label="de tu plan",
        )
