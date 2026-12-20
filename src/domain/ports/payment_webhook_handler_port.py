from abc import ABC, abstractmethod
from collections.abc import Mapping

from src.application.dtos.payment_webhook_event_dto import PaymentWebhookEventDto


class PaymentWebhookHandlerPort(ABC):
    """Puerto para verificar y normalizar webhooks de pago.

    Se separa de `PaymentGatewayPort` porque no todos los proveedores notifican
    por webhook y la verificación depende de cada proveedor.
    """

    @abstractmethod
    async def verify_signature(
        self, headers: Mapping[str, str], raw_body: bytes
    ) -> bool:
        """Valida la autenticidad del webhook; devuelve `False` si es inválida."""
        raise NotImplementedError

    @abstractmethod
    async def parse_event(self, raw_body: bytes) -> PaymentWebhookEventDto:
        """Traduce el payload crudo a un evento normalizado de aplicación."""
        raise NotImplementedError
