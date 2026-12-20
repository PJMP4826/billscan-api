from dataclasses import dataclass
from decimal import Decimal

_ALLOWED_CURRENCY = "mxn"


@dataclass(frozen=True)
class Price:
    """Precio de un plan pagado, expresado en centavos de MXN."""

    amount_centavos: int
    currency: str = _ALLOWED_CURRENCY

    def __post_init__(self) -> None:
        if isinstance(self.amount_centavos, bool) or not isinstance(
            self.amount_centavos, int
        ): # type: ignore
            raise ValueError(
                f"amount_centavos must be an integer, got {self.amount_centavos!r}."
            )
        if self.amount_centavos <= 0:
            raise ValueError(
                f"amount_centavos must be positive, got {self.amount_centavos}."
            )
        if not isinstance(self.currency, str): # type: ignore
            raise ValueError(f"currency must be a string, got {self.currency!r}.")

        normalized = self.currency.strip().lower()
        if normalized != _ALLOWED_CURRENCY:
            raise ValueError(
                f"Unsupported currency {self.currency!r}; only MXN is allowed."
            )
        object.__setattr__(self, "currency", normalized)

    @property
    def amount(self) -> Decimal:
        """Monto en pesos con dos decimales, listo para la API."""

        return (Decimal(self.amount_centavos) / Decimal(100)).quantize(
            Decimal("0.01")
        )
