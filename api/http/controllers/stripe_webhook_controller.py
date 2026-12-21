"""
StripeWebhookController — puerta de entrada HTTP de webhooks de Stripe.

Solo transporte: extrae el body crudo (bytes exactos para verificar la
firma) y las cabeceras, y delega firma, idempotencia y efectos al caso
de uso. No declara modelo de body: parsear/reformatear el JSON antes de
verificar la firma la invalidaría.

Respuestas según contrato: 200 {"received": true} para evento aplicado,
duplicado, desconocido o con livemode distinto; 400 firma/payload
inválido; 500 fallo transitorio para que Stripe reintente. Los errores
de dominio los traduce el handler global de excepciones.
"""

from fastapi import Request, status
from fastapi.responses import JSONResponse

from src.bootstraps.use_cases_bootstrap import (
    get_handle_stripe_webhook_use_case,
)


class StripeWebhookController:
    def __init__(self) -> None:
        self._use_case = get_handle_stripe_webhook_use_case()

    async def handle(self, request: Request) -> JSONResponse:
        raw_body = await request.body()
        headers = {k.lower(): v for k, v in request.headers.items()}
        await self._use_case.execute(headers=headers, raw_body=raw_body)
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={"received": True},
        )
