from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from src.config.logger import logger
from src.domain.entities.free_rfc_claim import FreeRfcClaim
from src.domain.ports.repositories.free_rfc_claim_repository_port import (
    FreeRfcClaimRepositoryPort,
)
from src.infrastructure.database.sql.sql_database_connection_manager import (
    SQLDatabaseConnectionManager,
)
from src.shared.errors.infrastructure_exceptions import PostgresDBException

_SELECT_COLUMNS = """
    id,
    rfc_hash,
    user_id,
    first_receipt_id,
    created_at
"""


def _to_claim(row: dict[str, Any]) -> FreeRfcClaim:
    return FreeRfcClaim(
        id=int(row["id"]),
        rfc_hash=str(row["rfc_hash"]),
        user_id=row["user_id"],
        first_receipt_id=row["first_receipt_id"],
        created_at=row["created_at"],
    )


class FreeRfcClaimRepository(FreeRfcClaimRepositoryPort):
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

    async def find_by_rfc_hash(
        self, rfc_hash: str, *, for_update: bool = False
    ) -> FreeRfcClaim | None:
        lock_clause = " FOR UPDATE" if for_update else ""
        try:
            async with self._transaction() as conn:
                result = await conn.execute(
                    text(
                        f"""
                        SELECT {_SELECT_COLUMNS}
                        FROM free_rfc_claims
                        WHERE rfc_hash = :rfc_hash{lock_clause};
                        """
                    ),
                    {"rfc_hash": rfc_hash},
                )
                row = result.mappings().first()
                return _to_claim(dict(row)) if row else None
        except PostgresDBException:
            raise
        except Exception as exc:
            logger.error(
                "Error al consultar claim gratuito (rfc_hash=%s): %s",
                rfc_hash,
                exc,
            )
            raise PostgresDBException(
                "Error al consultar la reclamación gratuita de RFC"
            ) from exc

    async def find_by_user_id(self, user_id: str) -> FreeRfcClaim | None:
        try:
            async with self._transaction() as conn:
                result = await conn.execute(
                    text(
                        f"""
                        SELECT {_SELECT_COLUMNS}
                        FROM free_rfc_claims
                        WHERE user_id = :user_id
                        ORDER BY id DESC
                        LIMIT 1;
                        """
                    ),
                    {"user_id": user_id},
                )
                row = result.mappings().first()
                return _to_claim(dict(row)) if row else None
        except PostgresDBException:
            raise
        except Exception as exc:
            logger.error(
                "Error al consultar claim gratuito (user_id=%s): %s",
                user_id,
                exc,
            )
            raise PostgresDBException(
                "Error al consultar la reclamación gratuita de RFC"
            ) from exc

    async def claim_or_get(
        self, *, rfc_hash: str, user_id: str, first_receipt_id: int
    ) -> tuple[FreeRfcClaim, bool]:
        try:
            async with self._transaction() as conn:
                inserted = await conn.execute(
                    text(
                        f"""
                        INSERT INTO free_rfc_claims (
                            rfc_hash,
                            user_id,
                            first_receipt_id
                        )
                        VALUES (
                            :rfc_hash,
                            :user_id,
                            :first_receipt_id
                        )
                        ON CONFLICT (rfc_hash) DO NOTHING
                        RETURNING {_SELECT_COLUMNS};
                        """
                    ),
                    {
                        "rfc_hash": rfc_hash,
                        "user_id": user_id,
                        "first_receipt_id": first_receipt_id,
                    },
                )
                inserted_row = inserted.mappings().first()
                if inserted_row is not None:
                    return _to_claim(dict(inserted_row)), True

                existing = await conn.execute(
                    text(
                        f"""
                        SELECT {_SELECT_COLUMNS}
                        FROM free_rfc_claims
                        WHERE rfc_hash = :rfc_hash;
                        """
                    ),
                    {"rfc_hash": rfc_hash},
                )
                existing_row = existing.mappings().first()
                if existing_row is None:
                    raise PostgresDBException(
                        "Conflicto de claim gratuito sin fila existente"
                    )
                return _to_claim(dict(existing_row)), False
        except PostgresDBException:
            raise
        except Exception as exc:
            logger.error(
                "Error al crear claim gratuito (rfc_hash=%s): %s",
                rfc_hash,
                exc,
            )
            raise PostgresDBException(
                "Error al crear la reclamación gratuita de RFC"
            ) from exc
