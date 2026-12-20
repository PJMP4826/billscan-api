from enum import Enum


class PlanPeriodicity(str, Enum):
    """Periodicidad del plan.

    `LIFETIME` aplica al plan gratuito (límite vitalicio). `MONTHLY` aplica a
    los planes pagados (límite por periodo de suscripción).
    """

    LIFETIME = "LIFETIME"
    MONTHLY = "MONTHLY"
