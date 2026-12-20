from enum import Enum


class PaymentEventOutcome(str, Enum):
    """Resultado del procesamiento de un evento de pago."""

    RECEIVED = "RECEIVED"
    PROCESSED = "PROCESSED"
    IGNORED = "IGNORED"
    FAILED = "FAILED"
