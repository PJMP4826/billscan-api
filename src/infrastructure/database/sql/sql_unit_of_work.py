from types import TracebackType

from src.domain.ports.unit_of_work_port import UnitOfWorkPort
from src.infrastructure.database.sql.sql_database_connection_manager import (
    SQLDatabaseConnectionManager,
)
from src.infrastructure.repositories.fiscal_info_repository import (
    FiscalInfoRepository,
)
from src.infrastructure.repositories.free_rfc_claim_repository import (
    FreeRfcClaimRepository,
)
from src.infrastructure.repositories.invoice_quota_repository import (
    InvoiceQuotaRepository,
)
from src.infrastructure.repositories.payment_event_repository import (
    PaymentEventRepository,
)
from src.infrastructure.repositories.payment_repository import PaymentRepository
from src.infrastructure.repositories.user_subscription_repository import (
    UserSubscriptionRepository,
)


class SqlUnitOfWork(UnitOfWorkPort):
    """Transacción SQL con repositorios ligados a la misma conexión."""

    def __init__(self, manager: SQLDatabaseConnectionManager) -> None:
        self._manager = manager
        self._transaction_context = None
        self._connection = None

    async def __aenter__(self) -> "SqlUnitOfWork":
        self._transaction_context = self._manager.engine.begin()
        self._connection = await self._transaction_context.__aenter__()
        self.user_subscriptions = UserSubscriptionRepository(
            manager=self._manager, connection=self._connection
        )
        self.free_rfc_claims = FreeRfcClaimRepository(
            manager=self._manager, connection=self._connection
        )
        self.invoice_quotas = InvoiceQuotaRepository(
            manager=self._manager, connection=self._connection
        )
        self.fiscal_info = FiscalInfoRepository(
            manager=self._manager, connection=self._connection
        )
        self.payments = PaymentRepository(
            manager=self._manager, connection=self._connection
        )
        self.payment_events = PaymentEventRepository(
            manager=self._manager, connection=self._connection
        )
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        try:
            if self._transaction_context is not None:
                await self._transaction_context.__aexit__(
                    exc_type, exc, traceback
                )
        finally:
            self._transaction_context = None
            self._connection = None
