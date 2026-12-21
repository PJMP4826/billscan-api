import json
from collections.abc import Mapping

import stripe
from pydantic import ValidationError

from src.application.dtos.payment_webhook_event_dto import PaymentWebhookEventDto
from src.config.logger import logger
from src.domain.errors.payment_error import PaymentWebhookPayloadInvalidError
from src.domain.ports.payment_webhook_handler_port import (
    PaymentWebhookHandlerPort,
)
from src.infrastructure.mappers.stripe_webhook_mapper import StripeWebhookMapper
from src.infrastructure.schemas.stripe_schemas import StripeWebhookEvent


class StripeWebhookHandler(PaymentWebhookHandlerPort):
    """Verifica la firma y normaliza webhooks snapshot de Stripe.

    La spec y el contrato fijan eventos snapshot (`data.object`), por lo
    que el destino en Stripe debe configurarse como Snapshot, no Thin
    (aunque Stripe hoy recomienda Thin para integraciones nuevas).

    La verificación usa el body crudo exacto y el secreto `whsec_` del
    destino, con la tolerancia de timestamp por defecto del SDK (300 s).
    """

    def __init__(self, webhook_secret: str) -> None:
        if not webhook_secret or not webhook_secret.strip():
            raise RuntimeError(
                "Falta configurar stripe_webhook_secret "
                "(STRIPE_WEBHOOK_SECRET) para procesar webhooks de Stripe."
            )
        self._webhook_secret = webhook_secret.strip()

    async def verify_signature(
        self, headers: Mapping[str, str], raw_body: bytes
    ) -> bool:
        signature = None
        for key, value in headers.items():
            if key.lower() == "stripe-signature":
                signature = value
                break
        if not signature:
            return False
        try:
            stripe.Webhook.construct_event(
                raw_body, signature, self._webhook_secret
            )
        except stripe.SignatureVerificationError:
            return False
        except ValueError as exc:
            # Body que ni siquiera es JSON: no es un problema de firma.
            raise PaymentWebhookPayloadInvalidError() from exc
        return True

    async def parse_event(self, raw_body: bytes) -> PaymentWebhookEventDto:
        try:
            raw_payload = json.loads(raw_body)
        except (TypeError, ValueError) as exc:
            raise PaymentWebhookPayloadInvalidError() from exc
        if not isinstance(raw_payload, dict):
            raise PaymentWebhookPayloadInvalidError()

        try:
            event = StripeWebhookEvent.model_validate(raw_payload)
        except ValidationError as exc:
            logger.warning(
                "Payload de webhook Stripe con forma inesperada: %s",
                exc.errors()[:3],
            )
            raise PaymentWebhookPayloadInvalidError() from exc

        dto = StripeWebhookMapper.to_webhook_event(event)
        # Auditoría con el payload completo tal como llegó; el schema
        # tipado descarta campos extra y `model_dump` los perdería.
        dto.payload = raw_payload
        return dto
