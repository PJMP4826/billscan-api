from abc import ABC, abstractmethod
from datetime import datetime


class InvoiceQuotaRepositoryPort(ABC):
    """Contrato para el consumo atómico de la cuota por usuario y periodo."""

    @abstractmethod
    async def try_reserve(
        self,
        *,
        user_id: str,
        period_start: datetime | None,
        rfc_hash: str,
        receipt_id: int,
        max_invoices: int,
    ) -> bool:
        """Reserva cupo para un receipt dentro de su usuario y periodo.

        Es idempotente por ``receipt_id``: reintentar el mismo ticket no
        consume cupo adicional. Devuelve ``False`` si ya se alcanzó el límite.
        """
        pass

    @abstractmethod
    async def release(self, receipt_id: int) -> None:
        """Devuelve el cupo de un intento fallido."""
        pass

    @abstractmethod
    async def mark_consumed(self, receipt_id: int) -> None:
        """Marca la factura como timbrada (``COMPLETED``)."""
        pass

    @abstractmethod
    async def count_in_use(
        self, *, user_id: str, period_start: datetime | None
    ) -> int:
        """Cuenta las facturas reservadas o consumidas de un usuario y periodo."""
        pass
