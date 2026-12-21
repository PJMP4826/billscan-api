from typing import Any, Dict, Optional

from src.shared.errors.base_exception import (
    BaseAppException,
    UnprocessableEntityError,
)


class InvalidPlanCodeError(UnprocessableEntityError):
    """El código no corresponde a un plan pagado válido."""

    default_error_code = "INVALID_PLAN_CODE"

    def __init__(
        self,
        message: str = "El plan seleccionado no es válido.",
        *,
        error_code: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            message, error_code=error_code, details=details, **kwargs
        )


class PlanNotFoundInCatalogError(BaseAppException):
    """El plan pagado falta en el catálogo interno."""

    default_error_code = "PLAN_NOT_FOUND_IN_CATALOG"

    def __init__(
        self,
        message: str = "El plan no existe en el catálogo interno.",
        *,
        error_code: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            message, error_code=error_code, details=details, **kwargs
        )


class PlanCatalogError(BaseAppException):
    """El catálogo de planes es inválido o no está disponible."""

    default_error_code = "PLAN_CATALOG_ERROR"

    def __init__(
        self,
        message: str = "El catálogo de planes no está disponible.",
        *,
        error_code: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            message, error_code=error_code, details=details, **kwargs
        )
