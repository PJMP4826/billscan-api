from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone

from src.application.dtos.payment_webhook_event_dto import PaymentWebhookEventDto
from src.application.mappers.payment_webhook_mapper import PaymentWebhookMapper
from src.config.logger import logger
from src.domain.entities.payment import Payment
from src.domain.entities.payment_event import PaymentEvent
from src.domain.enums.payment_environment import PaymentEnvironment
from src.domain.enums.payment_event_kind import PaymentEventKind
from src.domain.enums.payment_event_outcome import PaymentEventOutcome
from src.domain.enums.payment_status import PaymentStatus
from src.domain.errors.payment_error import (
    PaymentWebhookPayloadInvalidError,
    PaymentWebhookProcessingFailedError,
    PaymentWebhookSignatureInvalidError,
)
from src.domain.ports.payment_webhook_handler_port import (
    PaymentWebhookHandlerPort,
)
from src.domain.ports.unit_of_work_port import UnitOfWorkPort
from src.domain.services.period_calculator import PeriodCalculator


@dataclass(frozen=True)
class WebhookResult:
    outcome: PaymentEventOutcome
    duplicate: bool = False


class HandleStripeWebhookUseCase:
    """Procesa webhooks de pago de forma idempotente y transaccional.

    Reglas (contrato `contracts/stripe-webhooks.md`):

    - Firma inválida -> 400, no se persiste nada.
    - El evento se inserta en `payment_events` en la MISMA transacción que
      sus efectos: o se confirma todo o se responde 500 y Stripe reintenta.
      Duplicado `(provider, provider_event_id)` -> 200 sin efectos.
    - `livemode`/entorno distinto al configurado -> 200, se registra como
      IGNORED y no se aplican efectos.
    - Evento desconocido (incluidos `charge.refunded` y
      `charge.dispute.created`) -> 200 IGNORED, sin revocación automática.
    - `succeeded` activa la suscripción, copia el snapshot
      `contracted_invoices_limit` del pago y fija `first_paid_at` una vez.
    - Un `succeeded` que no se puede activar con seguridad (monto/moneda
      distintos, usuario ya con plan activo por otro pago, pago sin
      usuario) pasa el pago a REVIEW: no activa, no fija `first_paid_at`
      y bloquea nuevos checkouts hasta que soporte lo resuelva fuera de
      la API. La spec no define el disparador de REVIEW; esta es la
      interpretación implementada (ver README de la Fase 4).
    - Eventos fuera de orden no retroceden estados terminales.
    """

    def __init__(
        self,
        unit_of_work_factory: Callable[[], UnitOfWorkPort],
        webhook_handler: PaymentWebhookHandlerPort,
        period_calculator: PeriodCalculator,
        *,
        expected_environment: PaymentEnvironment,
    ) -> None:
        self._unit_of_work_factory = unit_of_work_factory
        self._webhook_handler = webhook_handler
        self._period_calculator = period_calculator
        self._expected_environment = expected_environment

    async def execute(
        self,
        *,
        headers: Mapping[str, str],
        raw_body: bytes,
        now: datetime | None = None,
    ) -> WebhookResult:
        resolved_now = now if now is not None else datetime.now(timezone.utc)

        # 1. Firma sobre el body crudo, antes de confiar en el payload.
        try:
            valid = await self._webhook_handler.verify_signature(
                headers, raw_body
            )
        except PaymentWebhookPayloadInvalidError:
            raise
        except Exception as exc:
            logger.warning("No se pudo verificar la firma del webhook: %s", exc)
            raise PaymentWebhookSignatureInvalidError() from exc
        if not valid:
            raise PaymentWebhookSignatureInvalidError()

        # 2. Parseo/normalización (tipos del proveedor fuera del dominio).
        try:
            dto = await self._webhook_handler.parse_event(raw_body)
        except PaymentWebhookPayloadInvalidError:
            raise
        except Exception as exc:
            raise PaymentWebhookPayloadInvalidError() from exc

        # 3. Persistencia + efectos en una sola transacción.
        try:
            return await self._process(dto, now=resolved_now)
        except (
            PaymentWebhookSignatureInvalidError,
            PaymentWebhookPayloadInvalidError,
            PaymentWebhookProcessingFailedError,
        ):
            raise
        except Exception as exc:
            logger.error(
                "Fallo procesando webhook (provider_event_id=%s, type=%s): %s",
                dto.provider_event_id,
                dto.event_type,
                exc,
            )
            raise PaymentWebhookProcessingFailedError() from exc

    async def _process(
        self, dto: PaymentWebhookEventDto, *, now: datetime
    ) -> WebhookResult:
        async with self._unit_of_work_factory() as uow:
            event = PaymentWebhookMapper.to_domain_event(dto)
            event, created = await uow.payment_events.insert_if_not_exists(event)
            if not created:
                logger.info(
                    "Webhook duplicado ignorado (provider_event_id=%s, type=%s)",
                    dto.provider_event_id,
                    dto.event_type,
                )
                return WebhookResult(
                    outcome=event.outcome, duplicate=True
                )

            if dto.environment is not self._expected_environment:
                logger.warning(
                    "Webhook con entorno distinto ignorado "
                    "(provider_event_id=%s, type=%s, environment=%s, "
                    "expected=%s)",
                    dto.provider_event_id,
                    dto.event_type,
                    dto.environment.value,
                    self._expected_environment.value,
                )
                return await self._finish(uow, event, ignored=True, now=now)

            if dto.kind is PaymentEventKind.UNKNOWN:
                return await self._finish(uow, event, ignored=True, now=now)

            payment = await self._find_payment(uow, dto)
            if payment is None:
                logger.warning(
                    "Webhook sin pago asociado ignorado "
                    "(provider_event_id=%s, type=%s)",
                    dto.provider_event_id,
                    dto.event_type,
                )
                return await self._finish(uow, event, ignored=True, now=now)

            event.payment_id = payment.id

            if (
                payment.last_event_at is not None
                and dto.occurred_at < payment.last_event_at
            ):
                logger.info(
                    "Webhook fuera de orden ignorado (payment_id=%s, type=%s)",
                    payment.id,
                    dto.event_type,
                )
                return await self._finish(uow, event, ignored=True, now=now)

            applied = await self._apply(uow, payment, dto)
            if applied:
                await uow.payments.save(payment)
            return await self._finish(uow, event, ignored=not applied, now=now)

    async def _find_payment(
        self, uow: UnitOfWorkPort, dto: PaymentWebhookEventDto
    ) -> Payment | None:
        if dto.provider_payment_id:
            payment = await uow.payments.find_by_provider_payment_id(
                dto.provider, dto.provider_payment_id, for_update=True
            )
            if payment is not None:
                return payment

        # Fallback por metadata.payment_id (DEC-022): la respuesta de
        # creación del PaymentIntent se pudo perder, pero el webhook trae
        # la metadata firmada. Solo se acepta si el pago aún no tiene otro
        # PaymentIntent asociado.
        if dto.payment_id is not None:
            payment = await uow.payments.get_by_id(
                dto.payment_id, for_update=True
            )
            if payment is None or payment.provider is not dto.provider:
                return None
            if (
                payment.provider_payment_id is not None
                and dto.provider_payment_id is not None
                and payment.provider_payment_id != dto.provider_payment_id
            ):
                logger.error(
                    "Metadata apunta a un pago con otro PaymentIntent "
                    "(payment_id=%s)",
                    payment.id,
                )
                return None
            if dto.provider_payment_id and payment.provider_payment_id is None:
                payment.attach_provider_payment(
                    provider_payment_id=dto.provider_payment_id,
                    checkout_token=payment.checkout_token,
                )
            return payment
        return None

    async def _apply(
        self, uow: UnitOfWorkPort, payment: Payment, dto: PaymentWebhookEventDto
    ) -> bool:
        """Aplica el evento; devuelve True si hubo efecto de negocio."""
        if dto.kind is PaymentEventKind.PAYMENT_SUCCEEDED:
            return await self._apply_succeeded(uow, payment, dto)
        if dto.kind is PaymentEventKind.PAYMENT_FAILED:
            return payment.mark_failed(
                dto.occurred_at,
                failure_code=dto.failure_code,
                failure_message=dto.failure_message,
                event_occurred_at=dto.occurred_at,
            )
        if dto.kind is PaymentEventKind.PAYMENT_CANCELED:
            return payment.mark_canceled(
                dto.occurred_at, event_occurred_at=dto.occurred_at
            )
        if dto.kind is PaymentEventKind.PAYMENT_REVIEW:
            return payment.mark_review(event_occurred_at=dto.occurred_at)
        return False

    async def _apply_succeeded(
        self, uow: UnitOfWorkPort, payment: Payment, dto: PaymentWebhookEventDto
    ) -> bool:
        if payment.status is PaymentStatus.SUCCEEDED:
            return False
        if payment.status in (PaymentStatus.CANCELED, PaymentStatus.REVIEW):
            # Dinero confirmado sobre un pago terminal: no se reactiva ni
            # se activa; queda para soporte (log de alerta).
            logger.error(
                "payment_intent.succeeded sobre pago %s en estado %s; "
                "requiere revisión manual de soporte",
                payment.id,
                payment.status.value,
            )
            return False

        confirmed_at = dto.confirmed_at or dto.occurred_at

        amount_matches = (
            dto.amount_centavos is not None
            and dto.amount_centavos == payment.amount_centavos
            and (dto.currency or "").lower() == payment.currency
        )
        if not amount_matches or payment.user_id is None:
            logger.error(
                "Pago confirmado no activable (payment_id=%s, "
                "amount_matches=%s, has_user=%s); pasa a REVIEW",
                payment.id,
                amount_matches,
                payment.user_id is not None,
            )
            return self._to_review(payment, dto)

        assert payment.user_id is not None
        await uow.user_subscriptions.insert_free_if_not_exists(payment.user_id)
        subscription = await uow.user_subscriptions.get_by_user_id(
            payment.user_id, for_update=True
        )
        if subscription is None:
            return self._to_review(payment, dto)
        if subscription.is_paid and not subscription.is_expired_at(confirmed_at):
            # Ya activó otro pago: este cobro no debe pisar el periodo.
            logger.error(
                "Pago confirmado con suscripción ya activa "
                "(payment_id=%s, user_id=%s); pasa a REVIEW",
                payment.id,
                payment.user_id,
            )
            return self._to_review(payment, dto)

        period_start, period_end = self._period_calculator.calculate(
            confirmed_at
        )
        if not payment.mark_succeeded(
            period_start,
            period_end,
            confirmed_at,
            event_occurred_at=dto.occurred_at,
        ):
            return False

        subscription.activate_paid(
            plan_code=payment.plan_code,
            period_start=period_start,
            period_end=period_end,
            confirmed_at=confirmed_at,
            contracted_invoices_limit=payment.contracted_invoices_limit,
        )
        await uow.user_subscriptions.save(subscription)
        logger.info(
            "Suscripción activada (payment_id=%s, user_id=%s, plan_code=%s)",
            payment.id,
            payment.user_id,
            payment.plan_code.value,
        )
        return True

    @staticmethod
    def _to_review(payment: Payment, dto: PaymentWebhookEventDto) -> bool:
        # mark_review solo transiciona desde PENDING/PROCESSING. Un FAILED
        # que luego se confirma con datos inconsistentes queda FAILED y el
        # evento como IGNORED, con el log de alerta ya emitido.
        return payment.mark_review(event_occurred_at=dto.occurred_at)

    @staticmethod
    async def _finish(
        uow: UnitOfWorkPort,
        event: PaymentEvent,
        *,
        ignored: bool,
        now: datetime,
    ) -> WebhookResult:
        if ignored:
            event.mark_ignored(now)
        else:
            event.mark_processed(now)
        await uow.payment_events.save(event)
        return WebhookResult(outcome=event.outcome)
