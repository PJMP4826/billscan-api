from dataclasses import dataclass

from src.domain.enums.billing_failure_reason import BillingFailureReason
from src.domain.enums.billing_status import BillingStatus
from src.shared.errors.base_exception import BaseAppException


@dataclass(frozen=True)
class BillingFailure:
    """Código y mensaje normalizados de un fallo de facturación."""

    code: str
    message: str

    @classmethod
    def from_exception(cls, exc: Exception) -> "BillingFailure":
        if isinstance(exc, BaseAppException):
            return cls(code=exc.error_code, message=exc.get_message())
        return cls(code=BaseAppException.default_error_code, message=str(exc))

    @staticmethod
    def is_user_facing(
        billing_status: str | BillingStatus | None,
        error_code: str | None,
    ) -> bool:
        """Regla de dominio: el mensaje se muestra sólo si el timbrado falló
        por un motivo de negocio (no por un error de infraestructura).

        Se compara el status como string porque `receipt_billing_details`
        puede contener estados fuera de `BillingStatus` (p. ej. el default
        ``NOT_REQUESTED`` del esquema).
        """
        status = (
            billing_status.value
            if isinstance(billing_status, BillingStatus)
            else billing_status
        )
        return (
            str(status) == BillingStatus.FAILED.value
            and BillingFailureReason.from_code(error_code) is not None
        )
