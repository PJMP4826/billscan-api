from pydantic import BaseModel, Field, field_validator
from decimal import Decimal
from typing import Any, Optional
from src.infrastructure.shared.clean_decimal import clean_decimal
from src.infrastructure.shared.clean_discount import clean_discount


class LineItem(BaseModel):
    quantity: float = Field(
        ...,
        description=(
            "Cantidad vendida: entero por pieza, decimal si es a granel o pesado (0.350 = 350 g). "
            "Puede venir antes de la descripción ('3 x $45.00', '3x'), al inicio de la línea "
            "('2.000') o con unidad ('1.5 kg'). Algunos tickets imprimen 3 decimales incluso en "
            "piezas ('2.000' = 2). 'PZA', 'KG', 'L', 'ML' son unidades, no la cantidad."
        ),
    )
    description: str = Field(
        ...,
        description=(
            "Nombre del producto tal como está impreso; suele estar abreviado (máx. 20-30 "
            "caracteres). Ej: 'ACEITE NUTRIOLI 946ML', 'GALLETAS PRINCIPE CHOC', 'COCA-COLA 600ML NR'. "
            "Copia el texto literal: no completes ni corrijas abreviaturas. "
            "No incluyas SKU, precio ni cantidad."
        ),
    )
    sku: Optional[str] = Field(
        None,
        description=(
            "Código de barras o SKU: 13 dígitos (EAN-13, en México suele empezar con 750), "
            "12 dígitos (UPC-A) o código interno de 5-8 dígitos. Puede venir en el mismo renglón del "
            "producto o en el renglón inmediatamente inferior; en ambos casos es de ese producto, "
            "no otra línea. Null si no se imprime."
        ),
    )
    unit_price: Optional[Decimal] = Field(
        None,
        description=(
            "Precio unitario en pesos ('$45.00 PU', 'P.U. $45.00' o sin etiqueta). No es el total "
            "de la línea. En productos pesados es el precio por kg o litro: 0.350 kg a 120.00/kg "
            "-> unit_price=120.00, total_price=42.00. cantidad × unit_price ≈ total_price."
        ),
    )
    total_price: Decimal = Field(
        ...,
        description=(
            "Importe de la línea tal como está impreso (columna de importe, extremo derecho). "
            "No le sumes ni restes impuestos, y no le restes un descuento impreso en un renglón "
            "aparte. Si cantidad > 1, ≈ cantidad × unit_price."
        ),
    )
    discount: Optional[Decimal] = Field(
        Decimal("0.00"),
        description=(
            "Monto descontado a ESTE producto, POSITIVO. Un renglón de promoción junto o debajo de "
            "un producto ('Desc. $5.00', 'Promo -$15.00', '10% dto  4.50-') pertenece a ese "
            "producto. El signo menos, al inicio o al final, solo indica resta: devuelve 4.50, no "
            "-4.50. Si el descuento solo aparece a nivel total, déjalo en 0 y captúralo en "
            "TotalsAndTaxes."
        ),
    )
    tax_group_code: Optional[str] = Field(
        None,
        description=(
            "Letra o clave impresa en la línea (a menudo al extremo derecho) que remite a un grupo "
            "de impuestos explicado en el desglose o en una leyenda. Su significado cambia por "
            "comercio: cópiala, no la interpretes. Null si no hay. No la confundas con la unidad "
            "de medida."
        ),
    )
    item_metadata: Optional[dict[str, str]] = Field(
        default_factory=dict,
        description=(
            "Diccionario para características únicas de este producto. En México es útil para: "
            "{'IMEI': '358123456789012'} en celulares, {'numero_recarga': '5512345678', "
            "'compania': 'Telcel'} en recargas de saldo, o {'talla': 'M', 'color': 'Azul'} en ropa. "
            "Vacío si es un producto común."
        ),
    )

    @field_validator("unit_price", "total_price", mode="before")
    @classmethod
    def parse_money_fields(cls, v: Any) -> Any:
        return clean_decimal(v)

    @field_validator("discount", mode="before")
    @classmethod
    def parse_discount(cls, v: Any) -> Any:
        return clean_discount(v)
