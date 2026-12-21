from abc import ABC, abstractmethod

from src.domain.entities.user_subscription import UserSubscription


class UserSubscriptionRepositoryPort(ABC):
    """Puerto de persistencia de `user_subscriptions`."""

    @abstractmethod
    async def insert_free_if_not_exists(self, user_id: str) -> UserSubscription:
        """Crea la suscripción FREE del usuario si aún no existe y la devuelve."""
        pass

    @abstractmethod
    async def get_by_user_id(
        self, user_id: str, *, for_update: bool = False
    ) -> UserSubscription | None:
        """Devuelve la suscripción del usuario o ``None`` si no existe.
        """
        pass

    @abstractmethod
    async def save(self, subscription: UserSubscription) -> None:
        """Persiste el estado, periodo, límite contratado y first_paid_at."""
        pass
