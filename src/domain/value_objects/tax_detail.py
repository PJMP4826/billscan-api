from dataclasses import dataclass
from decimal import Decimal
from typing import Optional


@dataclass(frozen=True)
class TaxDetail:
    """Un renglón del desglose de impuestos impreso en el ticket.

    `amount` es SIEMPRE impuesto realmente cobrado. Algunos tickets imprimen la
    BASE gravable en los renglones a tasa 0% (ej. 'IVA 0% A = 51.62'): esa cifra
    va en `taxable_base`, nunca en `amount`.
    """

    name: str
    rate: Optional[Decimal] = None
    amount: Decimal = Decimal("0.00")
    taxable_base: Optional[Decimal] = None
    tax_group_code: Optional[str] = (
        None  # letra/clave impresa en el ticket: "A", "B", "H"
    )

    def __post_init__(self) -> None:
        if not self.name or not self.name.strip():
            raise ValueError("Tax name must not be empty.")
        if self.rate is not None:
            if self.rate < Decimal("0"):
                raise ValueError(f"Tax rate must be >= 0, got {self.rate}.")
            if self.rate > Decimal("100"):
                raise ValueError(f"Tax rate must be <= 100, got {self.rate}.")
        if self.amount < Decimal("0.00"):
            raise ValueError(f"Tax amount must be >= 0, got {self.amount}.")
        if self.taxable_base is not None and self.taxable_base < Decimal("0.00"):
            raise ValueError(f"taxable_base must be >= 0, got {self.taxable_base}.")
        # Invariante REAL: tasa 0% => impuesto 0. Si llega amount > 0 con tasa 0,
        # lo impreso es la base gravable, no el impuesto.
        if self.rate == Decimal("0") and self.amount != Decimal("0.00"):
            raise ValueError(
                f"A 0% tax cannot have amount={self.amount}. The printed figure is "
                f"almost certainly the taxable BASE of the 0% lines: put it in "
                f"taxable_base and set amount=0."
            )
