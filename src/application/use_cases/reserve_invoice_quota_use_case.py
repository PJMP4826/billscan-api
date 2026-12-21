from collections.abc import Callable
from datetime import datetime, timezone

from src.application.use_cases.claim_free_rfc_use_case import ClaimFreeRfcUseCase
from src.domain.entities.user_subscription import UserSubscription
from src.domain.errors.billing_error import InvoiceQuotaExceededError
from src.domain.errors.subscription_error import SubscriptionExpiredError, SubscriptionReadError
from src.domain.ports.plan_catalog_port import PlanCatalogPort
from src.domain.ports.unit_of_work_port import UnitOfWorkPort
from src.domain.services.entitlement_policy import (
    Entitlement,
    EntitlementPolicy,
)


class ReserveInvoiceQuotaUseCase:
    """Reserva cuota por usuario/periodo según el entitlement vigente.

    Para FREE usa el límite vigente del catálogo y reclama el RFC en la misma
    transacción de la primera factura. Para pagado usa el snapshot
    ``contracted_invoices_limit`` y no toca claims gratuitos. Un usuario
    vencido queda bloqueado y nunca vuelve a FREE.
    """

    def __init__(
        self,
        unit_of_work_factory: Callable[[], UnitOfWorkPort],
        entitlement_policy: EntitlementPolicy,
        plan_catalog: PlanCatalogPort,
        claim_free_rfc_use_case: ClaimFreeRfcUseCase,
    ) -> None:
        self._unit_of_work_factory = unit_of_work_factory
        self._entitlement_policy = entitlement_policy
        self._plan_catalog = plan_catalog
        self._claim_free_rfc_use_case = claim_free_rfc_use_case

    async def check_subscription(
        self, *, user_id: str, now: datetime | None = None
    ) -> None:
        """Bloquea a usuarios vencidos sin reservar cuota."""
        resolved_now = self._resolve_now(now)
        expired = False
        async with self._unit_of_work_factory() as uow:
            subscription = await self._load_subscription(
                uow=uow, user_id=user_id, for_update=True
            )
            entitlement = await self._resolve_entitlement(
                subscription=subscription, now=resolved_now
            )
            if entitlement.is_expired:
                await self._persist_expiration(
                    uow=uow,
                    subscription=subscription,
                    entitlement=entitlement,
                    now=resolved_now,
                )
                expired = True

        if expired:
            raise SubscriptionExpiredError()

    async def precheck(
        self,
        *,
        user_id: str,
        rfc_hash: str,
        requested: int,
        now: datetime | None = None,
    ) -> None:
        """Valida suscripción, claim gratuito y cupo disponible sin reservar."""
        if requested < 1:
            raise ValueError("requested must be at least 1.")
        resolved_now = self._resolve_now(now)
        expired = False

        async with self._unit_of_work_factory() as uow:
            subscription = await self._load_subscription(
                uow=uow, user_id=user_id, for_update=True
            )
            entitlement = await self._resolve_entitlement(
                subscription=subscription, now=resolved_now
            )
            if entitlement.is_expired:
                await self._persist_expiration(
                    uow=uow,
                    subscription=subscription,
                    entitlement=entitlement,
                    now=resolved_now,
                )
                expired = True
            else:
                if entitlement.is_free:
                    await self._claim_free_rfc_use_case.validate_for_reservation(
                        user_id=user_id,
                        rfc_hash=rfc_hash,
                        claims=uow.free_rfc_claims,
                    )
                limit = self._require_limit(entitlement)
                used = await uow.invoice_quotas.count_in_use(
                    user_id=user_id,
                    period_start=entitlement.period_start,
                )
                if used + requested > limit:
                    raise InvoiceQuotaExceededError(
                        limit=limit,
                        used=used,
                        requested=requested,
                        quota_label=entitlement.quota_label,
                    )

        if expired:
            raise SubscriptionExpiredError()

    async def execute(
        self,
        *,
        user_id: str,
        rfc_hash: str,
        receipt_id: int,
        now: datetime | None = None,
    ) -> None:
        """Reserva atómicamente una unidad de cuota y crea el claim si es FREE."""
        resolved_now = self._resolve_now(now)
        expired = False

        async with self._unit_of_work_factory() as uow:
            subscription = await self._load_subscription(
                uow=uow, user_id=user_id, for_update=True
            )
            entitlement = await self._resolve_entitlement(
                subscription=subscription, now=resolved_now
            )
            if entitlement.is_expired:
                await self._persist_expiration(
                    uow=uow,
                    subscription=subscription,
                    entitlement=entitlement,
                    now=resolved_now,
                )
                expired = True
            else:
                limit = self._require_limit(entitlement)
                reserved = await uow.invoice_quotas.try_reserve(
                    user_id=user_id,
                    period_start=entitlement.period_start,
                    rfc_hash=rfc_hash,
                    receipt_id=receipt_id,
                    max_invoices=limit,
                )
                if not reserved:
                    used = await uow.invoice_quotas.count_in_use(
                        user_id=user_id,
                        period_start=entitlement.period_start,
                    )
                    raise InvoiceQuotaExceededError(
                        limit=limit,
                        used=used,
                        requested=1,
                        quota_label=entitlement.quota_label,
                    )
                if entitlement.is_free:
                    await self._claim_free_rfc_use_case.create_for_reservation(
                        user_id=user_id,
                        rfc_hash=rfc_hash,
                        receipt_id=receipt_id,
                        claims=uow.free_rfc_claims,
                    )

        if expired:
            raise SubscriptionExpiredError()

    async def _load_subscription(
        self,
        *,
        uow: UnitOfWorkPort,
        user_id: str,
        for_update: bool,
    ) -> UserSubscription:
        await uow.user_subscriptions.insert_free_if_not_exists(user_id)
        subscription = await uow.user_subscriptions.get_by_user_id(
            user_id, for_update=for_update
        )
        if subscription is None:
            raise SubscriptionReadError()
        return subscription

    async def _resolve_entitlement(
        self,
        *,
        subscription: UserSubscription,
        now: datetime,
    ) -> Entitlement:
        free_offer = await self._plan_catalog.get_default_offer()
        return self._entitlement_policy.resolve(
            subscription,
            free_invoices_limit=free_offer.invoices_limit,
            now=now,
        )

    async def _persist_expiration(
        self,
        *,
        uow: UnitOfWorkPort,
        subscription: UserSubscription,
        entitlement: Entitlement,
        now: datetime,
    ) -> None:
        if entitlement.should_persist_expiration:
            subscription.expire(now)
            await uow.user_subscriptions.save(subscription)

    @staticmethod
    def _require_limit(entitlement: Entitlement) -> int:
        if entitlement.invoices_limit is None:
            raise RuntimeError("El entitlement activo no tiene límite de facturas.")
        return entitlement.invoices_limit

    @staticmethod
    def _resolve_now(now: datetime | None) -> datetime:
        return now if now is not None else datetime.now(timezone.utc)
