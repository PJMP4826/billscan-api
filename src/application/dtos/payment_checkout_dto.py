from dataclasses import dataclass

from src.domain.enums.payment_status import PaymentStatus
from src.domain.enums.plan_code import PlanCode


@dataclass
class PaymentCheckoutDto:
    """Datos de checkout expuestos al cliente."""

    payment_id: int
    plan_code: PlanCode
    amount_centavos: int
    currency: str
    status: PaymentStatus
    provider_payment_id: str | None
    checkout_token: str | None
