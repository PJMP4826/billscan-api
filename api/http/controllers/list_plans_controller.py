from fastapi import status
from fastapi.responses import JSONResponse

from src.bootstraps.use_cases_bootstrap import get_list_plans_use_case


class ListPlansController:
    """Devuelve el catálogo de planes disponible para la UI y la landing."""

    def __init__(self) -> None:
        self._use_case = get_list_plans_use_case()

    async def handle(self) -> JSONResponse:
        plans = await self._use_case.execute()
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={
                "status": 200,
                "data": {
                    "plans": [plan.to_dict() for plan in plans],
                },
            },
        )
