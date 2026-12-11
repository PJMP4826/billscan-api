"""Construcción del task (prompt) que se envía al agente de Browser Use."""

import json

from src.application.commands.invoice_request_command import InvoiceRequestCommand
from src.domain.enums.sat_payment_methods import SatPaymentMethodCode
from src.shared.errors.billing_exceptions import BillingProviderError

_PROMPT_TEMPLATE = """Actúa como un agente de automatización de navegador web. Tu objetivo es emitir una \
factura electrónica (CFDI) en el portal de facturación del proveedor correspondiente. \
Se adjunta la foto del ticket de compra.

1. EXTRAER INFORMACIÓN DEL TICKET
- Identifica la empresa/proveedor o la URL del portal de facturación impresa en el ticket.
- Extrae folio/número de ticket, caja/transacción, fecha e importe total (o los datos que \
pida la consulta del portal).

2. DATOS FISCALES DEL RECEPTOR
Usa EXACTAMENTE estos datos, no los inventes ni los pidas:
{json_fiscal}

3. AUTOMATIZACIÓN
- Navega a la URL del portal indicada en el ticket o busca el portal oficial de facturación \
de la empresa.
- Ingresa los datos del ticket para localizar la compra.
- Captura el receptor con los datos fiscales anteriores.
- En "Uso de CFDI" selecciona obligatoriamente {uso_cfdi_clave} ({uso_cfdi_descripcion}).
- No reenvíes el formulario más de una vez. Si hay CAPTCHA, espera al resolvedor automático \
sin refrescar la página.

4. ARCHIVOS
- Descarga el XML y el PDF de la factura y guárdalos exactamente como:
  outputs/factura.xml
  outputs/factura.pdf

5. RESULTADO
- Termina SIEMPRE con el objeto estructurado solicitado; no sigas intentando después.
- Si el portal rechaza (ticket vencido, ya facturado, datos no coinciden), transcribe el \
mensaje literal del portal, clasifica el motivo y termina.
- Copia las URLs literalmente de la barra de direcciones o del enlace; si la descarga fue \
con un botón sin URL estable, devuelve null. Nunca construyas ni completes URLs.
- folio_fiscal: usa únicamente el UUID que muestre el portal o el XML; no lo inventes."""


def build_invoice_task(request: InvoiceRequestCommand) -> str:
    """Traduce el comando de dominio al prompt del agente de Browser Use."""
    info = request.customer_info
    if info is None:
        raise BillingProviderError(
            "BrowserUse requiere customer_info para emitir la factura.",
            error_code="BILLING_MISSING_CUSTOMER_INFO",
        )

    fiscal: dict[str, object] = {
        "rfc": info.rfc,
        "razon_social": info.razon_social,
        "correo_fiscal": info.email,
        "codigo_postal": info.cp,
        "direccion": info.address or "N/D",
        "regimen_fiscal": {
            "clave": info.regimen.value,
            "descripcion": info.regimen.description,
        },
        "uso_cfdi": {
            "clave": request.invoice_use.value,
            "descripcion": request.invoice_use.description,
        },
    }

    if (
        request.payment_method is not None
        and request.payment_method is not SatPaymentMethodCode.POR_DEFINIR
    ):
        fiscal["forma_pago"] = {"clave": request.payment_method.value}

    return _PROMPT_TEMPLATE.format(
        json_fiscal=json.dumps(fiscal, ensure_ascii=False, indent=2),
        uso_cfdi_clave=request.invoice_use.value,
        uso_cfdi_descripcion=request.invoice_use.description,
    )
