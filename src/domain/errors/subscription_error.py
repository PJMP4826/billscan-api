from typing import Any, Dict, Optional

from src.shared.errors.base_exception import (
    BaseAppException,
    ConflictError,
    ForbiddenError,
)


class SubscriptionExpiredError(ForbiddenError):
    """El usuario ya pagó alguna vez y no tiene un plan pagado activo."""

    default_error_code = "SUBSCRIPTION_EXPIRED"

    def __init__(
        self,
        message: str = "Tu suscripción venció. Suscríbete para continuar.",
        *,
        error_code: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            message,
            error_code=error_code,
            details=details or {"requires_subscription": True},
            **kwargs,
        )


class ActiveSubscriptionExistsError(ConflictError):
    """El usuario ya cuenta con un plan pagado activo."""

    default_error_code = "ACTIVE_SUBSCRIPTION_EXISTS"

    def __init__(
        self,
        message: str = "Ya tienes una suscripción activa.",
        *,
        error_code: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            message, error_code=error_code, details=details, **kwargs
        )


class SubscriptionReadError(BaseAppException):
    """No se pudo leer la suscripción del usuario."""

    default_error_code = "SUBSCRIPTION_READ_ERROR"

    def __init__(
        self,
        message: str = "No fue posible leer la suscripción del usuario.",
        *,
        error_code: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            message, error_code=error_code, details=details, **kwargs
        )
