from typing import Any

import stripe
from stripe.params import PaymentIntentCreateParams

from src.application.dtos.provider_payment_request_dto import (
    ProviderPaymentRequestDto,
)
from src.application.dtos.provider_payment_session_dto import (
    ProviderPaymentSessionDto,
)
from src.application.dtos.provider_payment_status_dto import (
    ProviderPaymentStatusDto,
)
from src.config.logger import logger
from src.domain.enums.payment_provider import PaymentProvider
from src.domain.enums.provider_payment_state import ProviderPaymentState
from src.domain.errors.payment_error import PaymentProviderError
from src.domain.ports.payment_gateway_port import PaymentGatewayPort

_STRIPE_STATUS_STATES = {
    "succeeded": ProviderPaymentState.SUCCEEDED,
    "canceled": ProviderPaymentState.CANCELED,
    "processing": ProviderPaymentState.IN_PROGRESS,
    "requires_action": ProviderPaymentState.IN_PROGRESS,
    "requires_capture": ProviderPaymentState.IN_PROGRESS,
    "requires_confirmation": ProviderPaymentState.IN_PROGRESS,
    "requires_payment_method": ProviderPaymentState.IN_PROGRESS,
}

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

    async def retrieve_payment(
        self, provider_payment_id: str
    ) -> ProviderPaymentStatusDto:
        if (
            not isinstance(provider_payment_id, str)
            or not provider_payment_id.strip()
        ):
            raise PaymentProviderError(
                error_code="INVALID_PROVIDER_PAYMENT_ID"
            )
        try:
            intent = await self._client.v1.payment_intents.retrieve_async(
                provider_payment_id.strip()
            )
        except _DEFINITIVE_ERRORS as exc:
            raise PaymentProviderError(
                error_code=_sanitize(exc.code, 100),
                details={"failure_message": _sanitize(str(exc))},
            ) from exc
        except stripe.StripeError as exc:
            raise PaymentProviderError(
                error_code=_sanitize(exc.code, 100),
                details={"failure_message": _sanitize(str(exc))},
            ) from exc

        provider_intent_id = getattr(intent, "id", None)
        status = getattr(intent, "status", None)
        amount_centavos = getattr(intent, "amount", None)
        currency = getattr(intent, "currency", None)
        state = _STRIPE_STATUS_STATES.get(str(status).lower()) if status else None
        if (
            provider_intent_id != provider_payment_id.strip()
            or state is None
            or isinstance(amount_centavos, bool)
            or not isinstance(amount_centavos, int)
            or amount_centavos <= 0
            or not isinstance(currency, str)
            or not currency.strip()
        ):
            logger.error(
                "Stripe devolvió un PaymentIntent incompleto o con estado "
                "desconocido (payment_id=%s, state=%s)",
                provider_payment_id,
                state.value if state is not None else status,
            )
            raise PaymentProviderError(
                error_code="INCOMPLETE_PAYMENT_INTENT",
                details={
                    "failure_message": "Respuesta incompleta del proveedor."
                },
            )

        return ProviderPaymentStatusDto(
            provider=PaymentProvider.STRIPE,
            provider_payment_id=provider_intent_id,
            state=state,
            amount_centavos=amount_centavos,
            currency=currency.strip().lower(),
        )
