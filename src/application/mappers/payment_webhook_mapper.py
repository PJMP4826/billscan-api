from src.application.dtos.payment_webhook_event_dto import PaymentWebhookEventDto
from src.domain.entities.payment_event import PaymentEvent


class PaymentWebhookMapper:
    """Traduce el evento normalizado de aplicación a entidad de dominio."""

    @staticmethod
    def to_domain_event(dto: PaymentWebhookEventDto) -> PaymentEvent:
        return PaymentEvent(
            provider_event_id=dto.provider_event_id,
            provider=dto.provider,
            event_type=dto.event_type,
            occurred_at=dto.occurred_at,
            environment=dto.environment,
            payload=dto.payload,
            payment_id=dto.payment_id,
        )
