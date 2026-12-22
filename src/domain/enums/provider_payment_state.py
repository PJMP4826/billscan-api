from enum import Enum


class ProviderPaymentState(str, Enum):
    """Estado normalizado de un pago consultado en el proveedor."""

    SUCCEEDED = "SUCCEEDED"
    CANCELED = "CANCELED"
    IN_PROGRESS = "IN_PROGRESS"
