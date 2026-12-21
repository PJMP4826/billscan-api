from typing import Any, Dict, Optional

from src.shared.errors.base_exception import ConflictError, ForbiddenError


class RfcFreeTrialUnavailableError(ConflictError):
    """El RFC ya está reclamado por otra cuenta del plan gratuito."""

    default_error_code = "RFC_FREE_TRIAL_UNAVAILABLE"

    def __init__(
        self,
        message: str = (
            "Este RFC ya fue utilizado en una prueba gratuita. "
            "Suscríbete para facturar con este RFC."
        ),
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


class RfcChangeRequiresSubscriptionError(ForbiddenError):
    """El usuario gratuito ya facturó y no puede cambiar de RFC sin pagar."""

    default_error_code = "RFC_CHANGE_REQUIRES_SUBSCRIPTION"

    def __init__(
        self,
        message: str = (
            "Ya facturaste con tu RFC de prueba gratuita. "
            "Suscríbete para cambiarlo."
        ),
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
