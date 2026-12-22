from abc import ABC, abstractmethod

from src.application.dtos.provider_payment_request_dto import ProviderPaymentRequestDto
from src.application.dtos.provider_payment_session_dto import ProviderPaymentSessionDto
from src.application.dtos.provider_payment_status_dto import ProviderPaymentStatusDto


class PaymentGatewayPort(ABC):
    """Puerto para iniciar y consultar pagos en un proveedor externo.

    Cualquier pasarela puede implementar este contrato devolviendo referencias
    opacas en `ProviderPaymentSessionDto`; el dominio no conoce tipos propios
    del proveedor.
    """

    @abstractmethod
    async def create_payment(
        self, request: ProviderPaymentRequestDto
    ) -> ProviderPaymentSessionDto:
        raise NotImplementedError

    @abstractmethod
    async def retrieve_payment(
        self, provider_payment_id: str
    ) -> ProviderPaymentStatusDto:
        raise NotImplementedError
