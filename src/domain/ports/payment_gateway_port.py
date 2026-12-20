from abc import ABC, abstractmethod

from src.application.dtos.provider_payment_request_dto import ProviderPaymentRequestDto
from src.application.dtos.provider_payment_session_dto import ProviderPaymentSessionDto


class PaymentGatewayPort(ABC):
    """Puerto para iniciar pagos en un proveedor externo.

    Cualquier pasarela puede implementar este contrato devolviendo referencias
    opacas en `ProviderPaymentSessionDto`; el dominio no conoce tipos propios
    del proveedor.
    """

    @abstractmethod
    async def create_payment(
        self, request: ProviderPaymentRequestDto
    ) -> ProviderPaymentSessionDto:
        raise NotImplementedError
