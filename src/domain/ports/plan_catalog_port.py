from abc import ABC, abstractmethod
from collections.abc import Sequence

from src.domain.enums.plan_code import PlanCode
from src.domain.value_objects.plan_offer import PlanOffer


class PlanCatalogPort(ABC):
    """Puerto de la fuente única de planes, precios y límites.

    Sus operaciones son asíncronas para permitir cambiar el adaptador
    hardcodeado por base de datos o un catálogo externo sin tocar los casos de uso.
    """

    @abstractmethod
    async def list_offers(self) -> Sequence[PlanOffer]:
        """Devuelve las ofertas en el orden canónico del catálogo."""
        pass

    @abstractmethod
    async def get_offer(self, code: str | PlanCode) -> PlanOffer:
        """Devuelve la oferta del plan indicado.

        Lanza `ValueError` si el código no existe en el catálogo interno.
        """
        pass

    @abstractmethod
    async def get_default_offer(self) -> PlanOffer:
        """Devuelve la oferta del plan por defecto (FREE)."""
        pass
