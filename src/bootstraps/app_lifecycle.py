import asyncio
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI

from src.config.logger import logger
from src.config.settings import settings
from src.bootstraps.services.infrastructure_bootstrap_services import (
    get_expo_push_adapter,
    get_facturagpt_billing_adapter,
)

_facturagpt_adapter_instance = get_facturagpt_billing_adapter()
_expo_push_adapter_instance = get_expo_push_adapter()


async def _run_browser_reconciliation_loop() -> None:
    """Polling periódico de timbrados de Browser Use en `PROCESSING`.

    Browser Use no tiene webhooks, así que este loop consulta el estado de los
    runs pendientes y aplica el resultado. Corre en el mismo event loop del
    proceso (simple, single-worker).
    """
    from src.bootstraps.use_cases_bootstrap import (
        get_process_browser_use_billing_result_use_case,
    )
    from src.bootstraps.repositories.repositories_bootstrap import (
        get_receipt_billing_detail_repository,
    )

    try:
        use_case = get_process_browser_use_billing_result_use_case()
        repo = get_receipt_billing_detail_repository()
    except Exception as exc:  # noqa: BLE001 - no tumbar la app por esto
        logger.error(
            "No se pudo inicializar el loop de reconciliación de BrowserUse: %s",
            exc,
            exc_info=True,
        )
        return

    interval = settings.billing_reconcile_interval_seconds
    min_age = settings.billing_reconcile_min_age_seconds
    batch_size = settings.billing_reconcile_batch_size

    logger.info(
        "Loop de reconciliación de BrowserUse activo "
        "(interval=%.1fs, min_age=%.1fs, batch=%d).",
        interval,
        min_age,
        batch_size,
    )

    while True:
        try:
            cutoff = datetime.now(timezone.utc) - timedelta(seconds=min_age)
            rows = await repo.find_processing_provider_sessions(
                older_than=cutoff, limit=batch_size
            )
            for row in rows:
                await use_case.execute(int(row["receipt_id"]))
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - el loop nunca debe morir
            logger.error(
                "Error en el loop de reconciliación de BrowserUse: %s",
                exc,
                exc_info=True,
            )
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Manages the lifespan (startup and shutdown) of the FastAPI application.
    """

    await _facturagpt_adapter_instance.startup()
    await _expo_push_adapter_instance.startup()

    reconcile_task: asyncio.Task[None] | None = None
    if settings.billing_provider == "browser_use":
        reconcile_task = asyncio.create_task(_run_browser_reconciliation_loop())

    yield  # Aquí es donde la aplicación FastAPI corre y atiende peticiones

    if reconcile_task is not None:
        reconcile_task.cancel()
        with suppress(asyncio.CancelledError):
            await reconcile_task

    await _expo_push_adapter_instance.shutdown()
    await _facturagpt_adapter_instance.shutdown()
