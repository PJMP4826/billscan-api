from typing import Any

import stripe
from stripe.params import PaymentIntentCreateParams

from src.application.dtos.provider_payment_request_dto import (
    ProviderPaymentRequestDto,
)
from src.application.dtos.provider_payment_session_dto import (
    ProviderPaymentSessionDto,
)
from src.config.logger import logger
from src.domain.enums.payment_provider import PaymentProvider
from src.domain.errors.payment_error import PaymentProviderError
from src.domain.ports.payment_gateway_port import PaymentGatewayPort

# Errores en los que Stripe rechazó la petición sin crear el PaymentIntent:
# el pago local puede marcarse FAILED sin riesgo de duplicar un cobro.
_DEFINITIVE_ERRORS = (
    stripe.InvalidRequestError,
    stripe.AuthenticationError,
    stripe.PermissionError,
    stripe.CardError,
    stripe.APIConnectionError,
    stripe.APIError,
    stripe.RateLimitError,
    stripe.IdempotencyError,
)


def _sanitize(value: Any, max_length: int = 500) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    return " ".join(value.split())[:max_length]


class StripeGateway(PaymentGatewayPort):
    """Adaptador Stripe de `PaymentGatewayPort` (SDK 17.2.0).

    Usa `StripeClient` (patrón vigente del SDK) en lugar del patrón legacy
    global `stripe.PaymentIntent.create_async` que menciona la spec: es la
    misma operación (`client.v1.payment_intents.create_async`) sin mutar
    estado global (`stripe.api_key`).

    Solo este adaptador conoce tipos de Stripe. Devuelve referencias opacas
    y traduce los errores del SDK a errores de dominio definitivos o
    ambiguos. Nunca loguea `client_secret` (checkout_token) ni la llave.
    """

    def __init__(
        self,
        secret_key: str,
        *,
        api_version: str | None = None,
    ) -> None:
        if not secret_key or not secret_key.strip():
            raise RuntimeError(
                "Falta configurar stripe_secret_key (STRIPE_SECRET_KEY) "
                "para usar el adaptador de Stripe."
            )
        client = stripe.StripeClient(
            secret_key.strip(),
            stripe_version=api_version or None,
            # Reintentos del SDK seguros gracias a la idempotency_key.
            max_network_retries=2,
        )
        self._client = client

    async def create_payment(
        self, request: ProviderPaymentRequestDto
    ) -> ProviderPaymentSessionDto:
        params = PaymentIntentCreateParams(
            amount=request.amount_centavos,
            currency=request.currency,
            automatic_payment_methods={"enabled": True},
            description=f"BillScan {request.plan_code.value}",
            metadata=dict(request.metadata),
        )
        try:
            intent = await self._client.v1.payment_intents.create_async(
                params=params,
                options={"idempotency_key": request.idempotency_key},
            )
        except _DEFINITIVE_ERRORS as exc:
            raise PaymentProviderError(
                error_code=_sanitize(exc.code, 100),
                details={"failure_message": _sanitize(str(exc))},
            ) from exc
        except stripe.StripeError as exc:
            # Error del SDK no clasificado: se trata como ambiguo para no
            # marcar FAILED un pago que pudo crearse en Stripe.
            raise PaymentProviderError(
                error_code=_sanitize(exc.code, 100),
                details={"failure_message": _sanitize(str(exc))},
            ) from exc

        provider_payment_id = intent.id
        checkout_token = intent.client_secret
        if not provider_payment_id or not checkout_token:
            logger.error(
                "Stripe devolvió un PaymentIntent incompleto " "(payment_id=%s)",
                request.payment_id,
            )
            raise PaymentProviderError(
                error_code="INCOMPLETE_PAYMENT_INTENT",
                details={
                    "failure_message": "Respuesta incompleta del proveedor."
                },
            )

        logger.info(
            "PaymentIntent creado (payment_id=%s, plan_code=%s)",
            request.payment_id,
            request.plan_code.value,
        )
        return ProviderPaymentSessionDto(
            provider=PaymentProvider.STRIPE,
            provider_payment_id=provider_payment_id,
            checkout_token=checkout_token,
        )
