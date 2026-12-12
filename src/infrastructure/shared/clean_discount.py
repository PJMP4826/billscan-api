from decimal import Decimal
from typing import Any

from src.infrastructure.shared.clean_decimal import clean_decimal


def clean_discount(v: Any) -> Any:
    """Normaliza un descuento a monto POSITIVO.

    Los tickets lo imprimen con el signo al final ('32.25-'), al inicio ('-32.25')
    o sin signo; para el dominio un descuento siempre es >= 0.
    """
    if isinstance(v, str):
        s = v.strip()
        if s.endswith("-"):
            s = s[:-1].strip()
        v = s
    parsed = clean_decimal(v)
    return abs(parsed) if isinstance(parsed, Decimal) else parsed