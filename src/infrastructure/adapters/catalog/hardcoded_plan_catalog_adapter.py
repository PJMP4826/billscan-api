from collections.abc import Sequence

from src.domain.enums.plan_code import PlanCode
from src.domain.ports.plan_catalog_port import PlanCatalogPort
from src.domain.services.catalog_invariants import validate_catalog
from src.domain.value_objects.plan_offer import PlanOffer
from src.infrastructure.catalog.plan_catalog_data import (
    DEFAULT_PLAN_CODE,
    PLAN_OFFERS,
)

_PLAN_ORDER = {code: index for index, code in enumerate(PlanCode)}


class HardcodedPlanCatalogAdapter(PlanCatalogPort):
    """Adaptador de catálogo hardcodeado validado al construirse.

    Un catálogo inválido o incompleto lanza `ValueError` en el constructor,
    impidiendo el arranque del servicio. Las ofertas se devuelven siempre en
    el orden canónico de `PlanCode`.
    """

    def __init__(self, offers: Sequence[PlanOffer] | None = None) -> None:
        catalog = tuple(PLAN_OFFERS if offers is None else offers)
        validate_catalog(catalog)
        ordered = tuple(sorted(catalog, key=lambda offer: _PLAN_ORDER[offer.code]))
        self._offers = ordered
        self._by_code = {offer.code: offer for offer in ordered}
        self._default_offer = self._by_code[DEFAULT_PLAN_CODE]

    async def list_offers(self) -> Sequence[PlanOffer]:
        return self._offers

    async def get_offer(self, code: str | PlanCode) -> PlanOffer:
        try:
            plan_code = code if isinstance(code, PlanCode) else PlanCode(code)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Unknown plan code: {code!r}.") from exc
        try:
            return self._by_code[plan_code]
        except KeyError as exc:
            raise ValueError(
                f"Plan {plan_code.value!r} is not present in the catalog."
            ) from exc

    async def get_default_offer(self) -> PlanOffer:
        return self._default_offer
