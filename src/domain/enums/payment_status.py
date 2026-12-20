from enum import Enum


class PaymentStatus(str, Enum):
    """Estado de un intento de pago."""

    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELED = "CANCELED"
    REVIEW = "REVIEW"

    @property
    def is_in_progress(self) -> bool:
        return self in (PaymentStatus.PENDING, PaymentStatus.PROCESSING)

    @property
    def is_terminal(self) -> bool:
        """Estados que no pueden retroceder.

        `FAILED` no es terminal porque un evento más reciente del mismo
        pago puede confirmarlo como `SUCCEEDED`. `REVIEW` es terminal
        en el MVP: su resolución se gestiona fuera de la API.
        """

        return self in (
            PaymentStatus.SUCCEEDED,
            PaymentStatus.CANCELED,
            PaymentStatus.REVIEW,
        )
