from pydantic import BaseModel, Field, field_validator
from decimal import Decimal
from typing import Any, Optional
from src.infrastructure.shared.clean_decimal import clean_decimal
from src.infrastructure.shared.clean_discount import clean_discount
from src.infrastructure.schemas.tax_detail import TaxDetail


class TotalsAndTaxes(BaseModel):
    subtotal: Optional[Decimal] = Field(
        None,
        description=(
            "Cifra impresa junto a 'Subtotal', 'Importe' o 'Suma'. Cópiala tal cual: no la "
            "recalcules ni le sumes o restes impuestos o descuentos, y no asumas si incluye "
            "impuestos (eso se determina después). Null si el ticket no imprime subtotal."
        ),
    )
    total_discount: Optional[Decimal] = Field(
        Decimal("0.00"),
        description=(
            "Descuento total del ticket, en pesos, POSITIVO (sin signo menos). "
            "En México: 'Descuento total:', 'Promociones:', 'Ahorro:', 'Total Dto.', 'OFERTAS'."
            "El mismo descuento puede imprimirse varias veces (en la línea del producto, en un resumen, en un mensaje "
            "de ahorro como 'USTED AHORRÓ $X'): es el mismo monto, captúralo UNA vez y nunca sumes "
            "las repeticiones. Si hay descuentos por línea y uno total, usa el total impreso. "
            "Sin descuentos: 0."
        ),
    )
    taxes: list[TaxDetail] = Field(  # type: ignore
        default_factory=list,
        description=(
            "Desglose de impuestos impreso (normalmente cerca del total): una entrada por renglón. "
            "Cópialo tal cual; no calcules impuestos ni los deduzcas de las tasas. "
            "Si el ticket no imprime desglose, lista vacía."
        ),
    )
    total: Decimal = Field(
        ...,
        description=(
            "Monto final cobrado ('Total', 'Total a pagar', 'Importe total', 'Gran total', etc): "
            "normalmente el número más grande y destacado. No es el subtotal ni la suma de las "
            "cifras del desglose de impuestos. Si el ticket trae el total escrito en letra, "
            "úsalo solo para verificar tu lectura del número."
        ),
    )
    amount_paid: Decimal = Field(
        ...,
        description=(
            "Suma de lo que entregó el cliente con TODOS los métodos de pago, antes de restar el "
            "cambio. Tarjeta: igual al total. Efectivo $500 con cambio $12.50: 500.00. "
            "Pago mixto (monedero $100 + efectivo $300): 400.00. Se cumple amount_paid - total = change."
        ),
    )
    change: Optional[Decimal] = Field(
        None,
        description=(
            "Cambio devuelto al cliente ('Cambio', 'Vuelto'). Si el ticket imprime el renglón en "
            "cero (a veces como '.00'), devuelve 0.00, no null; si no lo imprime, null. "
            "No se suma a amount_paid."
        ),
    )

    @field_validator("subtotal", "total", "amount_paid", "change", mode="before")
    @classmethod
    def parse_money_fields(cls, v: Any) -> Any:
        return clean_decimal(v)

    @field_validator("total_discount", mode="before")
    @classmethod
    def parse_discount(cls, v: Any) -> Any:
        return clean_discount(v)
