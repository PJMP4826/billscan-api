from enum import Enum


class SubscriptionStatus(str, Enum):
    """Estado de la suscripción de un usuario.

    `REVIEW` no es un estado de suscripción: es un estado de pago y no cambia
    el estado de la suscripción.
    """

    ACTIVE = "ACTIVE"
    EXPIRED = "EXPIRED"
