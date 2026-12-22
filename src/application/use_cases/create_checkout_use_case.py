import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from src.application.dtos.payment_checkout_dto import PaymentCheckoutDto
from src.application.dtos.provider_payment_status_dto import (
    ProviderPaymentStatusDto,
)
from src.application.mappers.payment_checkout_mapper import PaymentCheckoutMapper
from src.application.services.payment_confirmation_service import (
    PaymentConfirmationService,
)
from src.config.logger import logger
from src.domain.entities.payment import Payment
from src.domain.enums.payment_provider import PaymentProvider
from src.domain.enums.payment_status import PaymentStatus
from src.domain.enums.plan_code import PlanCode
from src.domain.enums.provider_payment_state import ProviderPaymentState
from src.domain.errors.payment_error import (
    PaymentPersistenceError,
    PaymentProviderError,
    PaymentReviewInProgressError,
)
from src.domain.errors.plan_error import (
    InvalidPlanCodeError,
    PlanCatalogError,
    PlanNotFoundInCatalogError,
)
from src.domain.errors.subscription_error import ActiveSubscriptionExistsError
from src.domain.ports.payment_gateway_port import PaymentGatewayPort
from src.domain.ports.plan_catalog_port import PlanCatalogPort
from src.domain.ports.unit_of_work_port import UnitOfWorkPort
from src.domain.services.period_calculator import PeriodCalculator
from src.domain.value_objects.plan_offer import PlanOffer
from src.domain.value_objects.user_id import UserId


class CreateCheckoutUseCase:
    """Crea o reutiliza el pago pendiente de un plan pagado (Fase 4).

    Orden deliberado (DEC-022):

    1. Transacción corta: lock por usuario, validaciones (plan activo,
       REVIEW), reutilización de un PENDING compatible o inserción del
       pago PENDING con snapshot de precio y de `contracted_invoices_limit`.
       El pago queda persistido ANTES de llamar al proveedor.
    2. Llamada al proveedor fuera de transacción, con la `idempotency_key`
       persistida en el pago. Reintentar el checkout reutiliza el mismo
       pago y la misma clave, así el proveedor devuelve el mismo
       PaymentIntent en lugar de crear un duplicado.
    3. Transacción corta: se guardan `provider_payment_id` y
       `checkout_token` (nunca se loguea el token).

    Error definitivo del proveedor -> pago FAILED. Error ambiguo (red,
    5xx, rate limit) -> el pago queda PENDING para reintento/conciliación
    y se responde PAYMENT_PROVIDER_ERROR.
    """

    def __init__(
        self,
        unit_of_work_factory: Callable[[], UnitOfWorkPort],
        plan_catalog: PlanCatalogPort,
        payment_gateway: PaymentGatewayPort,
        *,
        provider: PaymentProvider,
        checkout_ttl_seconds: int = 900,
        period_calculator: PeriodCalculator | None = None,
    ) -> None:
        if checkout_ttl_seconds <= 0:
            raise ValueError("checkout_ttl_seconds must be positive.")
        self._unit_of_work_factory = unit_of_work_factory
        self._plan_catalog = plan_catalog
        self._payment_gateway = payment_gateway
        self._provider = provider
        self._checkout_ttl = timedelta(seconds=checkout_ttl_seconds)
        self._confirmation_service = PaymentConfirmationService(
            period_calculator or PeriodCalculator()
        )

    async def execute(
        self,
        user_id: UserId,
        plan_code: str,
        now: datetime | None = None,
    ) -> PaymentCheckoutDto:
        resolved_now = now if now is not None else datetime.now(timezone.utc)
        offer = await self._resolve_paid_offer(plan_code)

        payment = await self._reserve_payment(
            user_id=user_id.value, offer=offer, now=resolved_now
        )
        while True:
            if payment.provider_payment_id is None:
                return await self._create_provider_payment(
                    payment, now=resolved_now
                )

            status = await self._retrieve_payment_status(payment)
            if status.state is ProviderPaymentState.SUCCEEDED:
                await self._reconcile_succeeded_payment(
                    payment, status, now=resolved_now
                )
                raise ActiveSubscriptionExistsError()
            if status.state is ProviderPaymentState.CANCELED:
                payment = await self._replace_canceled_payment(
                    payment,
                    user_id=user_id.value,
                    offer=offer,
                    now=resolved_now,
                )
                continue
            if payment.checkout_token:
                return PaymentCheckoutMapper.to_checkout_dto(payment)

            return await self._create_provider_payment(
                payment, now=resolved_now
            )

    async def _retrieve_payment_status(
        self, payment: Payment
    ) -> ProviderPaymentStatusDto:
        assert payment.provider_payment_id is not None
        try:
            status = await self._payment_gateway.retrieve_payment(
                payment.provider_payment_id
            )
        except PaymentProviderError:
            raise
        except Exception as exc:
            logger.error(
                "Error inesperado consultando el proveedor "
                "(payment_id=%s, error=%s)",
                payment.id,
                type(exc).__name__,
            )
            raise PaymentProviderError() from exc

        if (
            PaymentProvider(status.provider) is not payment.provider
            or status.provider_payment_id != payment.provider_payment_id
        ):
            logger.error(
                "El proveedor devolvió un pago distinto al consultado "
                "(payment_id=%s)",
                payment.id,
            )
            raise PaymentProviderError(
                error_code="PAYMENT_PROVIDER_MISMATCH"
            )
        return status

    async def _reconcile_succeeded_payment(
        self,
        payment: Payment,
        status: ProviderPaymentStatusDto,
        *,
        now: datetime,
    ) -> None:
        assert payment.id is not None
        assert payment.user_id is not None
        outcome = "inconsistent"
        try:
            async with self._unit_of_work_factory() as uow:
                await uow.payments.acquire_user_checkout_lock(
                    payment.user_id
                )
                current = await uow.payments.get_by_id(
                    payment.id, for_update=True
                )
                if current is None:
                    raise PaymentPersistenceError()

                if current.status is PaymentStatus.SUCCEEDED:
                    outcome = "active"
                elif current.status is PaymentStatus.REVIEW:
                    outcome = "review"
                elif current.status is PaymentStatus.CANCELED:
                    logger.error(
                        "El proveedor reporta succeeded para un pago local "
                        "CANCELED (payment_id=%s)",
                        current.id,
                    )
                else:
                    applied = await self._confirmation_service.confirm_succeeded(
                        uow,
                        current,
                        amount_centavos=status.amount_centavos,
                        currency=status.currency,
                        confirmed_at=now,
                    )
                    if applied:
                        await uow.payments.save(current)
                    if current.status is PaymentStatus.SUCCEEDED:
                        outcome = "active"
                    elif current.status is PaymentStatus.REVIEW:
                        outcome = "review"
                    else:
                        logger.error(
                            "No se pudo confirmar ni revisar el pago "
                            "(payment_id=%s, status=%s)",
                            current.id,
                            current.status.value,
                        )
        except (
            ActiveSubscriptionExistsError,
            PaymentPersistenceError,
            PaymentReviewInProgressError,
        ):
            raise
        except Exception as exc:
            logger.error(
                "Error al reconciliar pago confirmado "
                "(payment_id=%s, error=%s): %s",
                payment.id,
                type(exc).__name__,
                exc,
            )
            raise PaymentPersistenceError() from exc

        if outcome == "active":
            raise ActiveSubscriptionExistsError()
        if outcome == "review":
            raise PaymentReviewInProgressError()
        raise PaymentProviderError(error_code="PAYMENT_STATE_INCONSISTENT")

    # ------------------------------------------------------------------
    # Paso 1: validación + reserva del pago
    # ------------------------------------------------------------------
    async def _reserve_payment(
        self, *, user_id: str, offer: PlanOffer, now: datetime
    ) -> Payment:
        try:
            async with self._unit_of_work_factory() as uow:
                await uow.payments.acquire_user_checkout_lock(user_id)
                await self._ensure_checkout_eligible(uow, user_id, now)

                reusable = await uow.payments.find_reusable_pending(
                    user_id=user_id,
                    plan_code=offer.code,
                    provider=self._provider,
                    created_after=now - self._checkout_ttl,
                )
                if reusable is not None:
                    return reusable

                return await uow.payments.create(
                    self._build_payment(user_id=user_id, offer=offer)
                )
        except (
            ActiveSubscriptionExistsError,
            PaymentReviewInProgressError,
            PaymentPersistenceError,
        ):
            raise
        except Exception as exc:
            logger.error(
                "Error al reservar checkout (user_id=%s, plan_code=%s): %s",
                user_id,
                offer.code.value,
                exc,
            )
            raise PaymentPersistenceError() from exc

    async def _replace_canceled_payment(
        self,
        reserved_payment: Payment,
        *,
        user_id: str,
        offer: PlanOffer,
        now: datetime,
    ) -> Payment:
        assert reserved_payment.id is not None
        outcome: str | None = None
        replacement: Payment | None = None
        try:
            async with self._unit_of_work_factory() as uow:
                await uow.payments.acquire_user_checkout_lock(user_id)
                current = await uow.payments.get_by_id(
                    reserved_payment.id, for_update=True
                )
                if current is None:
                    raise PaymentPersistenceError()

                if current.status is PaymentStatus.SUCCEEDED:
                    outcome = "active"
                elif current.status is PaymentStatus.REVIEW:
                    outcome = "review"
                else:
                    await self._ensure_checkout_eligible(uow, user_id, now)
                    if current.status.is_in_progress:
                        current.mark_canceled(now)
                        await uow.payments.save(current)

                    reusable = await uow.payments.find_reusable_pending(
                        user_id=user_id,
                        plan_code=offer.code,
                        provider=self._provider,
                        created_after=now - self._checkout_ttl,
                    )
                    if reusable is not None:
                        replacement = reusable
                    else:
                        replacement = await uow.payments.create(
                            self._build_payment(
                                user_id=user_id, offer=offer
                            )
                        )
        except (
            ActiveSubscriptionExistsError,
            PaymentReviewInProgressError,
            PaymentPersistenceError,
        ):
            raise
        except Exception as exc:
            outcome = None
            logger.error(
                "Error al reemplazar pago cancelado "
                "(payment_id=%s, user_id=%s): %s",
                reserved_payment.id,
                user_id,
                exc,
            )
            raise PaymentPersistenceError() from exc

        if outcome == "active":
            raise ActiveSubscriptionExistsError()
        if outcome == "review":
            raise PaymentReviewInProgressError()
        assert replacement is not None
        return replacement

    async def _ensure_checkout_eligible(
        self, uow: UnitOfWorkPort, user_id: str, now: datetime
    ) -> None:
        await uow.user_subscriptions.insert_free_if_not_exists(user_id)
        subscription = await uow.user_subscriptions.get_by_user_id(
            user_id, for_update=True
        )
        if subscription is None:
            raise PaymentPersistenceError()

        # revisar esta validacion a futuro (para que un usuario puedo cambiar a un plan mas alto)
        if subscription.is_paid and not subscription.is_expired_at(now):
            raise ActiveSubscriptionExistsError()
        if subscription.is_paid and subscription.is_active:
            # Venció pero nadie persistió la expiración todavía.
            subscription.expire(now)
            await uow.user_subscriptions.save(subscription)

        if await uow.payments.exists_review_for_user(user_id):
            raise PaymentReviewInProgressError()

    def _build_payment(self, *, user_id: str, offer: PlanOffer) -> Payment:
        assert offer.price is not None  # validado en _resolve_paid_offer
        return Payment(
            user_id=user_id,
            plan_code=offer.code,
            amount_centavos=offer.price.amount_centavos,
            # Snapshot: un cambio posterior del catálogo no altera
            # el límite contratado en esta compra (BR-031).
            contracted_invoices_limit=offer.invoices_limit,
            provider=self._provider,
            currency=offer.price.currency,
            status=PaymentStatus.PENDING,
            idempotency_key=f"billscan-checkout-{uuid.uuid4()}",
            metadata={
                "user_id": user_id,
                "plan_code": offer.code.value,
            },
        )

    # ------------------------------------------------------------------
    # Pasos 2 y 3: proveedor + persistencia de la sesión
    # ------------------------------------------------------------------
    async def _create_provider_payment(
        self, payment: Payment, *, now: datetime
    ) -> PaymentCheckoutDto:
        assert payment.id is not None
        assert payment.idempotency_key is not None
        request = PaymentCheckoutMapper.to_provider_request(
            payment, idempotency_key=payment.idempotency_key
        )

        try:
            session = await self._payment_gateway.create_payment(request)
        except PaymentProviderError:
            raise
        except Exception as exc:
            logger.error(
                "Error inesperado del proveedor (payment_id=%s): %s",
                payment.id,
                exc,
            )
            raise PaymentProviderError() from exc

        deferred_error: Exception | None = None
        result_dto: PaymentCheckoutDto | None = None
        try:
            async with self._unit_of_work_factory() as uow:
                current = await uow.payments.get_by_id(
                    payment.id, for_update=True
                )
                if current is None:
                    raise PaymentPersistenceError()
                if current.status is PaymentStatus.SUCCEEDED:
                    deferred_error = ActiveSubscriptionExistsError()
                elif current.status is PaymentStatus.REVIEW:
                    deferred_error = PaymentReviewInProgressError()
                elif current.status is PaymentStatus.CANCELED:
                    logger.error(
                        "El proveedor devolvió sesión para un pago local "
                        "CANCELED (payment_id=%s)",
                        current.id,
                    )
                    deferred_error = PaymentProviderError(
                        error_code="PAYMENT_STATE_INCONSISTENT"
                    )
                elif (
                    current.provider_payment_id is not None
                    and current.provider_payment_id != session.provider_payment_id
                ):
                    # Misma idempotency_key, otro PaymentIntent: no es
                    # seguro activar automáticamente.
                    current.mark_review()
                    await uow.payments.save(current)
                    logger.error(
                        "PaymentIntent distinto para el mismo pago "
                        "(payment_id=%s); pasa a REVIEW",
                        current.id,
                    )
                    deferred_error = PaymentReviewInProgressError()
                else:
                    PaymentCheckoutMapper.apply_provider_session(
                        current, session
                    )
                    await uow.payments.save(current)
                    result_dto = PaymentCheckoutMapper.to_checkout_dto(
                        current
                    )
        except (PaymentPersistenceError, PaymentReviewInProgressError):
            raise
        except Exception as exc:
            logger.error(
                "Error al guardar la sesión de checkout (payment_id=%s): %s",
                payment.id,
                exc,
            )
            raise PaymentPersistenceError() from exc

        if deferred_error is not None:
            raise deferred_error
        assert result_dto is not None
        return result_dto

    # ------------------------------------------------------------------
    # Catálogo
    # ------------------------------------------------------------------
    async def _resolve_paid_offer(self, plan_code: str) -> PlanOffer:
        # Código desconocido o FREE en el request -> 422 (FR-006).
        try:
            code = PlanCode(str(plan_code).strip().lower())
        except (TypeError, ValueError) as exc:
            raise InvalidPlanCodeError() from exc
        if code.is_free:
            raise InvalidPlanCodeError()

        # Código pagado válido pero ausente del catálogo interno -> 500.
        try:
            offer = await self._plan_catalog.get_offer(code)
        except ValueError as exc:
            raise PlanNotFoundInCatalogError() from exc
        except PlanCatalogError:
            raise
        except Exception as exc:
            logger.error("Error al leer el plan %s del catálogo: %s", code, exc)
            raise PlanCatalogError() from exc

        if not offer.is_purchasable or offer.price is None:
            raise PlanNotFoundInCatalogError()
        return offer
