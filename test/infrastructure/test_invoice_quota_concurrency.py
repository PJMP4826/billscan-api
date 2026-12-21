import asyncio
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from src.infrastructure.repositories.invoice_quota_repository import (
    InvoiceQuotaRepository,
)


def _database_url() -> str:
    raw = os.getenv("TEST_DATABASE_URL")
    if not raw:
        pytest.skip(
            "TEST_DATABASE_URL no está definido; se omite la prueba PostgreSQL real."
        )
    if raw.startswith("postgresql://"):
        return raw.replace("postgresql://", "postgresql+asyncpg://", 1)
    return raw


class _EngineManager:
    def __init__(self, engine) -> None:
        self.engine = engine


@asynccontextmanager
async def _quota_repository():
    url = _database_url()
    schema = f"test_quota_{uuid.uuid4().hex[:10]}"
    admin_engine = create_async_engine(url)
    test_engine = None
    try:
        async with admin_engine.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
            await conn.execute(
                text(
                    f'CREATE TABLE "{schema}".users '
                    "(id VARCHAR(255) PRIMARY KEY)"
                )
            )
            await conn.execute(
                text(
                    f'CREATE TABLE "{schema}".receipts '
                    "(id BIGSERIAL PRIMARY KEY)"
                )
            )
            await conn.execute(
                text(
                    f"""
                    CREATE TABLE "{schema}".invoice_quota_usages (
                        id BIGSERIAL PRIMARY KEY,
                        user_id VARCHAR(255) NOT NULL
                            REFERENCES "{schema}".users(id) ON DELETE CASCADE,
                        period_start TIMESTAMP WITH TIME ZONE,
                        rfc_hash VARCHAR(64) NOT NULL,
                        receipt_id BIGINT NOT NULL UNIQUE
                            REFERENCES "{schema}".receipts(id) ON DELETE CASCADE,
                        status VARCHAR(20) NOT NULL DEFAULT 'RESERVED',
                        created_at TIMESTAMP WITH TIME ZONE
                            DEFAULT CURRENT_TIMESTAMP NOT NULL
                    );
                    """
                )
            )

        test_engine = create_async_engine(
            url,
            connect_args={"server_settings": {"search_path": schema}},
        )
        async with test_engine.begin() as conn:
            await conn.execute(
                text('INSERT INTO users (id) VALUES (:id)'),
                {"id": "user_1"},
            )
            for receipt_id in range(1, 6):
                await conn.execute(
                    text("INSERT INTO receipts (id) VALUES (:id)"),
                    {"id": receipt_id},
                )

        yield InvoiceQuotaRepository(manager=_EngineManager(test_engine))  # type: ignore[arg-type]
    finally:
        if test_engine is not None:
            await test_engine.dispose()
        async with admin_engine.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        await admin_engine.dispose()


def test_only_one_concurrent_request_gets_the_last_quota_unit():
    async def scenario():
        async with _quota_repository() as repository:
            results = await asyncio.gather(
                repository.try_reserve(
                    user_id="user_1",
                    period_start=None,
                    rfc_hash="a" * 64,
                    receipt_id=1,
                    max_invoices=1,
                ),
                repository.try_reserve(
                    user_id="user_1",
                    period_start=None,
                    rfc_hash="a" * 64,
                    receipt_id=2,
                    max_invoices=1,
                ),
            )
            assert sorted(results) == [False, True]
            assert (
                await repository.count_in_use(
                    user_id="user_1", period_start=None
                )
                == 1
            )

    asyncio.run(scenario())


def test_same_receipt_retry_is_idempotent_and_periods_are_isolated():
    async def scenario():
        async with _quota_repository() as repository:
            period_start = datetime(2026, 1, 1, tzinfo=timezone.utc)
            first = await repository.try_reserve(
                user_id="user_1",
                period_start=None,
                rfc_hash="a" * 64,
                receipt_id=1,
                max_invoices=1,
            )
            retry = await repository.try_reserve(
                user_id="user_1",
                period_start=None,
                rfc_hash="a" * 64,
                receipt_id=1,
                max_invoices=1,
            )
            assert first is True
            assert retry is True
            assert (
                await repository.count_in_use(
                    user_id="user_1", period_start=None
                )
                == 1
            )

            # El periodo pagado se cuenta por separado del consumo gratuito.
            paid = await repository.try_reserve(
                user_id="user_1",
                period_start=period_start,
                rfc_hash="a" * 64,
                receipt_id=2,
                max_invoices=1,
            )
            assert paid is True
            assert (
                await repository.count_in_use(
                    user_id="user_1", period_start=period_start
                )
                == 1
            )
            assert (
                await repository.count_in_use(
                    user_id="user_1", period_start=None
                )
                == 1
            )

            # Liberar una reserva permite reutilizar la unidad.
            await repository.release(2)
            assert (
                await repository.count_in_use(
                    user_id="user_1", period_start=period_start
                )
                == 0
            )
            reused = await repository.try_reserve(
                user_id="user_1",
                period_start=period_start,
                rfc_hash="a" * 64,
                receipt_id=3,
                max_invoices=1,
            )
            assert reused is True
            assert (
                await repository.count_in_use(
                    user_id="user_1", period_start=period_start
                )
                == 1
            )

    asyncio.run(scenario())


def test_same_receipt_concurrent_retries_consume_once():
    async def scenario():
        async with _quota_repository() as repository:
            results = await asyncio.gather(
                *[
                    repository.try_reserve(
                        user_id="user_1",
                        period_start=None,
                        rfc_hash="a" * 64,
                        receipt_id=1,
                        max_invoices=1,
                    )
                    for _ in range(3)
                ]
            )
            assert results == [True, True, True]
            assert (
                await repository.count_in_use(
                    user_id="user_1", period_start=None
                )
                == 1
            )

    asyncio.run(scenario())
