from src.application.dtos.plan_dto import PlanDto
from src.config.logger import logger
from src.domain.errors.plan_error import PlanCatalogError
from src.domain.ports.plan_catalog_port import PlanCatalogPort
from src.domain.value_objects.plan_offer import PlanOffer


class ListPlansUseCase:
    """Expone el catálogo de planes en el orden canónico."""

    def __init__(self, plan_catalog: PlanCatalogPort) -> None:
        self._plan_catalog = plan_catalog

    async def execute(self) -> list[PlanDto]:
        try:
            offers = list(await self._plan_catalog.list_offers())
            if not offers or not all(
                isinstance(offer, PlanOffer) for offer in offers # type: ignore
            ):
                raise ValueError("El catálogo de planes está incompleto.")
            return [PlanDto.from_offer(offer) for offer in offers]
        except PlanCatalogError:
            raise
        except Exception as exc:
            logger.error("Error al listar el catálogo de planes: %s", exc)
            raise PlanCatalogError() from exc
