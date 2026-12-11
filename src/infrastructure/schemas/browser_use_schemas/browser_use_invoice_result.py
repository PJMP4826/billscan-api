from enum import Enum

from pydantic import BaseModel, Field


class CodigoMotivo(str, Enum):
    """Categoría de fallo reportada por el agente de Browser Use."""

    TICKET_VENCIDO = "ticket_vencido"
    TICKET_YA_FACTURADO = "ticket_ya_facturado"
    DATOS_NO_COINCIDEN = "datos_no_coinciden"
    DATOS_FALTANTES = "datos_faltantes"
    PORTAL_NO_DISPONIBLE = "portal_no_disponible"
    CAPTCHA_NO_RESUELTO = "captcha_no_resuelto"
    ERROR_PORTAL = "error_portal"
    OTRO = "otro"


class ResultadoFacturacion(BaseModel):
    """Salida estructurada que debe devolver el agente de Browser Use."""

    facturado: bool = Field(
        description="true solo si el portal timbró el CFDI"
    )
    folio_fiscal: str | None = Field(
        default=None, description="UUID del CFDI timbrado; null si no se facturó"
    )
    archivo_xml: str | None = Field(
        default=None,
        description="Ruta del XML en el workspace, ej. outputs/factura.xml",
    )
    archivo_pdf: str | None = Field(
        default=None,
        description="Ruta del PDF en el workspace, ej. outputs/factura.pdf",
    )
    url_portal: str | None = Field(
        default=None,
        max_length=2000,
        description=(
            "URL exacta de la página de la factura en el portal; "
            "null si no hay una estable"
        ),
    )
    url_xml_portal: str | None = Field(
        default=None,
        max_length=2000,
        description=(
            "Enlace directo de descarga del XML, copiado literal; null si la "
            "descarga fue por botón sin URL estable"
        ),
    )
    url_pdf_portal: str | None = Field(
        default=None,
        max_length=2000,
        description=(
            "Enlace directo de descarga del PDF, copiado literal; null si no aplica"
        ),
    )
    codigo_motivo: CodigoMotivo | None = Field(
        default=None, description="Categoría del fallo; null si se facturó"
    )
    motivo: str | None = Field(
        default=None,
        max_length=280,
        description="Razón breve en español de por qué no se pudo facturar",
    )
    mensaje_portal: str | None = Field(
        default=None,
        max_length=500,
        description="Mensaje literal que mostró el portal, si hubo alguno",
    )
    reintentable: bool = Field(
        default=False,
        description="true si vale la pena reintentar después (portal caído, captcha)",
    )
