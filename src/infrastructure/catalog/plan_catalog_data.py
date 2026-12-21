from src.domain.enums.plan_code import PlanCode
from src.domain.enums.plan_periodicity import PlanPeriodicity
from src.domain.value_objects.limit_value import LimitValue
from src.domain.value_objects.plan import Plan
from src.domain.value_objects.plan_offer import PlanOffer
from src.domain.value_objects.price import Price

DEFAULT_PLAN_CODE = PlanCode.FREE

COMMON_FEATURES = (
    "Disponible en web y app móvil",
    "Escaneo inteligente de tickets",
    "Facturación automática de tickets elegibles",
    "Respuesta de facturación en minutos",
    "Descarga de facturas en XML y PDF",
    "Control y seguimiento de gastos",
    "Historial de tickets y facturas",
    "Configuración de datos fiscales",
    "Notificaciones sobre el estado de tus facturas",
)

FREE_FEATURES = (
    "1 RFC para facturar",
    "3 facturas gratis",
    *COMMON_FEATURES,
)

PAID_FEATURES = (
    "RFCs ilimitados (uno activo a la vez)",
    "Soporte prioritario",
    *COMMON_FEATURES,
)

PLAN_OFFERS: tuple[PlanOffer, ...] = (
    PlanOffer(
        plan=Plan(
            code=PlanCode.FREE,
            name="Prueba gratis",
            periodicity=PlanPeriodicity.LIFETIME,
            limit=LimitValue(max_invoices=3),
        ),
        description="Para probar la facturación de tus primeros tickets.",
        price=None,
        features=FREE_FEATURES,
    ),
    PlanOffer(
        plan=Plan(
            code=PlanCode.EMPRENDEDOR,
            name="Emprendedor",
            periodicity=PlanPeriodicity.MONTHLY,
            limit=LimitValue(max_invoices=10),
        ),
        description="Ideal para empezar a automatizar tu facturación.",
        price=Price(amount_centavos=9_900),
        features=PAID_FEATURES,
    ),
    PlanOffer(
        plan=Plan(
            code=PlanCode.STANDARD,
            name="Standard",
            periodicity=PlanPeriodicity.MONTHLY,
            limit=LimitValue(max_invoices=30),
        ),
        description="Para negocios con facturación frecuente.",
        price=Price(amount_centavos=24_900),
        features=PAID_FEATURES,
    ),
    PlanOffer(
        plan=Plan(
            code=PlanCode.PRO,
            name="Pro",
            periodicity=PlanPeriodicity.MONTHLY,
            limit=LimitValue(max_invoices=80),
        ),
        description="Para negocios que necesitan facturar más cada mes.",
        price=Price(amount_centavos=65_900),
        features=PAID_FEATURES,
    ),
    PlanOffer(
        plan=Plan(
            code=PlanCode.PLUS,
            name="Plus",
            periodicity=PlanPeriodicity.MONTHLY,
            limit=LimitValue(max_invoices=200),
        ),
        description="Para operaciones con un alto volumen de facturas.",
        price=Price(amount_centavos=164_900),
        features=PAID_FEATURES,
    ),
)
