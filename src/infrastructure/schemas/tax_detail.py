from pydantic import BaseModel, Field, field_validator
from decimal import Decimal
from typing import Any, Optional
from src.infrastructure.shared.clean_decimal import clean_decimal


class TaxDetail(BaseModel):
    name: str = Field(
        ...,
        description=(
            "Nombre del impuesto como lo rotula el renglón del desglose: 'IVA', 'IEPS', 'ISH', "
            "'Impuesto estatal', etc. Un renglón impreso = una entrada; no fusiones renglones "
            "ni agregues los que el ticket no imprime."
        ),
    )
    rate: Optional[Decimal] = Field(
        None,
        description=(
            "Porcentaje como número (16.0, 8.0, 0.0, 26.5), normalmente junto al nombre ('IVA 16%'). "
            "Null si el impuesto es de cuota fija (por litro o por unidad) o no hay tasa impresa."
        ),
    )
    amount: Decimal = Field(
        ...,
        description=(
            "Impuesto efectivamente cobrado en ese renglón, en pesos, tal como está impreso. "
            "NUNCA una base gravable: si el renglón es de tasa 0% o exento y trae una cifra, esa "
            "cifra casi siempre es la base de esas líneas; va en taxable_base y amount=0. "
            "No recalcules ni repartas por producto: un renglón puede acumular el impuesto de "
            "líneas con distinta letra o clave."
        ),
    )
    taxable_base: Optional[Decimal] = Field(
        None,
        description=(
            "Base gravable, solo si el ticket la imprime explícitamente en ese renglón "
            "(ej. 'IVA 0%  80.00' donde 80.00 es la base y no hay monto de impuesto). "
            "Si el renglón solo trae el monto del impuesto, null. No la calcules."
        ),
    )
    tax_group_code: Optional[str] = Field(
        None,
        description=(
            "Letra o clave que acompaña al renglón del desglose y que se repite en las líneas de "
            "producto a las que aplica (ej. 'A', 'B'). Su significado cambia por comercio: "
            "cópiala, no la interpretes. Null si el ticket no usa letras o claves."
        ),
    )

    @field_validator("rate", "amount", "taxable_base", mode="before")
    @classmethod
    def parse_money_fields(cls, v: Any) -> Any:
        return clean_decimal(v)
