from abc import ABC, abstractmethod
from datetime import datetime

from src.domain.entities.payment import Payment
from src.domain.enums.payment_provider import PaymentProvider
from src.domain.enums.plan_code import PlanCode


class PaymentRepositoryPort(ABC):
    """Puerto de persistencia de `payments`.

    El repositorio concreto usa SQL explícito. Cuando se construye dentro del
    Unit of Work, todas sus operaciones comparten la misma conexión y, por
    tanto, la misma transacción que suscripciones y eventos.
    """

    @abstractmethod
    async def create(self, payment: Payment) -> Payment:
        """Inserta el pago PENDING y devuelve la entidad con `id`.

        La metadata persistida debe incluir `payment_id`, `user_id` y
        `plan_code`: es el fallback para recuperar el pago desde un webhook
        si se perdió la respuesta del proveedor al crear el PaymentIntent.
        """
        pass

    @abstractmethod
    async def save(self, payment: Payment) -> None:
        """Persiste estado, referencias del proveedor, fechas y snapshot."""
        pass

    @abstractmethod
    async def get_by_id(
        self, payment_id: int, *, for_update: bool = False
    ) -> Payment | None:
        pass

    @abstractmethod
    async def find_by_provider_payment_id(
        self,
        provider: PaymentProvider,
        provider_payment_id: str,
        *,
        for_update: bool = False,
    ) -> Payment | None:
        pass

    @abstractmethod
    async def find_reusable_pending(
        self,
        *,
        user_id: str,
        plan_code: PlanCode,
        provider: PaymentProvider,
        created_after: datetime,
    ) -> Payment | None:
        """Pago PENDING/PROCESSING reutilizable del usuario y plan.

        Un pago sin `provider_payment_id` se considera reutilizable aunque
        haya vencido el TTL: la creación en el proveedor quedó ambigua y
        crear otro pago podría duplicar el PaymentIntent. Se recupera
        reintentando con la misma `idempotency_key` persistida.
        """
        pass

    @abstractmethod
    async def exists_review_for_user(self, user_id: str) -> bool:
        """True si el usuario tiene un pago en REVIEW (bloquea checkout)."""
        pass

    @abstractmethod
    async def acquire_user_checkout_lock(self, user_id: str) -> None:
        """Lock transaccional por usuario para serializar checkouts.

        Solo tiene efecto dentro de una transacción (Unit of Work): el lock
        se libera al hacer commit o rollback.
        """
        pass
