import json
import base64
import hashlib
import hmac

from src.config.logger import logger

from src.application.dtos.invoice_result_dto import InvoiceResult
from src.application.dtos.invoice_files_dto import InvoiceFiles
from src.application.dtos.cfdi_summary_dto import CfdiSummary
from src.application.dtos.delivery_method_dto import DeliveryMethod
from src.domain.enums.billing_failure_reason import BillingFailureReason
from src.domain.enums.billing_status import BillingStatus

from src.domain.ports.billing_webhook_handler_port import BillingWebhookHandlerPort
from src.shared.errors.billing_exceptions import BillingWebhookParseError
from src.infrastructure.schemas.factura_gpt_schemas.facturagpt_webhook_event import (
    FacturaGPTWebhookEvent,
)
from src.domain.enums.billing_webhook_event_type import BillingWebHookEventType


# `reason_code` de FacturaGPT que representan un rechazo de negocio y deben
# mostrarse al usuario. Los códigos que no estén aquí se guardan tal cual y el
# dominio los oculta (no son miembros de BillingFailureReason).
_FACTURAGPT_FAILURE_REASONS: dict[str, BillingFailureReason] = {
    "INVALID_RFC": BillingFailureReason.DATA_MISMATCH,
}


class FacturaGPTWebhookHandler(BillingWebhookHandlerPort):
    """
    Verifies and parses FacturaGPT webhook deliveries.

    webhook_secret: The whsec_... value from the FacturaGPT Dashboard.
    """

    def __init__(self, webhook_secret: str) -> None:
        raw: str = webhook_secret.replace("whsec_", "")
        self._raw_key: bytes = base64.urlsafe_b64decode(raw + "==")

    def verify_signature(self, headers: dict[str, str], raw_body: bytes) -> bool:
        """
        Recomputes the expected HMAC-SHA256 signature and compares it
        against the x-facturagpt-signature header using a constant-time
        comparison to prevent timing attacks.

        Returns False instead of raising — signature failure is a business
        decision for the caller (log, discard, alert), not an exception.
        """
        timestamp: str = headers.get("x-facturagpt-timestamp", "")
        signature: str = headers.get("x-facturagpt-signature", "")

        if not timestamp or not signature:
            return False

        msg: bytes = f"{timestamp}.".encode() + raw_body
        expected: str = "v1=" + hmac.new(self._raw_key, msg, hashlib.sha256).hexdigest()

        return hmac.compare_digest(expected, signature)

    def parse_event(
        self, raw_body: dict[str, str | bool | dict[str, str]]
    ) -> InvoiceResult:
        """
        Parses the raw webhook body into a domain InvoiceResult.

        Handles both factura.completed and factura.failed event types.
        Unknown event types return a PROCESSING status — safe default.
        """
        try:
            event = FacturaGPTWebhookEvent.model_validate(raw_body)
        except Exception as exc:
            raise BillingWebhookParseError(
                f"Could not parse FacturaGPT webhook payload: {exc}"
            ) from exc

        return self.map_event_to_result(event)

    def map_event_to_result(self, event: FacturaGPTWebhookEvent) -> InvoiceResult:
        try:
            status: BillingStatus = BillingStatus(event.status.upper())
        except Exception as e:
            raise ValueError(e)

        files: InvoiceFiles | None = None
        cfdi: CfdiSummary | None = None
        delivery_method: DeliveryMethod | None = None
        error_code: str | None = None
        error_msg: str | None = None

        web_hook_result_event: BillingWebHookEventType | None = event.event

        match web_hook_result_event:
            case BillingWebHookEventType.COMPLETED:
                if event.files:
                    files = InvoiceFiles(
                        xml_url=event.files.xml_url,
                        pdf_url=event.files.pdf_url,
                    )
                if event.cfdi_summary:
                    s = event.cfdi_summary
                    cfdi = CfdiSummary(
                        folio_fiscal=s.folio_fiscal,
                        emisor_rfc=s.emisor_rfc,
                        receptor_rfc=s.receptor_rfc,
                        amount=s.amount,
                        net_amount=s.net_amount,
                        tax_amount=s.tax_amount,
                        currency=s.currency,
                        fecha_timbrado=s.fecha_timbrado,
                    )
                if event.delivery:
                    dm = event.delivery
                    delivery_method = DeliveryMethod(
                        method=dm.method,
                        files_available=dm.files_available,
                        email_recipient=dm.email_recipient,
                        message=dm.message,
                    )
            case BillingWebHookEventType.FAILED:
                error_code = self._map_failure_reason(event.reason_code)
                error_msg = event.reason_message
            case BillingWebHookEventType.BATCH_COMPLETE:
                logger.warning(
                    "Webhook FacturaGPT recibido con evento batch.completed; no hay mapeo de dominio definido aún"
                )
                logger.debug(
                    "Evento recibido: %s", json.dumps(event.model_dump(), indent=5)
                )
                pass
            case _:
                pass

        return InvoiceResult(
            session_id=event.session_id,
            external_id=event.external_id,
            status=status,
            event=web_hook_result_event,
            version=event.version,
            idempotency_key=event.idempotency_key,
            completed_at=event.completed_at,
            processing_time_seconds=event.processing_time_seconds,
            delivery_method=delivery_method,
            files=files,
            cfdi_summary=cfdi,
            error_code=error_code,
            error_message=error_msg,
        )

    @staticmethod
    def _map_failure_reason(raw_code: str | None) -> str | None:
        """Traduce un `reason_code` de FacturaGPT a un motivo de negocio.

        Los códigos desconocidos se conservan crudos para no exponer por
        accidente mensajes de infraestructura al usuario; el dominio los
        filtra porque no pertenecen a `BillingFailureReason`.
        """
        if not raw_code:
            logger.info(
                "Webhook FacturaGPT FAILED sin reason_code; mensaje no mostrable."
            )
            return None

        reason = _FACTURAGPT_FAILURE_REASONS.get(
            raw_code.strip().upper()
        ) or BillingFailureReason.from_code(raw_code)
        if reason is None:
            logger.info(
                "reason_code de FacturaGPT sin mapeo de negocio (%s); "
                "no se expondrá al usuario.",
                raw_code,
            )
            return raw_code
        return reason.value
