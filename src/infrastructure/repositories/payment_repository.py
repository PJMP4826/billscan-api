import json
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from src.config.logger import logger
from src.domain.entities.payment import Payment
from src.domain.enums.payment_provider import PaymentProvider
from src.domain.enums.payment_status import PaymentStatus
from src.domain.enums.plan_code import PlanCode
from src.domain.ports.repositories.payment_repository_port import (
    PaymentRepositoryPort,
)
from src.infrastructure.database.sql.sql_database_connection_manager import (
    SQLDatabaseConnectionManager,
)
from src.shared.errors.infrastructure_exceptions import PostgresDBException

_SELECT_COLUMNS = """
    id,
    user_id,
    plan_code,
    amount_centavos,
    contracted_invoices_limit,
    currency,
    status,
    provider,
    provider_payment_id,
    checkout_token,
    idempotency_key,
    failure_code,
    failure_message,
    metadata,
    period_start,
    period_end,
    last_event_at,
    confirmed_at,
    failed_at,
    canceled_at
"""


def _to_payment(row: dict[str, Any]) -> Payment:
    metadata = row["metadata"]
    if isinstance(metadata, str):
        metadata = json.loads(metadata)
    return Payment(
        id=int(row["id"]),
        user_id=row["user_id"],
        plan_code=PlanCode(row["plan_code"]),
        amount_centavos=int(row["amount_centavos"]),
        contracted_invoices_limit=int(row["contracted_invoices_limit"]),
        currency=str(row["currency"]).strip(),
        status=PaymentStatus(row["status"]),
        provider=PaymentProvider(row["provider"]),
        provider_payment_id=row["provider_payment_id"],
        checkout_token=row["checkout_token"],
        idempotency_key=row["idempotency_key"],
        failure_code=row["failure_code"],
        failure_message=row["failure_message"],
        metadata=metadata or {},
        period_start=row["period_start"],
        period_end=row["period_end"],
        last_event_at=row["last_event_at"],
        confirmed_at=row["confirmed_at"],
        failed_at=row["failed_at"],
        canceled_at=row["canceled_at"],
    )


def _params(payment: Payment) -> dict[str, Any]:
    return {
        "id": payment.id,
        "user_id": payment.user_id,
        "plan_code": payment.plan_code.value,
        "amount_centavos": payment.amount_centavos,
        "contracted_invoices_limit": payment.contracted_invoices_limit,
        "currency": payment.currency,
        "status": payment.status.value,
        "provider": payment.provider.value,
        "provider_payment_id": payment.provider_payment_id,
        "checkout_token": payment.checkout_token,
        "idempotency_key": payment.idempotency_key,
        "failure_code": payment.failure_code,
        "failure_message": payment.failure_message,
        "metadata": json.dumps(payment.metadata),
        "period_start": payment.period_start,
        "period_end": payment.period_end,
        "last_event_at": payment.last_event_at,
        "confirmed_at": payment.confirmed_at,
        "failed_at": payment.failed_at,
        "canceled_at": payment.canceled_at,
    }


class PaymentRepository(PaymentRepositoryPort):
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

    async def create(self, payment: Payment) -> Payment:
        try:
            async with self._transaction() as conn:
                result = await conn.execute(
                    text(
                        f"""
                        INSERT INTO payments (
                            user_id, plan_code, amount_centavos,
                            contracted_invoices_limit, currency, status,
                            provider, provider_payment_id, checkout_token,
                            idempotency_key, failure_code, failure_message,
                            metadata, period_start, period_end, last_event_at,
                            confirmed_at, failed_at, canceled_at
                        )
                        VALUES (
                            :user_id, :plan_code, :amount_centavos,
                            :contracted_invoices_limit, :currency, :status,
                            :provider, :provider_payment_id, :checkout_token,
                            :idempotency_key, :failure_code, :failure_message,
                            CAST(:metadata AS JSONB), :period_start,
                            :period_end, :last_event_at, :confirmed_at,
                            :failed_at, :canceled_at
                        )
                        RETURNING {_SELECT_COLUMNS};
                        """
                    ),
                    _params(payment),
                )
                row = result.mappings().first()
                if row is None:
                    raise PostgresDBException("No se pudo crear el pago")
                created = _to_payment(dict(row))

                # La metadata que viaja al proveedor incluye payment_id,
                # que solo existe después del INSERT (fallback DEC-022).
                created.metadata = {
                    **created.metadata,
                    "payment_id": str(created.id),
                    "user_id": created.user_id,
                    "plan_code": created.plan_code.value,
                }
                await conn.execute(
                    text(
                        """
                        UPDATE payments
                        SET metadata = CAST(:metadata AS JSONB),
                            updated_at = CURRENT_TIMESTAMP
                        WHERE id = :id;
                        """
                    ),
                    {
                        "id": created.id,
                        "metadata": json.dumps(created.metadata),
                    },
                )
                return created
        except PostgresDBException:
            raise
        except Exception as exc:
            logger.error(
                "Error al crear pago (user_id=%s, plan_code=%s): %s",
                payment.user_id,
                payment.plan_code.value,
                exc,
            )
            raise PostgresDBException("Error al crear el pago") from exc

    async def save(self, payment: Payment) -> None:
        if payment.id is None:
            raise PostgresDBException("No se puede guardar un pago sin id")
        try:
            async with self._transaction() as conn:
                result = await conn.execute(
                    text(
                        """
                        UPDATE payments
                        SET user_id = :user_id,
                            plan_code = :plan_code,
                            amount_centavos = :amount_centavos,
                            contracted_invoices_limit =
                                :contracted_invoices_limit,
                            currency = :currency,
                            status = :status,
                            provider = :provider,
                            provider_payment_id = :provider_payment_id,
                            checkout_token = :checkout_token,
                            idempotency_key = :idempotency_key,
                            failure_code = :failure_code,
                            failure_message = :failure_message,
                            metadata = CAST(:metadata AS JSONB),
                            period_start = :period_start,
                            period_end = :period_end,
                            last_event_at = :last_event_at,
                            confirmed_at = :confirmed_at,
                            failed_at = :failed_at,
                            canceled_at = :canceled_at,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE id = :id
                        RETURNING id;
                        """
                    ),
                    _params(payment),
                )
                if result.mappings().first() is None:
                    raise PostgresDBException("El pago no existe")
        except PostgresDBException:
            raise
        except Exception as exc:
            logger.error("Error al guardar pago (id=%s): %s", payment.id, exc)
            raise PostgresDBException("Error al guardar el pago") from exc

    async def get_by_id(
        self, payment_id: int, *, for_update: bool = False
    ) -> Payment | None:
        return await self._find_one(
            "id = :id", {"id": payment_id}, for_update=for_update
        )

    async def find_by_provider_payment_id(
        self,
        provider: PaymentProvider,
        provider_payment_id: str,
        *,
        for_update: bool = False,
    ) -> Payment | None:
        return await self._find_one(
            "provider = :provider AND provider_payment_id = :provider_payment_id",
            {
                "provider": provider.value,
                "provider_payment_id": provider_payment_id,
            },
            for_update=for_update,
        )

    async def _find_one(
        self,
        where: str,
        params: dict[str, Any],
        *,
        for_update: bool,
    ) -> Payment | None:
        lock_clause = " FOR UPDATE" if for_update else ""
        try:
            async with self._transaction() as conn:
                result = await conn.execute(
                    text(
                        f"""
                        SELECT {_SELECT_COLUMNS}
                        FROM payments
                        WHERE {where}{lock_clause};
                        """
                    ),
                    params,
                )
                row = result.mappings().first()
                return _to_payment(dict(row)) if row else None
        except Exception as exc:
            logger.error("Error al consultar pago (%s): %s", where, exc)
            raise PostgresDBException("Error al consultar el pago") from exc

    async def find_reusable_pending(
        self,
        *,
        user_id: str,
        plan_code: PlanCode,
        provider: PaymentProvider,
        created_after: datetime,
    ) -> Payment | None:
        try:
            async with self._transaction() as conn:
                result = await conn.execute(
                    text(
                        f"""
                        SELECT {_SELECT_COLUMNS}
                        FROM payments
                        WHERE user_id = :user_id
                          AND plan_code = :plan_code
                          AND provider = :provider
                          AND status IN ('PENDING', 'PROCESSING')
                          AND (
                              created_at >= :created_after
                              OR provider_payment_id IS NULL
                          )
                        ORDER BY created_at DESC, id DESC
                        LIMIT 1
                        FOR UPDATE;
                        """
                    ),
                    {
                        "user_id": user_id,
                        "plan_code": plan_code.value,
                        "provider": provider.value,
                        "created_after": created_after,
                    },
                )
                row = result.mappings().first()
                return _to_payment(dict(row)) if row else None
        except Exception as exc:
            logger.error(
                "Error al buscar pago reutilizable (user_id=%s): %s",
                user_id,
                exc,
            )
            raise PostgresDBException(
                "Error al consultar pagos pendientes"
            ) from exc

    async def exists_review_for_user(self, user_id: str) -> bool:
        try:
            async with self._transaction() as conn:
                result = await conn.execute(
                    text(
                        """
                        SELECT 1
                        FROM payments
                        WHERE user_id = :user_id AND status = 'REVIEW'
                        LIMIT 1;
                        """
                    ),
                    {"user_id": user_id},
                )
                return result.first() is not None
        except Exception as exc:
            logger.error(
                "Error al consultar pagos REVIEW (user_id=%s): %s",
                user_id,
                exc,
            )
            raise PostgresDBException(
                "Error al consultar pagos en revisión"
            ) from exc

    async def acquire_user_checkout_lock(self, user_id: str) -> None:
        # Advisory lock transaccional: se libera en commit/rollback y
        # serializa los checkouts del mismo usuario entre procesos.
        try:
            async with self._transaction() as conn:
                await conn.execute(
                    text(
                        "SELECT pg_advisory_xact_lock("
                        "hashtext(:lock_key));"
                    ),
                    {"lock_key": f"payment_checkout:{user_id}"},
                )
        except Exception as exc:
            logger.error(
                "Error al bloquear checkout (user_id=%s): %s", user_id, exc
            )
            raise PostgresDBException(
                "Error al iniciar el checkout"
            ) from exc
