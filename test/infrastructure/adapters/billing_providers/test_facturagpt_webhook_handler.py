import base64

from src.domain.enums.billing_failure_reason import BillingFailureReason
from src.infrastructure.adapters.billing_providers.facturagpt_webhook_handler import (
    FacturaGPTWebhookHandler,
)
from src.infrastructure.schemas.factura_gpt_schemas.facturagpt_webhook_event import (
    FacturaGPTWebhookEvent,
)


def _handler() -> FacturaGPTWebhookHandler:
    secret = "whsec_" + base64.urlsafe_b64encode(b"x" * 16).decode().rstrip("=")
    return FacturaGPTWebhookHandler(secret)


def _failed_event(reason_code: str | None) -> FacturaGPTWebhookEvent:
    return FacturaGPTWebhookEvent(
        event="factura.failed",
        version="1",
        idempotency_key="evt-1",
        session_id="session-1",
        external_id="receipt-uuid-1",
        status="FAILED",
        reason_code=reason_code,
        reason_message="RFC inválido",
    )


def test_maps_known_reason_code_to_domain_reason():
    result = _handler().map_event_to_result(_failed_event("INVALID_RFC"))

    assert result.error_code == BillingFailureReason.DATA_MISMATCH.value
    assert result.error_message == "RFC inválido"


def test_keeps_unknown_reason_code_raw_so_domain_hides_it():
    result = _handler().map_event_to_result(_failed_event("SOMETHING_ELSE"))

    assert result.error_code == "SOMETHING_ELSE"
    assert BillingFailureReason.from_code(result.error_code) is None


def test_missing_reason_code_stays_none():
    result = _handler().map_event_to_result(_failed_event(None))

    assert result.error_code is None
