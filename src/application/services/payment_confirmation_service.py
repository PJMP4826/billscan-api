from datetime import datetime

from src.config.logger import logger
from src.domain.entities.payment import Payment
from src.domain.enums.payment_status import PaymentStatus
from src.domain.ports.unit_of_work_port import UnitOfWorkPort
from src.domain.services.period_calculator import PeriodCalculator


class PaymentConfirmationService:
    """Confirma un pago succeeded y activa la suscripción de forma segura."""

    def __init__(self, period_calculator: PeriodCalculator) -> None:
        self._period_calculator = period_calculator

    async def confirm_succeeded(
        self,
        uow: UnitOfWorkPort,
        payment: Payment,
        *,
        amount_centavos: int | None,
        currency: str | None,
        confirmed_at: datetime,
        event_occurred_at: datetime | None = None,
    ) -> bool:
        """Aplica una confirmación; devuelve True si hubo efecto de negocio."""

        if payment.status is PaymentStatus.SUCCEEDED:
            return False
        if payment.status in (PaymentStatus.CANCELED, PaymentStatus.REVIEW):
            logger.error(
                "Pago succeeded sobre pago %s en estado %s; "
                "requiere revisión manual de soporte",
                payment.id,
                payment.status.value,
            )
            return False

        amount_matches = (
            amount_centavos is not None
            and amount_centavos == payment.amount_centavos
            and (currency or "").lower() == payment.currency
        )
        if not amount_matches or payment.user_id is None:
            logger.error(
                "Pago confirmado no activable (payment_id=%s, "
                "amount_matches=%s, has_user=%s); pasa a REVIEW",
                payment.id,
                amount_matches,
                payment.user_id is not None,
            )
            return payment.mark_review(event_occurred_at=event_occurred_at)

        await uow.user_subscriptions.insert_free_if_not_exists(payment.user_id)
        subscription = await uow.user_subscriptions.get_by_user_id(
            payment.user_id, for_update=True
        )
        if subscription is None:
            return payment.mark_review(event_occurred_at=event_occurred_at)
        if subscription.is_paid and not subscription.is_expired_at(confirmed_at):
            logger.error(
                "Pago confirmado con suscripción ya activa "
                "(payment_id=%s, user_id=%s); pasa a REVIEW",
                payment.id,
                payment.user_id,
            )
            return payment.mark_review(event_occurred_at=event_occurred_at)

        period_start, period_end = self._period_calculator.calculate(
            confirmed_at
        )
        if not payment.mark_succeeded(
            period_start,
            period_end,
            confirmed_at,
            event_occurred_at=event_occurred_at,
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
