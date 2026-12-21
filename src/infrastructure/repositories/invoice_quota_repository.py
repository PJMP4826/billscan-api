from contextlib import asynccontextmanager
from datetime import datetime
from typing import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from src.config.logger import logger
from src.domain.enums.invoice_quota_status import InvoiceQuotaStatus
from src.domain.ports.repositories.invoice_quota_repository_port import (
    InvoiceQuotaRepositoryPort,
)
from src.infrastructure.database.sql.sql_database_connection_manager import (
    SQLDatabaseConnectionManager,
)
from src.shared.errors.infrastructure_exceptions import PostgresDBException

_IN_USE_STATUSES = (
    InvoiceQuotaStatus.RESERVED.value,
    InvoiceQuotaStatus.CONSUMED.value,
)


class InvoiceQuotaRepository(InvoiceQuotaRepositoryPort):
    """Repositorio de cuota de facturas por usuario y periodo.

    La reserva usa un advisory lock por usuario+periodo para que solicitudes
    concurrentes no pasen ambas la validación del límite. El índice único de
    ``receipt_id`` garantiza idempotencia ante reintentos del mismo recibo.
    """

    def __init__(
        self,
        manager: SQLDatabaseConnectionManager,
        connection: AsyncConnection | None = None,
    ) -> None:
        self._db_manager = manager
        self._connection = connection

    @asynccontextmanager
    async def _transaction(self) -> AsyncGenerator[AsyncConnection, None]:
        if self._connection is not None:
            yield self._connection
            return
        async with self._db_manager.engine.begin() as conn:
            yield conn

    async def try_reserve(
        self,
        *,
        user_id: str,
        period_start: datetime | None,
        rfc_hash: str,
        receipt_id: int,
        max_invoices: int,
    ) -> bool:
        lock_key = (
            f"invoice-quota:{user_id}:"
            f"{period_start.isoformat() if period_start is not None else 'free'}"
        )
        params = {
            "user_id": user_id,
            "period_start": period_start,
            "rfc_hash": rfc_hash,
            "receipt_id": receipt_id,
            "reserved": InvoiceQuotaStatus.RESERVED.value,
            "consumed": InvoiceQuotaStatus.CONSUMED.value,
        }
        try:
            async with self._transaction() as conn:
                await conn.execute(
                    text(
                        "SELECT pg_advisory_xact_lock("
                        "hashtextextended(:lock_key, 0));"
                    ),
                    {"lock_key": lock_key},
                )

                existing = (
                    await conn.execute(
                        text(
                            "SELECT status FROM invoice_quota_usages "
                            "WHERE receipt_id = :receipt_id;"
                        ),
                        {"receipt_id": receipt_id},
                    )
                ).first()

                if existing is not None and existing[0] in _IN_USE_STATUSES:
                    return True

                if max_invoices <= 0:
                    return False

                used = (
                    await conn.execute(
                        text(
                            "SELECT COUNT(*) FROM invoice_quota_usages "
                            "WHERE user_id = :user_id "
                            "AND period_start IS NOT DISTINCT FROM "
                            "CAST(:period_start AS TIMESTAMP WITH TIME ZONE) "
                            "AND status IN (:reserved, :consumed);"
                        ),
                        params,
                    )
                ).scalar_one()

                if int(used) >= max_invoices:
                    return False

                if existing is None:
                    await conn.execute(
                        text(
                            """
                            INSERT INTO invoice_quota_usages (
                                user_id,
                                period_start,
                                rfc_hash,
                                receipt_id,
                                status
                            )
                            VALUES (
                                :user_id,
                                CAST(:period_start AS TIMESTAMP WITH TIME ZONE),
                                :rfc_hash,
                                :receipt_id,
                                :reserved
                            );
                            """
                        ),
                        params,
                    )
                else:
                    await conn.execute(
                        text(
                            """
                            UPDATE invoice_quota_usages
                            SET user_id = :user_id,
                                period_start = CAST(:period_start AS TIMESTAMP WITH TIME ZONE),
                                rfc_hash = :rfc_hash,
                                status = :reserved
                            WHERE receipt_id = :receipt_id;
                            """
                        ),
                        params,
                    )
                return True
        except PostgresDBException:
            raise
        except Exception as exc:
            logger.error(
                "Error al reservar cuota de facturación (receipt_id=%s): %s",
                receipt_id,
                exc,
            )
            raise PostgresDBException(
                "Error al reservar cuota de facturación"
            ) from exc

    async def release(self, receipt_id: int) -> None:
        try:
            async with self._transaction() as conn:
                await conn.execute(
                    text(
                        """
                        UPDATE invoice_quota_usages
                        SET status = :released
                        WHERE receipt_id = :receipt_id
                          AND status <> :consumed;
                        """
                    ),
                    {
                        "receipt_id": receipt_id,
                        "released": InvoiceQuotaStatus.RELEASED.value,
                        "consumed": InvoiceQuotaStatus.CONSUMED.value,
                    },
                )
        except PostgresDBException:
            raise
        except Exception as exc:
            logger.error(
                "Error al liberar cuota de facturación (receipt_id=%s): %s",
                receipt_id,
                exc,
            )
            raise PostgresDBException(
                "Error al liberar cuota de facturación"
            ) from exc

    async def mark_consumed(self, receipt_id: int) -> None:
        try:
            async with self._transaction() as conn:
                await conn.execute(
                    text(
                        """
                        UPDATE invoice_quota_usages
                        SET status = :consumed
                        WHERE receipt_id = :receipt_id;
                        """
                    ),
                    {
                        "receipt_id": receipt_id,
                        "consumed": InvoiceQuotaStatus.CONSUMED.value,
                    },
                )
        except PostgresDBException:
            raise
        except Exception as exc:
            logger.error(
                "Error al marcar cuota consumida (receipt_id=%s): %s",
                receipt_id,
                exc,
            )
            raise PostgresDBException(
                "Error al marcar cuota consumida"
            ) from exc

    async def count_in_use(
        self, *, user_id: str, period_start: datetime | None
    ) -> int:
        params = {
            "user_id": user_id,
            "period_start": period_start,
            "reserved": InvoiceQuotaStatus.RESERVED.value,
            "consumed": InvoiceQuotaStatus.CONSUMED.value,
        }
        try:
            async with self._transaction() as conn:
                result = await conn.execute(
                    text(
                        """
                        SELECT COUNT(*)
                        FROM invoice_quota_usages
                        WHERE user_id = :user_id
                          AND period_start IS NOT DISTINCT FROM
                              CAST(:period_start AS TIMESTAMP WITH TIME ZONE)
                          AND status IN (:reserved, :consumed);
                        """
                    ),
                    params,
                )
                return int(result.scalar_one())
        except PostgresDBException:
            raise
        except Exception as exc:
            logger.error(
                "Error al contar cuota en uso (user_id=%s): %s", user_id, exc
            )
            raise PostgresDBException(
                "Error al contar cuota de facturación"
            ) from exc
