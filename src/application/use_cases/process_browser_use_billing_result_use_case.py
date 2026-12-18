"""
ProcessBrowserUseBillingResultUseCase — finaliza timbrados de Browser Use.

Browser Use no tiene webhooks: el adapter hace `submit` rápido y deja el run en
`PROCESSING`. Este use case (invocado por el loop de reconciliación del
lifespan) consulta el estado del run por polling y, al terminar:

- COMPLETED: descarga XML/PDF, parsea el CFDI, marca el receipt como
  `COMPLETED` (con `cfdi_summary`/`completed_at`), consume la cuota, sube los
  archivos a storage y registra `billing_files`; opcionalmente notifica push.
- FAILED / timeout: marca `FAILED` y libera la cuota.

La lógica de aplicación de resultado se mantiene intencionalmente separada del
flujo de webhooks de FacturaGPT (duplicada), por decisión de diseño.
"""

import re
from datetime import datetime, timezone
from typing import Any

from src.application.dtos.cfdi import CfdiDto
from src.application.dtos.invoice_files_dto import InvoiceFiles
from src.application.dtos.invoice_result_dto import InvoiceResult
from src.application.dtos.push_notification_dto import PushNotification
from src.config.logger import logger
from src.domain.enums.billing_file_type import BillingFileType
from src.domain.enums.billing_status import BillingStatus
from src.domain.ports.cancellable_billing_provider import (
    CancellableBillingProviderPort,
)
from src.domain.ports.file_storage_port import FileStoragePort
from src.domain.ports.push_notification_port import PushNotificationPort
from src.domain.ports.repositories.billing_file_repository_port import (
    BillingFileRepositoryPort,
)
from src.domain.ports.repositories.invoice_quota_repository_port import (
    InvoiceQuotaRepositoryPort,
)
from src.domain.ports.repositories.push_token_repository_port import (
    PushTokenRepositoryPort,
)
from src.domain.ports.repositories.receipt_billing_detail_repository_port import (
    ReceiptBillingDetailRepositoryPort,
)
from src.domain.ports.repositories.receipt_repository_port import ReceiptRepositoryPort
from src.infrastructure.adapters.cfdi_parser import CfdiParser
from src.shared.errors.billing_exceptions import BillingProviderError

_SAFE_CHARS = re.compile(r"[^A-Za-z0-9_-]+")


def _safe_filename(value: str | None, fallback: str) -> str:
    """Normaliza el identificador a caracteres seguros para una key de storage."""
    if not value:
        return fallback
    cleaned = _SAFE_CHARS.sub("_", value).strip("_")
    return cleaned if cleaned else fallback


class ProcessBrowserUseBillingResultUseCase:
    def __init__(
        self,
        billing_provider: CancellableBillingProviderPort,
        receipt_repository: ReceiptRepositoryPort,
        billing_detail_repository: ReceiptBillingDetailRepositoryPort,
        billing_file_repository: BillingFileRepositoryPort,
        file_storage: FileStoragePort,
        invoice_quota_repository: InvoiceQuotaRepositoryPort,
        push_notificator: PushNotificationPort,
        push_token_repository: PushTokenRepositoryPort,
        run_timeout_seconds: float = 600.0,
    ) -> None:
        self._billing_provider = billing_provider
        self._receipt_repository = receipt_repository
        self._billing_detail_repository = billing_detail_repository
        self._billing_file_repository = billing_file_repository
        self._file_storage = file_storage
        self._invoice_quota_repository = invoice_quota_repository
        self._push_notificator = push_notificator
        self._push_token_repository = push_token_repository
        self._run_timeout_seconds = run_timeout_seconds

    async def execute(self, receipt_id: int) -> None:
        detail = await self._billing_detail_repository.find_by_receipt_id(
            receipt_id=receipt_id
        )
        if detail is None:
            return

        if str(detail.get("billing_status")) != BillingStatus.PROCESSING.value:
            return

        session_id = detail.get("provider_session_id")
        if not session_id:
            return

        try:
            result = await self._billing_provider.get_invoice_status(session_id)
        except BillingProviderError as exc:
            # No se puede resolver el estado (run no encontrado, API caída...).
            # Dejamos el receipt en PROCESSING para reintentar en otra pasada.
            logger.warning(
                "No se pudo consultar el estado del run %s (receipt %s): %s",
                session_id,
                receipt_id,
                exc,
            )
            return
        except Exception as exc:  # noqa: BLE001 - nunca tumbar el loop
            logger.error(
                "Error inesperado consultando el run %s (receipt %s): %s",
                session_id,
                receipt_id,
                exc,
                exc_info=True,
            )
            return

        if result.status is BillingStatus.PROCESSING:
            if self._is_timed_out(detail):
                await self._apply_timeout(receipt_id=receipt_id, session_id=session_id)
            return

        if result.status is BillingStatus.COMPLETED:
            await self._apply_completed(receipt_id=receipt_id, session_id=session_id)
            return

        await self._apply_failed(receipt_id=receipt_id, result=result)

    # ------------------------------------------------------------------
    # Result application
    # ------------------------------------------------------------------

    async def _apply_completed(self, receipt_id: int, session_id: str) -> None:
        files_result = await self._billing_provider.get_invoice_files(session_id)
        files = (
            files_result
            if isinstance(files_result, InvoiceFiles)
            else getattr(files_result, "files", None)
        ) or InvoiceFiles()

        receipt = await self._receipt_repository.find_by_id(receipt_id=receipt_id)
        receipt_uuid = receipt.receipt_uuid

        xml_content: bytes | None = None
        xml_mime_type = BillingFileType.XML.mime_type
        cfdi_content: CfdiDto | None = None
        if files.xml_url:
            xml_content, xml_mime_type = await self._billing_provider.download_invoice_file(
                files.xml_url
            )
            cfdi_content = CfdiParser.parse_bytes(xml_content=xml_content)

        # Persistir primero el resultado fiscal: es lo que ve el cliente.
        await self._billing_detail_repository.update_billing_status(
            receipt_id=receipt_id,
            billing_status=BillingStatus.COMPLETED.value,
            provider_session_id=session_id,
            cfdi_content=(
                cfdi_content.to_dict() if cfdi_content is not None else None
            ),
            completed_at=datetime.now(timezone.utc).isoformat(),
        )

        # La factura quedó timbrada: la reserva pasa a consumida.
        await self._invoice_quota_repository.mark_consumed(receipt_id)

        base = _safe_filename(receipt_uuid, "factura")
        xml_key = None
        pdf_key = None
        if xml_content is not None:
            xml_key = await self._store_invoice_file(
                content_data=xml_content,
                mime_type=xml_mime_type,
                file_type=BillingFileType.XML,
                base=base,
            )
        if files.pdf_url:
            pdf_content, pdf_mime_type = await (
                self._billing_provider.download_invoice_file(files.pdf_url)
            )
            pdf_key = await self._store_invoice_file(
                content_data=pdf_content,
                mime_type=pdf_mime_type,
                file_type=BillingFileType.PDF,
                base=base,
            )

        await self._insert_missing_files(
            receipt_id=receipt_id, xml_key=xml_key, pdf_key=pdf_key
        )

        logger.info(
            "BrowserUse aplicado: receipt %s marcado como COMPLETED (xml=%s, pdf=%s).",
            receipt_id,
            xml_key,
            pdf_key,
        )

        await self._notify_invoice_ready(
            receipt_id=receipt_id,
            receipt_uuid=receipt_uuid,
            cfdi=cfdi_content,
        )

    async def _apply_failed(self, receipt_id: int, result: InvoiceResult) -> None:
        await self._billing_detail_repository.update_billing_status(
            receipt_id=receipt_id,
            billing_status=BillingStatus.FAILED.value,
            provider_session_id=result.session_id,
            billing_error_code=result.error_code,
            billing_error_message=result.error_message,
        )
        await self._invoice_quota_repository.release(receipt_id)
        logger.info(
            "BrowserUse fallido aplicado: receipt %s -> FAILED (%s: %s)",
            receipt_id,
            result.error_code,
            result.error_message,
        )

    async def _apply_timeout(self, receipt_id: int, session_id: str) -> None:
        await self._cancel_run_best_effort(session_id)
        await self._billing_detail_repository.update_billing_status(
            receipt_id=receipt_id,
            billing_status=BillingStatus.FAILED.value,
            provider_session_id=session_id,
            billing_error_code="BROWSER_RUN_TIMEOUT",
            billing_error_message=(
                "El run de BrowserUse excedió el tiempo máximo de "
                f"{self._run_timeout_seconds:.0f}s."
            ),
        )
        await self._invoice_quota_repository.release(receipt_id)
        logger.warning(
            "BrowserUse run %s (receipt %s) expiró tras %.0fs; marcado FAILED.",
            session_id,
            receipt_id,
            self._run_timeout_seconds,
        )

    async def _cancel_run_best_effort(self, session_id: str) -> None:
        """Libera el run/browser del proveedor; nunca bloquea el timeout."""
        try:
            await self._billing_provider.cancel_invoice(session_id)
        except BillingProviderError as exc:
            logger.warning(
                "No se pudo cancelar el run %s de BrowserUse: %s",
                session_id,
                exc,
            )
        except Exception as exc:  # noqa: BLE001 - el timeout debe continuar
            logger.error(
                "Error inesperado cancelando el run %s de BrowserUse: %s",
                session_id,
                exc,
                exc_info=True,
            )

    def _is_timed_out(self, detail: dict[str, Any]) -> bool:
        updated_at = detail.get("updated_at")
        if updated_at is None:
            return False
        if isinstance(updated_at, str):
            try:
                updated_at = datetime.fromisoformat(
                    updated_at.strip().replace("Z", "+00:00")
                )
            except ValueError:
                return False
        if not isinstance(updated_at, datetime):
            return False
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - updated_at).total_seconds()
        return age >= self._run_timeout_seconds

    # ------------------------------------------------------------------
    # Storage / files (duplicado del worker de FacturaGPT)
    # ------------------------------------------------------------------

    async def _store_invoice_file(
        self,
        content_data: bytes,
        mime_type: str,
        file_type: BillingFileType,
        base: str,
    ) -> str:
        key = f"{base}.{file_type.extension}"
        if "text/html" in mime_type:
            logger.error(
                "BrowserUse devolvió HTML en vez de %s (content_type=%s).",
                file_type.value,
                mime_type,
            )
            raise BillingProviderError(
                "El proveedor devolvió HTML en vez del archivo de factura."
            )
        await self._file_storage.upload(
            key=key, data=content_data, mime_type=mime_type
        )
        logger.info("Archivo %s del CFDI almacenado en key='%s'", file_type.value, key)
        return key

    async def _insert_missing_files(
        self,
        receipt_id: int,
        xml_key: str | None,
        pdf_key: str | None,
    ) -> None:
        if xml_key is None and pdf_key is None:
            return

        existing = await self._billing_file_repository.find_by_receipt_id(receipt_id)
        existing_types = {str(row.get("file_type")).upper() for row in existing}

        if xml_key and BillingFileType.XML.value not in existing_types:
            await self._billing_file_repository.insert(
                receipt_id=receipt_id,
                file_type=BillingFileType.XML.value,
                file_key=xml_key,
                mime_type=BillingFileType.XML.mime_type,
            )
        if pdf_key and BillingFileType.PDF.value not in existing_types:
            await self._billing_file_repository.insert(
                receipt_id=receipt_id,
                file_type=BillingFileType.PDF.value,
                file_key=pdf_key,
                mime_type=BillingFileType.PDF.mime_type,
            )

    async def _notify_invoice_ready(
        self,
        receipt_id: int,
        receipt_uuid: str,
        cfdi: CfdiDto | None,
    ) -> None:
        """Best-effort: un fallo de push no deshace el timbrado aplicado."""
        try:
            user_id = await self._receipt_repository.find_user_id_by_receipt_id(
                receipt_id=receipt_id
            )
            if user_id is None:
                return
            tokens = await self._push_token_repository.find_tokens_by_user_id(
                user_id=user_id
            )
            if not tokens or cfdi is None:
                return
            emisor = cfdi.emisor.nombre or "desconocido"
            merchant = f"{emisor[:10]}..." if len(emisor) > 10 else emisor
            message = PushNotification(
                title="Tu factura esta lista",
                body=f"Tu CFDI emitido por {merchant} ya está disponible",
                data={"type": "invoice", "receipt_uuid": receipt_uuid},
            )
            await self._push_notificator.send(
                notification=message, tokens=tokens
            )
        except Exception:  # noqa: BLE001 - best-effort
            logger.exception(
                "No se pudo enviar push notification para receipt %s "
                "(timbrado sigue aplicado).",
                receipt_id,
            )
