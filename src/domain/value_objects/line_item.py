from dataclasses import dataclass
from decimal import Decimal
from typing import Optional


@dataclass(frozen=True)
class LineItem:
    """`total_price` es el importe de la línea TAL COMO SE IMPRIME (normalmente con
    impuestos incluidos y antes del descuento que el ticket imprime en un renglón
    aparte). El monto neto es `net_price`."""

    quantity: float
    description: str
    sku: Optional[str] = None
    unit_price: Optional[Decimal] = None
    total_price: Decimal = Decimal("0.00")
    discount: Optional[Decimal] = Decimal("0.00")
    item_metadata: dict[str, str] | None = None
    tax_group_code: Optional[str] = (
        None  # letra impresa al final de la línea: "A", "B", "H"
    )

    def __post_init__(self) -> None:
        if self.quantity <= 0:
            raise ValueError(f"Quantity must be positive, got {self.quantity}.")
        if not self.description or not self.description.strip():
            raise ValueError("Line item description must not be empty.")
        if self.unit_price is not None and self.unit_price < Decimal("0.00"):
            raise ValueError(f"unit_price must be >= 0, got {self.unit_price}.")
        if self.total_price < Decimal("0.00"):
            raise ValueError(f"total_price must be >= 0, got {self.total_price}.")
        if self.discount is not None and self.discount < Decimal("0.00"):
            raise ValueError(f"discount must be >= 0, got {self.discount}.")
        if self.total_price < (self.discount or Decimal("0.00")):
            raise ValueError(
                f"total_price ({self.total_price}) is less than discount ({self.discount})."
            )

    @property
    def net_price(self) -> Decimal:
        return self.total_price - (self.discount or Decimal("0.00"))

    def price_discrepancy(self) -> Optional[Decimal]:
        """Distancia entre cantidad x precio unitario y el total de la línea.

        Es una comprobación BLANDA (ver Receipt.reconciliation_warnings): acepta
        tickets que imprimen el total bruto o ya neto del descuento, y usa
        Decimal(str(quantity)) porque quantity es float (0.185 kg)."""
        if self.unit_price is None:
            return None
        expected = Decimal(str(self.quantity)) * self.unit_price
        discount = self.discount or Decimal("0.00")
        return min(
            abs(expected - self.total_price),  # total impreso bruto
            abs(expected - discount - self.total_price),  # total impreso ya neto
        )
