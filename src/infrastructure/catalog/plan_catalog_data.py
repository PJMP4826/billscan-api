from src.domain.enums.plan_code import PlanCode
from src.domain.enums.plan_periodicity import PlanPeriodicity
from src.domain.value_objects.limit_value import LimitValue
from src.domain.value_objects.plan import Plan
from src.domain.value_objects.plan_offer import PlanOffer
from src.domain.value_objects.price import Price

DEFAULT_PLAN_CODE = PlanCode.FREE

PLAN_OFFERS: tuple[PlanOffer, ...] = (
    PlanOffer(
        plan=Plan(
            code=PlanCode.FREE,
            name="Prueba gratis",
            periodicity=PlanPeriodicity.LIFETIME,
            limit=LimitValue(max_invoices=3),
        ),
        price=None,
    ),
    PlanOffer(
        plan=Plan(
            code=PlanCode.EMPRENDEDOR,
            name="Emprendedor",
            periodicity=PlanPeriodicity.MONTHLY,
            limit=LimitValue(max_invoices=10),
        ),
        price=Price(amount_centavos=9_900),
    ),
    PlanOffer(
        plan=Plan(
            code=PlanCode.STANDARD,
            name="Standard",
            periodicity=PlanPeriodicity.MONTHLY,
            limit=LimitValue(max_invoices=30),
        ),
        price=Price(amount_centavos=24_900),
    ),
    PlanOffer(
        plan=Plan(
            code=PlanCode.PRO,
            name="Pro",
            periodicity=PlanPeriodicity.MONTHLY,
            limit=LimitValue(max_invoices=80),
        ),
        price=Price(amount_centavos=65_900),
    ),
    PlanOffer(
        plan=Plan(
            code=PlanCode.PLUS,
            name="Plus",
            periodicity=PlanPeriodicity.MONTHLY,
            limit=LimitValue(max_invoices=200),
        ),
        price=Price(amount_centavos=164_900),
    ),
)
