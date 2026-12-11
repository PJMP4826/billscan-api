"""
BrowserUse concrete implementation of BillingProviderPort.

Este adapter lanza el flujo de timbrado como un run del agente de Browser Use
Cloud. Browser Use no tiene webhooks, así que el adapter es de tipo
"submit rápido + polling":

- `submit_invoice` crea el workspace, sube el ticket y crea el run, y devuelve
  inmediatamente `PROCESSING` con el `run_id` como `session_id`.
- `get_invoice_status` consulta el estado del run sin bloquear.
- `get_invoice_files` resuelve las URLs firmadas del XML/PDF del workspace.

El loop de reconciliación (ver `app_lifecycle`) consume `get_invoice_status`
periódicamente y, al completarse, descarga y persiste la factura.
"""

import base64
import binascii
import mimetypes
import re
import uuid
from collections.abc import Callable
from typing import Any

import httpx

from src.application.commands.invoice_request_command import InvoiceRequestCommand
from src.application.dtos.invoice_files_dto import InvoiceFiles
from src.application.dtos.invoice_result_dto import InvoiceResult
from src.config.logger import logger
from src.domain.enums.billing_status import BillingStatus
from src.domain.ports.billing_provider import BillingProviderPort
from src.domain.ports.file_storage_port import FileStoragePort
from src.infrastructure.schemas.browser_use_schemas.browser_use_invoice_result import (
    ResultadoFacturacion,
)
from src.infrastructure.adapters.billing_providers.browser_use_prompt_builder import (
    build_invoice_task,
)
from src.shared.errors.billing_exceptions import BillingProviderError

_SAFE_CHARS = re.compile(r"[^A-Za-z0-9_-]+")

_PROCESSING_RUN_STATUSES = {"queued", "dispatching", "running"}
_TERMINAL_OK_STATUS = "completed"
_TERMINAL_FAILED_STATUSES = {"failed", "cancelled"}


def _safe_filename(value: str | None, fallback: str) -> str:
    """Normaliza el folio a caracteres seguros para una key de storage."""
    if not value:
        return fallback
    cleaned = _SAFE_CHARS.sub("_", value).strip("_")
    return cleaned if cleaned else fallback


def _str_or_none(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


class BrowserUseBillingAdapter(BillingProviderPort):
    """Implementación de BillingProviderPort sobre Browser Use Cloud (v4)."""

    def __init__(
        self,
        api_key: str,
        file_storage: FileStoragePort,
        model: str = "gpt-6-luna",
        max_cost_usd: float = 0.20,
        timeout_seconds: float = 600.0,
        proxy_country_code: str = "mx",
        keep_alive: int = 120,
        base_url: str | None = None,
        client_factory: Callable[[str], Any] | None = None,
    ) -> None:
        self._api_key = api_key
        self._file_storage = file_storage
        self._model = model
        self._max_cost_usd = max_cost_usd
        self._timeout_seconds = timeout_seconds
        self._proxy_country_code = proxy_country_code
        self._keep_alive = keep_alive
        self._base_url = base_url
        self._client_factory = client_factory

    @property
    def timeout_seconds(self) -> float:
        """Timeout máximo de un run; lo usa el reconciliador para expirar runs."""
        return self._timeout_seconds

    # ------------------------------------------------------------------
    # BillingProviderPort implementation
    # ------------------------------------------------------------------

    async def submit_invoice(self, request: InvoiceRequestCommand) -> InvoiceResult:
        task = build_invoice_task(request)
        ticket_bytes = self._decode_ticket(request.ticket_image_b64)
        mime_type, extension = self._detect_image_type(ticket_bytes)
        filename = f"ticket{extension}"

        try:
            client = self._create_client()
            async with client:
                workspace = await client.workspaces.create(
                    name=(
                        f"billscan-{_safe_filename(request.external_id, 'receipt')}"
                        f"-{uuid.uuid4().hex[:8]}"
                    )
                )
                uploaded = await self._upload_file(
                    client=client,
                    workspace_id=workspace.id,
                    filename=filename,
                    data=ticket_bytes,
                    mime_type=mime_type,
                )
                created = await client.runs.create(
                    task,
                    model=self._model,
                    max_cost_usd=self._max_cost_usd,
                    output_schema=ResultadoFacturacion.model_json_schema(),
                    workspace_id=workspace.id,
                    attached_file_ids=[uploaded.id],
                    browser_settings={"proxyCountryCode": self._proxy_country_code},
                    keep_alive=self._keep_alive,
                    metadata={"external_id": request.external_id},
                )
                # Submit rápido: no esperamos el run. El resultado final se
                # resuelve por polling vía get_invoice_status/get_invoice_files.
                return InvoiceResult(
                    session_id=_str_or_none(created.id),
                    external_id=request.external_id,
                    status=BillingStatus.PROCESSING,
                )
        except BillingProviderError:
            raise
        except Exception as exc:  # noqa: BLE001 - se traduce a error de dominio
            logger.error(
                "BrowserUse falló al iniciar la factura del receipt %s: %s",
                request.external_id,
                exc,
                exc_info=True,
            )
            raise BillingProviderError(
                f"BrowserUse falló al iniciar la factura: {exc}",
                error_code="BROWSER_USE_ERROR",
            ) from exc

    async def get_invoice_status(self, session_id: str) -> InvoiceResult:
        try:
            client = self._create_client()
            async with client:
                run = await client.runs.get(session_id)
        except BillingProviderError:
            raise
        except Exception as exc:  # noqa: BLE001 - se traduce a error de dominio
            logger.error(
                "BrowserUse no pudo consultar el run %s: %s",
                session_id,
                exc,
                exc_info=True,
            )
            raise BillingProviderError(
                f"BrowserUse no pudo consultar el run: {exc}",
                error_code="BROWSER_STATUS_ERROR",
            ) from exc

        status_value = getattr(run.status, "value", str(run.status))
        external_id = self._external_id_from_run(run)

        if status_value == _TERMINAL_OK_STATUS:
            return InvoiceResult(
                session_id=session_id,
                external_id=external_id,
                status=BillingStatus.COMPLETED,
            )
        if status_value in _TERMINAL_FAILED_STATUSES:
            message = (
                getattr(run, "error", None)
                or f"El run de BrowserUse terminó en estado {status_value}."
            )
            return InvoiceResult(
                session_id=session_id,
                external_id=external_id,
                status=BillingStatus.FAILED,
                error_code=(
                    "BROWSER_RUN_CANCELLED"
                    if status_value == "cancelled"
                    else "BROWSER_RUN_FAILED"
                ),
                error_message=str(message)[:500],
            )

        return InvoiceResult(
            session_id=session_id,
            external_id=external_id,
            status=BillingStatus.PROCESSING,
        )

    async def get_invoice_files(self, session_id: str) -> InvoiceResult | InvoiceFiles:
        try:
            client = self._create_client()
            async with client:
                run = await client.runs.get(session_id)
                status_value = getattr(run.status, "value", str(run.status))
                if status_value != _TERMINAL_OK_STATUS:
                    return InvoiceResult(
                        session_id=session_id,
                        external_id=self._external_id_from_run(run),
                        status=(
                            BillingStatus.FAILED
                            if status_value in _TERMINAL_FAILED_STATUSES
                            else BillingStatus.PROCESSING
                        ),
                    )

                output = getattr(run, "output", None)
                if output is None:
                    logger.error(
                        "El run %s de BrowserUse terminó sin salida estructurada.",
                        session_id,
                    )
                    return InvoiceFiles()

                try:
                    result = ResultadoFacturacion.model_validate(output)
                except Exception as exc:  # noqa: BLE001 - salida inválida
                    logger.error(
                        "Salida estructurada inválida de BrowserUse para %s: %s",
                        session_id,
                        exc,
                    )
                    return InvoiceFiles()

                workspace_id = getattr(run, "workspace_id", None)
                if not workspace_id:
                    return InvoiceFiles()

                files = await self._list_workspace_files(
                    client, workspace_id, prefix="outputs/"
                )
                xml_file = self._resolve_file(files, result.archivo_xml, ".xml")
                pdf_file = self._resolve_file(files, result.archivo_pdf, ".pdf")
                if xml_file is None or pdf_file is None:
                    all_files = await self._list_workspace_files(client, workspace_id)
                    if xml_file is None:
                        xml_file = self._resolve_file(
                            all_files, result.archivo_xml, ".xml"
                        )
                    if pdf_file is None:
                        pdf_file = self._resolve_file(
                            all_files, result.archivo_pdf, ".pdf"
                        )

                return InvoiceFiles(
                    xml_url=getattr(xml_file, "url", None) if xml_file else None,
                    pdf_url=getattr(pdf_file, "url", None) if pdf_file else None,
                )
        except BillingProviderError:
            raise
        except Exception as exc:  # noqa: BLE001 - se traduce a error de dominio
            logger.error(
                "BrowserUse no pudo resolver los archivos del run %s: %s",
                session_id,
                exc,
                exc_info=True,
            )
            raise BillingProviderError(
                f"BrowserUse no pudo resolver los archivos: {exc}",
                error_code="BROWSER_FILES_ERROR",
            ) from exc

    async def download_invoice_file(self, url: str) -> tuple[bytes, str]:
        try:
            async with httpx.AsyncClient(
                timeout=60.0, follow_redirects=True
            ) as http:
                response = await http.get(url)
                response.raise_for_status()
                data = response.content
        except Exception as exc:  # noqa: BLE001 - se traduce a error de dominio
            logger.error(
                "No se pudo descargar el archivo de factura desde %s: %s",
                url,
                exc,
                exc_info=True,
            )
            raise BillingProviderError(
                f"No se pudo descargar el archivo de factura: {url}",
                error_code="INVOICE_FILE_DOWNLOAD_ERROR",
            ) from exc

        content_type = response.headers.get(
            "Content-Type", "application/octet-stream"
        )
        return data, content_type

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _create_client(self) -> Any:
        if self._client_factory is not None:
            return self._client_factory(self._api_key)
        if not self._api_key:
            raise BillingProviderError(
                "Falta configurar BROWSER_USE_API_KEY para usar Browser Use.",
                error_code="BILLING_AUTH_ERROR",
            )
        from browser_use_sdk.v4 import AsyncBrowserUse

        return AsyncBrowserUse(api_key=self._api_key, base_url=self._base_url)

    @staticmethod
    def _external_id_from_run(run: Any) -> str | None:
        metadata = getattr(run, "metadata", None)
        if isinstance(metadata, dict):
            return _str_or_none(metadata.get("external_id"))
        return None

    async def _upload_file(
        self,
        client: Any,
        workspace_id: str,
        filename: str,
        data: bytes,
        mime_type: str,
    ) -> Any:
        from browser_use_sdk.v4 import WorkspaceFileUploadItem

        items = [
            WorkspaceFileUploadItem(
                name=filename,
                contentType=mime_type,
                size=len(data),
            )
        ]
        presign = await client.workspaces.upload_files(workspace_id, items)
        if not presign.files:
            raise BillingProviderError(
                "BrowserUse no devolvió una URL de carga para el ticket.",
                error_code="BROWSER_UPLOAD_ERROR",
            )
        uploaded = presign.files[0]
        async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as http:
            response = await http.put(
                uploaded.upload_url,
                content=data,
                headers={"Content-Type": mime_type},
            )
            response.raise_for_status()
        return uploaded

    @staticmethod
    async def _list_workspace_files(
        client: Any, workspace_id: str, prefix: str | None = None
    ) -> list[Any]:
        try:
            listing = await client.workspaces.files(
                workspace_id,
                prefix=prefix,
                include_urls=True,
            )
        except Exception as exc:  # noqa: BLE001 - se intenta el fallback
            logger.warning(
                "No se pudieron listar los archivos del workspace %s: %s",
                workspace_id,
                exc,
            )
            return []
        return list(getattr(listing, "files", None) or [])

    @staticmethod
    def _resolve_file(
        files: list[Any], reported_path: str | None, suffix: str
    ) -> Any | None:
        if reported_path:
            target = reported_path.strip()
            relative_target = target.removeprefix("./")
            for file_info in files:
                path = str(getattr(file_info, "path", "") or "")
                if (
                    path == target
                    or path.removeprefix("./") == relative_target
                    or path.endswith(relative_target)
                ) and getattr(file_info, "url", None):
                    return file_info
        for file_info in files:
            path = str(getattr(file_info, "path", "") or "").lower()
            if path.endswith(suffix) and getattr(file_info, "url", None):
                return file_info
        return None

    @staticmethod
    def _decode_ticket(ticket_image_b64: str) -> bytes:
        try:
            data = base64.b64decode(ticket_image_b64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise BillingProviderError(
                "ticket_image_b64 no es un base64 válido.",
                error_code="BILLING_INVALID_TICKET_IMAGE",
            ) from exc
        if not data:
            raise BillingProviderError(
                "ticket_image_b64 está vacío.",
                error_code="BILLING_INVALID_TICKET_IMAGE",
            )
        return data

    @staticmethod
    def _detect_image_type(data: bytes) -> tuple[str, str]:
        try:
            import puremagic

            mime_type = puremagic.from_string(data, mime=True)
            if mime_type:
                extension = mimetypes.guess_extension(mime_type) or ".jpg"
                return mime_type, extension
        except Exception:  # noqa: BLE001 - fallback a JPEG
            pass
        return "image/jpeg", ".jpg"
