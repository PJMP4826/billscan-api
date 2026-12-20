from dataclasses import dataclass

from src.domain.enums.plan_code import PlanCode


@dataclass
class ProviderPaymentRequestDto:
    """Solicitud normalizada para crear un intento de pago en el proveedor."""

    payment_id: int
    user_id: str
    plan_code: PlanCode
    amount_centavos: int
    currency: str
    idempotency_key: str
    metadata: dict[str, str]
