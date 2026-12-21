import json
from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from src.config.logger import logger
from src.domain.entities.payment_event import PaymentEvent
from src.domain.enums.payment_environment import PaymentEnvironment
from src.domain.enums.payment_event_outcome import PaymentEventOutcome
from src.domain.enums.payment_provider import PaymentProvider
from src.domain.ports.repositories.payment_event_repository_port import (
    PaymentEventRepositoryPort,
)
from src.infrastructure.database.sql.sql_database_connection_manager import (
    SQLDatabaseConnectionManager,
)
from src.shared.errors.infrastructure_exceptions import PostgresDBException

_SELECT_COLUMNS = """
    id,
    provider,
    provider_event_id,
    event_type,
    environment,
    payment_id,
    payload,
    outcome,
    occurred_at,
    received_at,
    processed_at
"""


def _to_event(row: dict[str, Any]) -> PaymentEvent:
    payload = row["payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)
    return PaymentEvent(
        id=int(row["id"]),
        provider=PaymentProvider(row["provider"]),
        provider_event_id=str(row["provider_event_id"]),
        event_type=str(row["event_type"]),
        environment=PaymentEnvironment(row["environment"]),
        payment_id=row["payment_id"],
        payload=payload or {},
        outcome=PaymentEventOutcome(row["outcome"]),
        occurred_at=row["occurred_at"],
        received_at=row["received_at"],
        processed_at=row["processed_at"],
    )


class PaymentEventRepository(PaymentEventRepositoryPort):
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

    async def insert_if_not_exists(
        self, event: PaymentEvent
    ) -> tuple[PaymentEvent, bool]:
        try:
            async with self._transaction() as conn:
                inserted = await conn.execute(
                    text(
                        f"""
                        INSERT INTO payment_events (
                            provider, provider_event_id, event_type,
                            environment, payment_id, payload, outcome,
                            occurred_at
                        )
                        VALUES (
                            :provider, :provider_event_id, :event_type,
                            :environment, :payment_id,
                            CAST(:payload AS JSONB), :outcome, :occurred_at
                        )
                        ON CONFLICT (provider, provider_event_id) DO NOTHING
                        RETURNING {_SELECT_COLUMNS};
                        """
                    ),
                    {
                        "provider": event.provider.value,
                        "provider_event_id": event.provider_event_id,
                        "event_type": event.event_type,
                        "environment": event.environment.value,
                        "payment_id": event.payment_id,
                        "payload": json.dumps(event.payload),
                        "outcome": event.outcome.value,
                        "occurred_at": event.occurred_at,
                    },
                )
                inserted_row = inserted.mappings().first()
                if inserted_row is not None:
                    return _to_event(dict(inserted_row)), True

                existing = await conn.execute(
                    text(
                        f"""
                        SELECT {_SELECT_COLUMNS}
                        FROM payment_events
                        WHERE provider = :provider
                          AND provider_event_id = :provider_event_id;
                        """
                    ),
                    {
                        "provider": event.provider.value,
                        "provider_event_id": event.provider_event_id,
                    },
                )
                existing_row = existing.mappings().first()
                if existing_row is None:
                    raise PostgresDBException(
                        "Conflicto de evento de pago sin fila existente"
                    )
                return _to_event(dict(existing_row)), False
        except PostgresDBException:
            raise
        except Exception as exc:
            logger.error(
                "Error al registrar evento de pago "
                "(provider_event_id=%s): %s",
                event.provider_event_id,
                exc,
            )
            raise PostgresDBException(
                "Error al registrar el evento de pago"
            ) from exc

    async def find_by_provider_event_id(
        self, provider: PaymentProvider, provider_event_id: str
    ) -> PaymentEvent | None:
        try:
            async with self._transaction() as conn:
                result = await conn.execute(
                    text(
                        f"""
                        SELECT {_SELECT_COLUMNS}
                        FROM payment_events
                        WHERE provider = :provider
                          AND provider_event_id = :provider_event_id;
                        """
                    ),
                    {
                        "provider": provider.value,
                        "provider_event_id": provider_event_id,
                    },
                )
                row = result.mappings().first()
                return _to_event(dict(row)) if row else None
        except Exception as exc:
            logger.error(
                "Error al consultar evento de pago "
                "(provider_event_id=%s): %s",
                provider_event_id,
                exc,
            )
            raise PostgresDBException(
                "Error al consultar el evento de pago"
            ) from exc

    async def save(self, event: PaymentEvent) -> None:
        if event.id is None:
            raise PostgresDBException(
                "No se puede guardar un evento de pago sin id"
            )
        try:
            async with self._transaction() as conn:
                result = await conn.execute(
                    text(
                        """
                        UPDATE payment_events
                        SET payment_id = :payment_id,
                            outcome = :outcome,
                            processed_at = :processed_at
                        WHERE id = :id
                        RETURNING id;
                        """
                    ),
                    {
                        "id": event.id,
                        "payment_id": event.payment_id,
                        "outcome": event.outcome.value,
                        "processed_at": event.processed_at,
                    },
                )
                if result.mappings().first() is None:
                    raise PostgresDBException("El evento de pago no existe")
        except PostgresDBException:
            raise
        except Exception as exc:
            logger.error(
                "Error al guardar evento de pago (id=%s): %s", event.id, exc
            )
            raise PostgresDBException(
                "Error al guardar el evento de pago"
            ) from exc
