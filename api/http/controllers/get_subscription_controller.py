from fastapi import status
from fastapi.responses import JSONResponse

from src.bootstraps.use_cases_bootstrap import get_get_subscription_use_case
from src.domain.value_objects.user_id import UserId


class GetSubscriptionController:
    """Devuelve el plan, estado, fechas y consumo del usuario autenticado."""

    def __init__(self) -> None:
        self._use_case = get_get_subscription_use_case()

    async def handle(self, user_id: UserId) -> JSONResponse:
        result = await self._use_case.execute(user_id)
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={
                "status": 200,
                "data": result.to_dict(),
            },
        )
