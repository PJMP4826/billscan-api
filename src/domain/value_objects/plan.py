from dataclasses import dataclass

from src.domain.enums.plan_code import PlanCode
from src.domain.enums.plan_periodicity import PlanPeriodicity
from src.domain.value_objects.limit_value import LimitValue


@dataclass(frozen=True)
class Plan:
    """Definición de un plan del catálogo.

    No incluye features ni `rfcs`: la única diferencia funcional entre planes
    es el límite de facturas y la regla de RFC derivada de `is_paid`.
    """

    code: PlanCode
    name: str
    periodicity: PlanPeriodicity
    limit: LimitValue

    def __post_init__(self) -> None:
        object.__setattr__(self, "code", PlanCode(self.code))
        object.__setattr__(self, "periodicity", PlanPeriodicity(self.periodicity))

        if not isinstance(self.limit, LimitValue): # type: ignore
            raise ValueError(
                f"limit must be a LimitValue, got {type(self.limit).__name__}."
            )
        if not isinstance(self.name, str) or not self.name.strip(): # type: ignore
            raise ValueError("Plan name must not be empty.")

        if self.code.is_free and self.periodicity is not PlanPeriodicity.LIFETIME:
            raise ValueError("The FREE plan must have LIFETIME periodicity.")
        if self.code.is_paid and self.periodicity is not PlanPeriodicity.MONTHLY:
            raise ValueError("Paid plans must have MONTHLY periodicity.")

    @property
    def is_paid(self) -> bool:
        return self.periodicity is PlanPeriodicity.MONTHLY

    @property
    def is_purchasable(self) -> bool:
        return self.is_paid

    @property
    def invoices_limit(self) -> int:
        return self.limit.max_invoices
