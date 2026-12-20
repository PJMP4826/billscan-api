from dataclasses import dataclass


@dataclass(frozen=True)
class LimitValue:
    """Cantidad máxima de facturas asociada a un plan.

    Para el plan gratuito es el límite vitalicio; para los planes pagados es
    el límite por periodo de suscripción. La periodicidad vive en `Plan`, no
    aquí, para no duplicar la regla.
    """

    max_invoices: int

    def __post_init__(self) -> None:
        if isinstance(self.max_invoices, bool) or not isinstance(
            self.max_invoices, int
        ): # type: ignore
            raise ValueError(
                f"max_invoices must be an integer, got {self.max_invoices!r}."
            )
        if self.max_invoices <= 0:
            raise ValueError(
                f"max_invoices must be positive, got {self.max_invoices}."
            )
