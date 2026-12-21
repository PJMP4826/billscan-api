from fastapi import status
from fastapi.responses import JSONResponse

from api.http.requests.create_checkout_request import CreateCheckoutRequest
from src.bootstraps.use_cases_bootstrap import get_create_checkout_use_case
from src.domain.value_objects.user_id import UserId


class CreateCheckoutController:
    """Crea o reutiliza el pago pendiente de un plan pagado.

    `checkout_token` solo se devuelve al usuario dueño del pago y nunca
    se registra en logs.
    """

    def __init__(self) -> None:
        self._use_case = get_create_checkout_use_case()

    async def handle(
        self, user_id: UserId, request_data: CreateCheckoutRequest
    ) -> JSONResponse:
        result = await self._use_case.execute(
            user_id=user_id,
            plan_code=request_data.plan_code,
        )
        return JSONResponse(
            status_code=status.HTTP_201_CREATED,
            content={
                "status": 201,
                "data": {
                    "payment_id": result.payment_id,
                    "plan_code": result.plan_code.value,
                    "amount_centavos": result.amount_centavos,
                    "currency": result.currency,
                    "status": result.status.value,
                    "provider_payment_id": result.provider_payment_id,
                    "checkout_token": result.checkout_token,
                },
            },
        )
