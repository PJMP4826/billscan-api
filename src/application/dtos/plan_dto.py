from dataclasses import dataclass
from typing import Any

from src.domain.value_objects.plan_offer import PlanOffer
from src.domain.value_objects.price import Price


@dataclass(frozen=True)
class PlanPriceDto:
    amount_centavos: int
    currency: str
    amount: str

    @classmethod
    def from_price(cls, price: Price) -> "PlanPriceDto":
        return cls(
            amount_centavos=price.amount_centavos,
            currency=price.currency,
            amount=str(price.amount),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "amount_centavos": self.amount_centavos,
            "currency": self.currency,
            "amount": self.amount,
        }


@dataclass(frozen=True)
class PlanDto:
    code: str
    name: str
    description: str
    periodicity: str
    price: PlanPriceDto | None
    invoices_limit: int
    is_purchasable: bool
    features: list[str]

    @classmethod
    def from_offer(cls, offer: PlanOffer) -> "PlanDto":
        return cls(
            code=offer.code.value,
            name=offer.name,
            description=offer.description,
            periodicity=offer.periodicity.value,
            price=(
                PlanPriceDto.from_price(offer.price)
                if offer.price is not None
                else None
            ),
            invoices_limit=offer.invoices_limit,
            is_purchasable=offer.is_purchasable,
            features=list(offer.features),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "name": self.name,
            "description": self.description,
            "periodicity": self.periodicity,
            "price": self.price.to_dict() if self.price is not None else None,
            "invoices_limit": self.invoices_limit,
            "is_purchasable": self.is_purchasable,
            "features": self.features,
        }
