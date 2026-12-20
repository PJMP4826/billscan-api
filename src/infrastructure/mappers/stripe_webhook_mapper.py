from datetime import datetime, timezone
from typing import Any

from src.application.dtos.payment_webhook_event_dto import PaymentWebhookEventDto
from src.domain.enums.payment_environment import PaymentEnvironment
from src.domain.enums.payment_event_kind import PaymentEventKind
from src.domain.enums.payment_provider import PaymentProvider
from src.infrastructure.schemas.stripe_schemas import (
    StripePaymentEventType,
    StripeWebhookEvent,
)


class StripeWebhookMapper:
    """Mapea schemas Pydantic de Stripe al evento genérico de aplicación."""

    _KIND_BY_EVENT_TYPE = {
        "payment_intent.succeeded": PaymentEventKind.PAYMENT_SUCCEEDED,
        "payment_intent.payment_failed": PaymentEventKind.PAYMENT_FAILED,
        "payment_intent.canceled": PaymentEventKind.PAYMENT_CANCELED,
    }

    @classmethod
    def to_event_kind(
        cls, event_type: str | StripePaymentEventType | None
    ) -> PaymentEventKind:
        """Traduce el tipo crudo de Stripe a un tipo de dominio."""

        if isinstance(event_type, StripePaymentEventType):
            managed = event_type
        else:
            managed = StripePaymentEventType.from_provider_type(event_type)
        if managed is None:
            return PaymentEventKind.UNKNOWN
        return cls._KIND_BY_EVENT_TYPE.get(managed.value, PaymentEventKind.UNKNOWN)

    @classmethod
    def to_webhook_event(cls, event: StripeWebhookEvent) -> PaymentWebhookEventDto:
        """Convierte un evento de Stripe en el DTO normalizado de aplicación."""

        kind = cls.to_event_kind(event.type)
        occurred_at = datetime.fromtimestamp(event.created, tz=timezone.utc)
        environment = (
            PaymentEnvironment.LIVE if event.livemode else PaymentEnvironment.TEST
        )

        provider_payment_id: str | None = None
        payment_id: int | None = None
        amount_centavos: int | None = None
        currency: str | None = None
        failure_code: str | None = None
        failure_message: str | None = None
        confirmed_at: datetime | None = None

        if kind is not PaymentEventKind.UNKNOWN:
            payload_object = event.data.object # type: ignore
            provider_payment_id = cls._as_non_empty_str(payload_object.get("id")) # type: ignore
            amount_centavos = cls._as_positive_int(payload_object.get("amount")) # type: ignore
            currency = cls._as_currency(payload_object.get("currency")) # type: ignore

            metadata = payload_object.get("metadata") # type: ignore
            if isinstance(metadata, dict):
                payment_id = cls._parse_payment_id(metadata.get("payment_id")) # type: ignore

            last_error = payload_object.get("last_payment_error") # type: ignore
            if isinstance(last_error, dict):
                failure_code = cls._sanitize_text(last_error.get("code"), 100) # type: ignore
                failure_message = cls._sanitize_text(last_error.get("message"), 500) # type: ignore

            if kind is PaymentEventKind.PAYMENT_SUCCEEDED:
                confirmed_at = occurred_at

        return PaymentWebhookEventDto(
            provider=PaymentProvider.STRIPE,
            provider_event_id=event.id,
            event_type=event.type,
            kind=kind,
            occurred_at=occurred_at,
            environment=environment,
            provider_payment_id=provider_payment_id,
            payment_id=payment_id,
            confirmed_at=confirmed_at,
            amount_centavos=amount_centavos,
            currency=currency,
            failure_code=failure_code,
            failure_message=failure_message,
            payload=event.model_dump(mode="json"), # type: ignore
        )

    @staticmethod
    def _as_non_empty_str(value: Any) -> str | None:
        if not isinstance(value, str):
            return None
        normalized = value.strip()
        return normalized or None

    @staticmethod
    def _as_positive_int(value: Any) -> int | None:
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            return None
        return value

    @staticmethod
    def _as_currency(value: Any) -> str | None:
        if not isinstance(value, str):
            return None
        normalized = value.strip().lower()
        return normalized or None

    @staticmethod
    def _parse_payment_id(value: Any) -> int | None:
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value if value > 0 else None
        if isinstance(value, str):
            normalized = value.strip()
            if normalized.isdigit():
                parsed = int(normalized)
                return parsed if parsed > 0 else None
        return None

    @staticmethod
    def _sanitize_text(value: Any, max_length: int) -> str | None:
        if not isinstance(value, str):
            return None
        normalized = " ".join(value.split())
        if not normalized:
            return None
        return normalized[:max_length]
