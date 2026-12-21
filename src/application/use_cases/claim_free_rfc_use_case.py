from src.domain.entities.free_rfc_claim import FreeRfcClaim
from src.domain.entities.user_subscription import UserSubscription
from src.domain.errors.free_rfc_claim_error import (
    RfcChangeRequiresSubscriptionError,
    RfcFreeTrialUnavailableError,
)
from src.domain.ports.repositories.free_rfc_claim_repository_port import (
    FreeRfcClaimRepositoryPort,
)


class ClaimFreeRfcUseCase:
    """Valida y crea la reclamación gratuita de un RFC.

    La reclamación solo aplica a usuarios FREE y se crea al reservar su primera
    factura. Los usuarios pagados o vencidos no crean ni validan claims.
    """

    def __init__(self, claim_repository: FreeRfcClaimRepositoryPort) -> None:
        self._claim_repository = claim_repository

    async def validate_for_fiscal_save(
        self,
        *,
        user_id: str,
        rfc_hash: str,
        previous_rfc_hash: str | None,
        subscription: UserSubscription,
        claims: FreeRfcClaimRepositoryPort | None = None,
    ) -> None:
        if not subscription.plan_code.is_free:
            return

        repository = claims or self._claim_repository
        existing_user_claim = await repository.find_by_user_id(user_id)
        if existing_user_claim is not None and (
            existing_user_claim.rfc_hash != rfc_hash
            or (
                previous_rfc_hash is not None
                and previous_rfc_hash != rfc_hash
            )
        ):
            raise RfcChangeRequiresSubscriptionError()

        existing_hash_claim = await repository.find_by_rfc_hash(rfc_hash)
        if (
            existing_hash_claim is not None
            and existing_hash_claim.user_id != user_id
        ):
            raise RfcFreeTrialUnavailableError()

    async def validate_for_reservation(
        self,
        *,
        user_id: str,
        rfc_hash: str,
        claims: FreeRfcClaimRepositoryPort | None = None,
    ) -> None:
        repository = claims or self._claim_repository
        existing_user_claim = await repository.find_by_user_id(user_id)
        if (
            existing_user_claim is not None
            and existing_user_claim.rfc_hash != rfc_hash
        ):
            raise RfcChangeRequiresSubscriptionError()

        existing_hash_claim = await repository.find_by_rfc_hash(rfc_hash)
        if (
            existing_hash_claim is not None
            and existing_hash_claim.user_id != user_id
        ):
            raise RfcFreeTrialUnavailableError()

    async def create_for_reservation(
        self,
        *,
        user_id: str,
        rfc_hash: str,
        receipt_id: int,
        claims: FreeRfcClaimRepositoryPort | None = None,
    ) -> FreeRfcClaim:
        repository = claims or self._claim_repository
        await self.validate_for_reservation(
            user_id=user_id,
            rfc_hash=rfc_hash,
            claims=repository,
        )
        claim, _created = await repository.claim_or_get(
            rfc_hash=rfc_hash,
            user_id=user_id,
            first_receipt_id=receipt_id,
        )
        if claim.user_id != user_id:
            raise RfcFreeTrialUnavailableError()
        return claim
