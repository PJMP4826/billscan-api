from dataclasses import dataclass

from src.domain.enums.plan_code import PlanCode
from src.domain.enums.plan_periodicity import PlanPeriodicity
from src.domain.value_objects.limit_value import LimitValue
from src.domain.value_objects.plan import Plan
from src.domain.value_objects.price import Price


@dataclass(frozen=True)
class PlanOffer:
    """Oferta comercial: un `Plan`, su precio y sus descripciones de features.

    El plan gratuito no tiene precio; todos los planes pagados deben tenerlo.
    Esta es la forma que consume el catálogo y el checkout.
    """

    plan: Plan
    description: str
    price: Price | None = None
    features: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.plan, Plan): # type: ignore
            raise ValueError(
                f"plan must be a Plan, got {type(self.plan).__name__}."
            )
        if not isinstance(self.description, str) or not self.description.strip(): # type: ignore
            raise ValueError("description must not be empty.")
        if not isinstance(self.features, tuple) or not all( # type: ignore
            isinstance(feature, str) and feature.strip() # type: ignore
            for feature in self.features
        ):
            raise ValueError("features must be a tuple of non-empty strings.")
        if self.plan.periodicity is PlanPeriodicity.LIFETIME and self.price is not None:
            raise ValueError("The FREE plan must not have a price.")
        if self.plan.periodicity is PlanPeriodicity.MONTHLY and self.price is None:
            raise ValueError("Paid plans must have a price.")

    @property
    def code(self) -> PlanCode:
        return self.plan.code

    @property
    def name(self) -> str:
        return self.plan.name

    @property
    def periodicity(self) -> PlanPeriodicity:
        return self.plan.periodicity

    @property
    def limit(self) -> LimitValue:
        return self.plan.limit

    @property
    def invoices_limit(self) -> int:
        return self.plan.invoices_limit

    @property
    def is_paid(self) -> bool:
        return self.plan.is_paid

    @property
    def is_purchasable(self) -> bool:
        return self.is_paid and self.price is not None
