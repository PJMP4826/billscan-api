from dataclasses import dataclass

from src.domain.enums.payment_provider import PaymentProvider
from src.domain.enums.provider_payment_state import ProviderPaymentState


@dataclass(frozen=True)
class ProviderPaymentStatusDto:
    """Estado autoritativo de un pago en el proveedor, sin secretos."""

    provider: PaymentProvider
    provider_payment_id: str
    state: ProviderPaymentState
    amount_centavos: int
    currency: str
