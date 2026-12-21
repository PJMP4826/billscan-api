from abc import ABC, abstractmethod
from types import TracebackType

from src.domain.ports.repositories.fiscal_info_repository_port import (
    FiscalInfoRepositoryPort,
)
from src.domain.ports.repositories.free_rfc_claim_repository_port import (
    FreeRfcClaimRepositoryPort,
)
from src.domain.ports.repositories.invoice_quota_repository_port import (
    InvoiceQuotaRepositoryPort,
)
from src.domain.ports.repositories.payment_event_repository_port import (
    PaymentEventRepositoryPort,
)
from src.domain.ports.repositories.payment_repository_port import (
    PaymentRepositoryPort,
)
from src.domain.ports.repositories.user_subscription_repository_port import (
    UserSubscriptionRepositoryPort,
)


class UnitOfWorkPort(ABC):
    """Unidad de trabajo transaccional para pagos, suscripciones y cuotas."""

    user_subscriptions: UserSubscriptionRepositoryPort
    free_rfc_claims: FreeRfcClaimRepositoryPort
    invoice_quotas: InvoiceQuotaRepositoryPort
    fiscal_info: FiscalInfoRepositoryPort
    payments: PaymentRepositoryPort
    payment_events: PaymentEventRepositoryPort

    @abstractmethod
    async def __aenter__(self) -> "UnitOfWorkPort":
        pass

    @abstractmethod
    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        pass
