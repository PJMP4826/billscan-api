from __future__ import annotations

from enum import Enum


class BillingFailureReason(str, Enum):
    """Motivo de negocio por el que el portal no timbró el CFDI.

    Es la única fuente de fallos "mostrables" al usuario: los códigos de
    infraestructura (``BROWSER_*``, ``BILLING_*``, etc.) nunca son miembros
    de este enum, por lo que la pertenencia discrimina un fallo de negocio
    de un fallo operativo.
    """

    RECEIPT_EXPIRED = "RECEIPT_EXPIRED"
    RECEIPT_ALREADY_INVOICED = "RECEIPT_ALREADY_INVOICED"
    DATA_MISMATCH = "DATA_MISMATCH"
    MISSING_DATA = "MISSING_DATA"
    PORTAL_UNAVAILABLE = "PORTAL_UNAVAILABLE"
    CAPTCHA_UNRESOLVED = "CAPTCHA_UNRESOLVED"
    PORTAL_ERROR = "PORTAL_ERROR"
    NOT_INVOICED = "NOT_INVOICED"
    OTHER = "OTHER"

    @classmethod
    def from_code(
        cls, code: str | BillingFailureReason | None
    ) -> BillingFailureReason | None:
        """Resuelve un `billing_error_code` a un motivo de negocio.

        Devuelve ``None`` para códigos de infraestructura (o desconocidos),
        que es exactamente la señal que usa el dominio para ocultar el
        mensaje al usuario.
        """
        if isinstance(code, cls):
            return code
        if not code:
            return None
        try:
            return cls(code.strip().upper())
        except (AttributeError, ValueError):
            return None
