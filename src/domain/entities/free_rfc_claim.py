from dataclasses import dataclass
from datetime import datetime


def _require_aware(value: datetime, field_name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware.")


@dataclass(frozen=True)
class FreeRfcClaim:
    """Reclamación anti-abuso de un RFC por un usuario gratuito.

    Se crea al reservar la primera factura gratuita y persiste si el usuario
    elimina la cuenta o pasa a un plan pagado. El `rfc_hash` es un fingerprint
    HMAC-SHA256 de 64 caracteres; nunca se guarda el RFC en claro.
    """

    rfc_hash: str
    user_id: str | None = None
    first_receipt_id: int | None = None
    created_at: datetime | None = None
    id: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.rfc_hash, str) or len(self.rfc_hash) != 64: # type: ignore
            raise ValueError("rfc_hash must be a 64-character hash.")
        if self.user_id is not None and (
            not isinstance(self.user_id, str) or not self.user_id.strip() # type: ignore
        ):
            raise ValueError("user_id must not be empty when provided.")
        if self.first_receipt_id is not None and self.first_receipt_id <= 0:
            raise ValueError("first_receipt_id must be positive when provided.")
        if self.created_at is not None:
            _require_aware(self.created_at, "created_at")
