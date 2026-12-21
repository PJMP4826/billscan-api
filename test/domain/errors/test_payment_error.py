from src.domain.errors.payment_error import (
    PaymentWebhookPayloadInvalidError,
    PaymentWebhookProcessingFailedError,
    PaymentWebhookSignatureInvalidError,
)
from src.shared.errors.base_exception import (
    BadRequestError,
    BaseAppException,
)


def test_payment_webhook_signature_invalid_error_defaults():
    error = PaymentWebhookSignatureInvalidError()

    assert isinstance(error, BadRequestError)
    assert error.http_status == 400
    assert error.error_code == "PAYMENT_WEBHOOK_SIGNATURE_INVALID"
    assert error.to_http_dict()["error_code"] == (
        "PAYMENT_WEBHOOK_SIGNATURE_INVALID"
    )


def test_payment_webhook_payload_invalid_error_defaults():
    error = PaymentWebhookPayloadInvalidError()

    assert isinstance(error, BadRequestError)
    assert error.http_status == 400
    assert error.error_code == "PAYMENT_WEBHOOK_PAYLOAD_INVALID"
    assert error.to_http_dict()["error_code"] == (
        "PAYMENT_WEBHOOK_PAYLOAD_INVALID"
    )


def test_payment_webhook_processing_failed_error_defaults():
    error = PaymentWebhookProcessingFailedError()

    assert isinstance(error, BaseAppException)
    assert error.http_status == 500
    assert error.error_code == "PAYMENT_WEBHOOK_PROCESSING_FAILED"
    assert error.to_http_dict()["error_code"] == (
        "PAYMENT_WEBHOOK_PROCESSING_FAILED"
    )
