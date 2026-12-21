from collections.abc import Callable
from datetime import datetime, timezone

from src.application.dtos.subscription_dto import (
    InvoiceQuotaUsageDto,
    SubscriptionDetailsDto,
    SubscriptionDto,
    SubscriptionLimitsDto,
    SubscriptionPlanDto,
)
from src.config.logger import logger
from src.domain.errors.plan_error import (
    PlanCatalogError,
    PlanNotFoundInCatalogError,
)
from src.domain.errors.subscription_error import SubscriptionReadError
from src.domain.ports.plan_catalog_port import PlanCatalogPort
from src.domain.ports.unit_of_work_port import UnitOfWorkPort
from src.domain.services.entitlement_policy import (
    Entitlement,
    EntitlementPolicy,
)
from src.domain.value_objects.plan_offer import PlanOffer
from src.domain.value_objects.user_id import UserId


class GetSubscriptionUseCase:
    """Devuelve plan, estado, fechas y consumo del usuario autenticado."""

    def __init__(
        self,
        unit_of_work_factory: Callable[[], UnitOfWorkPort],
        entitlement_policy: EntitlementPolicy,
        plan_catalog: PlanCatalogPort,
    ) -> None:
        self._unit_of_work_factory = unit_of_work_factory
        self._entitlement_policy = entitlement_policy
        self._plan_catalog = plan_catalog

    async def execute(
        self, user_id: UserId, now: datetime | None = None
    ) -> SubscriptionDto:
        resolved_now = now if now is not None else datetime.now(timezone.utc)
        try:
            return await self._execute(
                user_id=user_id.value,
                now=resolved_now,
            )
        except (
            PlanCatalogError,
            PlanNotFoundInCatalogError,
            SubscriptionReadError,
        ):
            raise
        except Exception as exc:
            logger.error(
                "Error al resolver la suscripción (user_id=%s): %s",
                user_id.value,
                exc,
            )
            raise SubscriptionReadError() from exc

    async def _execute(
        self, *, user_id: str, now: datetime
    ) -> SubscriptionDto:
        async with self._unit_of_work_factory() as uow:
            await uow.user_subscriptions.insert_free_if_not_exists(user_id)
            subscription = await uow.user_subscriptions.get_by_user_id(
                user_id, for_update=True
            )
            if subscription is None:
                raise SubscriptionReadError()

            free_offer = await self._get_free_offer()
            entitlement = self._entitlement_policy.resolve(
                subscription,
                free_invoices_limit=free_offer.invoices_limit,
                now=now,
            )

            if entitlement.is_expired:
                if entitlement.should_persist_expiration:
                    subscription.expire(now)
                    await uow.user_subscriptions.save(subscription)
                return SubscriptionDto(
                    plan=None,
                    subscription=SubscriptionDetailsDto(
                        status=subscription.status.value,
                        plan_code=subscription.plan_code.value,
                        current_period_start=subscription.current_period_start,
                        current_period_end=subscription.current_period_end,
                    ),
                    limits=SubscriptionLimitsDto(invoices_per_period=None),
                )

            if entitlement.is_free:
                plan_offer = free_offer
            else:
                plan_offer = await self._get_plan_offer(
                    subscription.plan_code.value
                )

            limit = self._require_limit(entitlement)
            used = await uow.invoice_quotas.count_in_use(
                user_id=user_id,
                period_start=entitlement.period_start,
            )
            used_count = int(used)
            return SubscriptionDto(
                plan=SubscriptionPlanDto.from_offer(plan_offer),
                subscription=SubscriptionDetailsDto(
                    status=subscription.status.value,
                    plan_code=subscription.plan_code.value,
                    current_period_start=subscription.current_period_start,
                    current_period_end=subscription.current_period_end,
                ),
                limits=SubscriptionLimitsDto(
                    invoices_per_period=InvoiceQuotaUsageDto(
                        limit=limit,
                        used=used_count,
                        remaining=max(limit - used_count, 0),
                    )
                ),
            )

    async def _get_free_offer(self) -> PlanOffer:
        try:
            offer = await self._plan_catalog.get_default_offer()
            if not isinstance(offer, PlanOffer): # type: ignore
                raise ValueError("Oferta FREE inválida en el catálogo.")
            return offer
        except PlanCatalogError:
            raise
        except Exception as exc:
            logger.error("Error al leer el plan FREE del catálogo: %s", exc)
            raise PlanCatalogError() from exc

    async def _get_plan_offer(self, plan_code: str) -> PlanOffer:
        try:
            offer = await self._plan_catalog.get_offer(plan_code)
        except ValueError as exc:
            raise PlanNotFoundInCatalogError() from exc
        except PlanCatalogError:
            raise
        except Exception as exc:
            logger.error(
                "Error al leer el plan %s del catálogo: %s", plan_code, exc
            )
            raise PlanCatalogError() from exc
        if not isinstance(offer, PlanOffer): # type: ignore
            raise PlanCatalogError()
        return offer

    @staticmethod
    def _require_limit(entitlement: Entitlement) -> int:
        if entitlement.invoices_limit is None:
            raise SubscriptionReadError()
        return entitlement.invoices_limit
