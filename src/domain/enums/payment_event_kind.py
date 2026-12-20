from enum import Enum


class PaymentEventKind(str, Enum):
    """Significado de negocio de un evento de pago, independiente del proveedor."""

    PAYMENT_SUCCEEDED = "PAYMENT_SUCCEEDED"
    PAYMENT_FAILED = "PAYMENT_FAILED"
    PAYMENT_CANCELED = "PAYMENT_CANCELED"
    PAYMENT_REVIEW = "PAYMENT_REVIEW"
    UNKNOWN = "UNKNOWN"
