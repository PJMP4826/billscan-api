from enum import Enum


class PaymentEnvironment(str, Enum):
    """Entorno del proveedor de pagos que originó un evento."""

    LIVE = "LIVE"
    TEST = "TEST"
