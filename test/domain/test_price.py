from decimal import Decimal

import pytest

from src.domain.value_objects.price import Price


def test_exposes_amount_in_pesos_and_currency():
    price = Price(amount_centavos=9_900)

    assert price.amount == Decimal("99.00")
    assert price.currency == "mxn"


@pytest.mark.parametrize("currency", ["MXN", " mxn ", "Mxn"])
def test_normalizes_currency(currency: str):
    price = Price(amount_centavos=2_900, currency=currency)

    assert price.currency == "mxn"


@pytest.mark.parametrize("amount", [0, -1, True, False, 1.5, "9900"])
def test_rejects_invalid_amount(amount):
    with pytest.raises(ValueError, match="amount_centavos"):
        Price(amount_centavos=amount)  # type: ignore[arg-type]


@pytest.mark.parametrize("currency", ["usd", "eur", "", "   "])
def test_rejects_unsupported_currency(currency: str):
    with pytest.raises(ValueError, match="currency"):
        Price(amount_centavos=9_900, currency=currency)
