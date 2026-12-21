from typing import Any, Dict, Optional

from src.shared.errors.base_exception import (
    BadRequestError,
    BaseAppException,
    ConflictError,
)


class PaymentReviewInProgressError(ConflictError):
    """Existe un pago en revisión manual y el checkout está bloqueado."""

    default_error_code = "PAYMENT_REVIEW_IN_PROGRESS"

    def __init__(
        self,
        message: str = (
            "Tu pago está en revisión. Te avisaremos cuando se confirme."
        ),
        *,
        error_code: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            message, error_code=error_code, details=details, **kwargs
        )


class PaymentProviderError(BaseAppException):
    """El proveedor de pagos falló de forma no recuperable."""

    default_error_code = "PAYMENT_PROVIDER_ERROR"

    def __init__(
        self,
        message: str = "No fue posible iniciar el pago con el proveedor.",
        *,
        error_code: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            message, error_code=error_code, details=details, **kwargs
        )


class PaymentPersistenceError(BaseAppException):
    """No se pudo persistir el pago."""

    default_error_code = "PAYMENT_PERSISTENCE_ERROR"

    def __init__(
        self,
        message: str = "No fue posible guardar la información del pago.",
        *,
        error_code: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            message, error_code=error_code, details=details, **kwargs
        )


class PaymentWebhookSignatureInvalidError(BadRequestError):
    """Firma del webhook de pagos inválida."""

    default_error_code = "PAYMENT_WEBHOOK_SIGNATURE_INVALID"

    def __init__(
        self,
        message: str = "Firma de webhook inválida.",
        *,
        error_code: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            message, error_code=error_code, details=details, **kwargs
        )


class PaymentWebhookPayloadInvalidError(BadRequestError):
    """Payload del webhook de pagos inválido."""

    default_error_code = "PAYMENT_WEBHOOK_PAYLOAD_INVALID"

    def __init__(
        self,
        message: str = "Payload de webhook inválido.",
        *,
        error_code: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            message, error_code=error_code, details=details, **kwargs
        )


class PaymentWebhookProcessingFailedError(BaseAppException):
    """Fallo transitorio al procesar un evento de webhook de pagos."""

    default_error_code = "PAYMENT_WEBHOOK_PROCESSING_FAILED"

    def __init__(
        self,
        message: str = "No fue posible procesar el evento del webhook.",
        *,
        error_code: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            message, error_code=error_code, details=details, **kwargs
        )
