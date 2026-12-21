from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from src.config.logger import logger
from src.domain.entities.user_subscription import UserSubscription
from src.domain.enums.plan_code import PlanCode
from src.domain.enums.subscription_status import SubscriptionStatus
from src.domain.ports.repositories.user_subscription_repository_port import (
    UserSubscriptionRepositoryPort,
)
from src.infrastructure.database.sql.sql_database_connection_manager import (
    SQLDatabaseConnectionManager,
)
from src.shared.errors.infrastructure_exceptions import PostgresDBException

_SELECT_COLUMNS = """
    id,
    user_id,
    plan_code,
    status,
    current_period_start,
    current_period_end,
    first_paid_at,
    contracted_invoices_limit
"""


def _to_subscription(row: dict[str, Any]) -> UserSubscription:
    return UserSubscription(
        id=int(row["id"]),
        user_id=str(row["user_id"]),
        plan_code=PlanCode(row["plan_code"]),
        status=SubscriptionStatus(row["status"]),
        current_period_start=row["current_period_start"],
        current_period_end=row["current_period_end"],
        first_paid_at=row["first_paid_at"],
        contracted_invoices_limit=row["contracted_invoices_limit"],
    )


class UserSubscriptionRepository(UserSubscriptionRepositoryPort):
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

    async def insert_free_if_not_exists(self, user_id: str) -> UserSubscription:
        try:
            async with self._transaction() as conn:
                await conn.execute(
                    text(
                        """
                        INSERT INTO user_subscriptions (user_id)
                        VALUES (:user_id)
                        ON CONFLICT (user_id) DO NOTHING;
                        """
                    ),
                    {"user_id": user_id},
                )
                result = await conn.execute(
                    text(
                        f"""
                        SELECT {_SELECT_COLUMNS}
                        FROM user_subscriptions
                        WHERE user_id = :user_id;
                        """
                    ),
                    {"user_id": user_id},
                )
                row = result.mappings().first()
                if row is None:
                    raise PostgresDBException(
                        "No se pudo crear la suscripción FREE del usuario"
                    )
                return _to_subscription(dict(row))
        except PostgresDBException:
            raise
        except Exception as exc:
            logger.error(
                "Error al crear suscripción FREE (user_id=%s): %s", user_id, exc
            )
            raise PostgresDBException(
                "Error al crear la suscripción del usuario"
            ) from exc

    async def get_by_user_id(
        self, user_id: str, *, for_update: bool = False
    ) -> UserSubscription | None:
        lock_clause = " FOR UPDATE" if for_update else ""
        try:
            async with self._transaction() as conn:
                result = await conn.execute(
                    text(
                        f"""
                        SELECT {_SELECT_COLUMNS}
                        FROM user_subscriptions
                        WHERE user_id = :user_id{lock_clause};
                        """
                    ),
                    {"user_id": user_id},
                )
                row = result.mappings().first()
                return _to_subscription(dict(row)) if row else None
        except PostgresDBException:
            raise
        except Exception as exc:
            logger.error(
                "Error al consultar suscripción (user_id=%s): %s", user_id, exc
            )
            raise PostgresDBException(
                "Error al consultar la suscripción del usuario"
            ) from exc

    async def save(self, subscription: UserSubscription) -> None:
        try:
            async with self._transaction() as conn:
                result = await conn.execute(
                    text(
                        """
                        UPDATE user_subscriptions
                        SET plan_code = :plan_code,
                            status = :status,
                            current_period_start = :current_period_start,
                            current_period_end = :current_period_end,
                            first_paid_at = COALESCE(first_paid_at, :first_paid_at),
                            contracted_invoices_limit = :contracted_invoices_limit,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE user_id = :user_id
                        RETURNING id;
                        """
                    ),
                    {
                        "user_id": subscription.user_id,
                        "plan_code": subscription.plan_code.value,
                        "status": subscription.status.value,
                        "current_period_start": subscription.current_period_start,
                        "current_period_end": subscription.current_period_end,
                        "first_paid_at": subscription.first_paid_at,
                        "contracted_invoices_limit": (
                            subscription.contracted_invoices_limit
                        ),
                    },
                )
                if result.mappings().first() is None:
                    raise PostgresDBException(
                        "La suscripción del usuario no existe"
                    )
        except PostgresDBException:
            raise
        except Exception as exc:
            logger.error(
                "Error al guardar suscripción (user_id=%s): %s",
                subscription.user_id,
                exc,
            )
            raise PostgresDBException(
                "Error al guardar la suscripción del usuario"
            ) from exc
