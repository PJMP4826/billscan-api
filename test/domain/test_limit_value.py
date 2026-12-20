import pytest

from src.domain.value_objects.limit_value import LimitValue


def test_accepts_positive_limit():
    limit = LimitValue(3)

    assert limit.max_invoices == 3


@pytest.mark.parametrize("value", [0, -1, -100])
def test_rejects_non_positive_limit(value: int):
    with pytest.raises(ValueError, match="positive"):
        LimitValue(value)


@pytest.mark.parametrize("value", [True, False, 1.5, "3", None])
def test_rejects_non_integer_limit(value):
    with pytest.raises(ValueError, match="integer"):
        LimitValue(value)  # type: ignore[arg-type]
