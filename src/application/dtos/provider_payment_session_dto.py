from dataclasses import dataclass

from src.domain.enums.payment_provider import PaymentProvider


@dataclass
class ProviderPaymentSessionDto:
    """Referencias opacas devueltas por el proveedor al iniciar un pago."""

    provider: PaymentProvider
    provider_payment_id: str
    checkout_token: str | None = None
