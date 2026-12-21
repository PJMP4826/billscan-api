from abc import ABC, abstractmethod

from src.domain.entities.free_rfc_claim import FreeRfcClaim


class FreeRfcClaimRepositoryPort(ABC):
    """Puerto de persistencia de `free_rfc_claims`."""

    @abstractmethod
    async def find_by_rfc_hash(
        self, rfc_hash: str, *, for_update: bool = False
    ) -> FreeRfcClaim | None:
        pass

    @abstractmethod
    async def find_by_user_id(self, user_id: str) -> FreeRfcClaim | None:
        pass

    @abstractmethod
    async def claim_or_get(
        self, *, rfc_hash: str, user_id: str, first_receipt_id: int
    ) -> tuple[FreeRfcClaim, bool]:
        """Inserta un claim si el RFC está libre o devuelve el existente.

        Es atómico ante carreras gracias a ``ON CONFLICT (rfc_hash) DO NOTHING``.
        Devuelve ``(claim, created)``.
        """
        pass
