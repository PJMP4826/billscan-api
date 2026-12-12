from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Optional

from src.domain.value_objects.tax_detail import TaxDetail

_CENT = Decimal("0.01")


class TaxTreatment(str, Enum):
    """Cómo se relacionan los impuestos impresos con el total del ticket."""

    INCLUDED = (
        "included"  # total = subtotal - descuento (los precios ya traen impuestos)
    )
    ADDED = "added"  # total = subtotal - descuento + impuestos
    UNKNOWN = (
        "unknown"  # sin subtotal o sin impuestos con monto > 0: no se puede decidir
    )


@dataclass(frozen=True)
class TotalsAndTaxes:
    subtotal: Optional[Decimal] = None
    total_discount: Optional[Decimal] = Decimal("0.00")
    taxes: list[TaxDetail] = field(default_factory=list)  # type: ignore
    total: Decimal = Decimal("0.00")
    amount_paid: Decimal = Decimal("0.00")
    change: Decimal | None = None

    def __post_init__(self) -> None:
        if self.subtotal is not None and self.subtotal < Decimal("0.00"):
            raise ValueError(f"subtotal must be >= 0, got {self.subtotal}.")
        if self.total_discount is not None and self.total_discount < Decimal("0.00"):
            raise ValueError(f"total_discount must be >= 0, got {self.total_discount}.")
        if self.total <= Decimal("0.00"):
            raise ValueError(
                f"total must be > 0 (a real receipt cannot have a zero total), got {self.total}."
            )
        if self.amount_paid <= Decimal("0.00"):
            raise ValueError(
                f"amount_paid must be > 0 (a real receipt cannot have zero amount paid), got {self.amount_paid}."
            )

        self._check_total_consistency()

        if self.change is not None:
            if self.change < Decimal("0.00"):
                raise ValueError(f"change must be >= 0, got {self.change}.")

            expected_change = self.amount_paid - self.total
            if expected_change < Decimal("0.00"):
                raise ValueError(
                    f"Insufficient payment: amount_paid ({self.amount_paid}) < total ({self.total})."
                )
            if abs(self.change - expected_change) > _CENT:
                raise ValueError(
                    f"Change ({self.change}) is inconsistent with "
                    f"Amount paid ({self.amount_paid}) - total ({self.total}) = {expected_change}."
                )

    # ── impuestos ────────────────────────────────────────────────────────────
    @property
    def taxes_sum(self) -> Decimal:
        return sum((t.amount for t in self.taxes), Decimal("0.00"))

    def _net_of_discount(self) -> Optional[Decimal]:
        if self.subtotal is None:
            return None
        return self.subtotal - (self.total_discount or Decimal("0.00"))

    def _matches_included(self, net: Decimal) -> bool:
        # Precios con impuestos incluidos: el desglose es informativo, NO se suma.
        return abs(self.total - net) <= _CENT

    def _matches_added(self, net: Decimal) -> bool:
        # Impuestos sumados al subtotal. Cada renglón impreso se redondea por
        # separado, así que se permite 1 centavo de deriva por renglón.
        tolerance = _CENT * max(1, len(self.taxes))
        return abs(self.total - (net + self.taxes_sum)) <= tolerance

    @property
    def tax_treatment(self) -> TaxTreatment:
        net = self._net_of_discount()
        if net is None or self.taxes_sum == Decimal("0.00"):
            return TaxTreatment.UNKNOWN
        if self._matches_included(net):
            return TaxTreatment.INCLUDED
        if self._matches_added(net):
            return TaxTreatment.ADDED
        return TaxTreatment.UNKNOWN

    def _check_total_consistency(self) -> None:
        """El total debe cuadrar con UNA de las dos formas en que los tickets
        mexicanos relacionan subtotal e impuestos (no con una sola)."""
        net = self._net_of_discount()
        if net is None:
            return

        included = self._matches_included(net)
        added = self._matches_added(net)
        if not (included or added):
            raise ValueError(
                f"Total ({self.total}) matches neither tax-INCLUDED prices "
                f"(subtotal - discount = {net}) nor tax-ADDED prices "
                f"(subtotal - discount + taxes = {net + self.taxes_sum}). "
                f"Likely causes: a taxable base captured as a tax amount, the same "
                f"discount counted more than once, or subtotal/total misread."
            )
        if included and self.taxes_sum > self.total:
            raise ValueError(
                f"Taxes ({self.taxes_sum}) cannot exceed the total ({self.total}) "
                f"when prices already include taxes."
            )
