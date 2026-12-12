from dataclasses import dataclass, asdict
from decimal import Decimal
from typing import Any
from src.domain.value_objects.merchant_data import MerchantData
from src.domain.value_objects.transaction_metadata import TransactionMetadata
from src.domain.value_objects.line_item import LineItem
from src.domain.value_objects.totals_and_taxes import TotalsAndTaxes
from src.domain.value_objects.payment_info import PaymentInfo
from src.domain.value_objects.billing_data import BillingData

# Tolerancia de redondeo para los chequeos blandos de conciliación.
_RECONCILIATION_TOLERANCE = Decimal("0.02")


@dataclass
class Receipt:
    """Entidad raíz del dominio que representa un ticket/recibo.

    A diferencia de los value objects (inmutables), Receipt tiene identidad
    propia (receipt_id) y puede mutar su estado a lo largo del ciclo de vida.
    """

    receipt_uuid: str  # UUID generado por la app, identidad de dominio (NO es el BIGSERIAL id de la tabla)
    merchant: MerchantData
    transaction: TransactionMetadata
    items: list[LineItem]
    totals: TotalsAndTaxes
    payment: PaymentInfo
    billing: BillingData | None = None
    context_notes: str | None = None
    extra_metadata: dict[str, str] | None = None

    def __post_init__(self) -> None:
        if not self.receipt_uuid or not self.receipt_uuid.strip():
            raise ValueError("receipt_uuid must not be empty.")
        if not self.items:
            raise ValueError("A receipt must have at least one item.")
        if self.totals.total <= Decimal("0.00"):
            raise ValueError(
                f"Receipt total must be > 0, got {self.totals.total}. "
                f"The AI likely failed to extract the total correctly. "
                f"Even if some items are free (2x1, promociones, cupones), "
                f"the receipt total should never be zero."
            )
        paid_items_sum = sum(
            (i.total_price for i in self.items if i.total_price > Decimal("0.00")),
            Decimal("0.00"),
        )
        if paid_items_sum <= Decimal("0.00"):
            raise ValueError(
                f"All items have total_price = 0 (sum={paid_items_sum}). "
                f"At least one item must have a non-zero price. "
                f"The AI likely failed to extract item prices correctly. "
                f"Check unit_price and total_price for each item on the receipt."
            )

    def add_item(self, item: LineItem) -> None:
        """Agrega un artículo al recibo."""
        self.items.append(item)

    def total_items(self) -> int:
        return len(self.items)

    def subtotal_from_items(self) -> Decimal:
        """Calcula el subtotal a partir del total_price de cada ítem."""
        return sum((i.total_price for i in self.items), Decimal("0.00"))

    def reconciliation_warnings(self) -> list[str]:
        """Chequeos BLANDOS: no lanzan excepción.

        Dependen de convenciones que varían por comercio (total de línea bruto o
        neto, subtotal antes o después de descuentos...). Úsalos para marcar un
        ticket como `needs_review`, no para rechazarlo ni gastar otro intento de OCR.
        """
        tol = _RECONCILIATION_TOLERANCE
        warnings: list[str] = []

        subtotal = self.totals.subtotal
        if subtotal is not None:
            diff = self.subtotal_from_items() - subtotal
            if abs(diff) > tol:
                warnings.append(
                    f"Sum of line totals ({self.subtotal_from_items()}) differs from "
                    f"printed subtotal ({subtotal}) by {diff}."
                )

        line_discounts = sum(
            ((i.discount or Decimal("0.00")) for i in self.items), Decimal("0.00")
        )
        total_discount = self.totals.total_discount or Decimal("0.00")
        if line_discounts > total_discount + tol:
            warnings.append(
                f"Line discounts ({line_discounts}) exceed total_discount ({total_discount})."
            )

        for item in self.items:
            gap = item.price_discrepancy()
            if gap is not None and gap > tol:
                warnings.append(
                    f"'{item.description}': quantity x unit_price differs from total_price by {gap}."
                )
        return warnings

    def to_dict(self) -> dict[str, Any]:
        """Convierte la entidad y sus value objects anidados a un dict plano."""
        return asdict(self)  # type: ignore
