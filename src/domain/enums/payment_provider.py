from enum import Enum


class PaymentProvider(str, Enum):
    """Proveedor que procesa el checkout y reporta eventos de pago.

    El valor es el identificador estable que se persiste en pagos y eventos.
    """

    STRIPE = "stripe"
    GOOGLE_PLAY_BILLING = "google_play_billing"
