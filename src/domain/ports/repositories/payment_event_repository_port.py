from abc import ABC, abstractmethod

from src.domain.entities.payment_event import PaymentEvent
from src.domain.enums.payment_provider import PaymentProvider


class PaymentEventRepositoryPort(ABC):
    """Puerto de persistencia de `payment_events` (idempotencia durable)."""

    @abstractmethod
    async def insert_if_not_exists(
        self, event: PaymentEvent
    ) -> tuple[PaymentEvent, bool]:
        """Inserta el evento o devuelve el ya registrado.

        La unicidad es `(provider, provider_event_id)`. Devuelve
        `(evento, created)`; si `created` es False, el evento es un
        duplicado y no deben aplicarse efectos otra vez.
        """
        pass

    @abstractmethod
    async def find_by_provider_event_id(
        self, provider: PaymentProvider, provider_event_id: str
    ) -> PaymentEvent | None:
        pass

    @abstractmethod
    async def save(self, event: PaymentEvent) -> None:
        """Actualiza `payment_id`, `outcome` y `processed_at` del evento."""
        pass
