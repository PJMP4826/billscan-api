from fastapi import (
    APIRouter,
    Depends,
    UploadFile,
    File,
    BackgroundTasks,
    Form,
    Query,
)
from pydantic import EmailStr

from api.http.dependencies import get_current_user_id
from api.http.requests.create_checkout_request import CreateCheckoutRequest
from api.http.requests.fiscal_info_request import CreateFiscalInfoRequest
from api.http.requests.push_token_request import PushTokenRequest
from src.domain.enums.invoice_use import InvoiceUse
from src.domain.enums.tax_regime import TaxRegime
from src.domain.value_objects.user_id import UserId
from src.shared.errors.base_exception import BadRequestError

router = APIRouter(prefix="/api")


@router.post("/receipts")
async def upload_files(
    background_tasks: BackgroundTasks,
    user_id: UserId = Depends(get_current_user_id),
    files: list[UploadFile] | None = File(default=None, alias="files[]"),
    groups: str | None = Form(default=None, alias="groups[]"),
    auto_billing: bool = Form(default=False),
    uso_cfdi: InvoiceUse | None = Form(
        default=None,
        description="Código SAT de uso de CFDI elegido por el usuario (ej. 'G03')",
    ),
    regimen: TaxRegime | None = Form(
        default=None,
        description="Código SAT del régimen fiscal elegido por el usuario (ej. '612')",
    ),
):
    from api.http.controllers.upload_receipt_controller import UploadReceiptController

    if not files:
        raise BadRequestError(
            "Debes enviar al menos un archivo",
            error_code="NO_FILES_PROVIDED",
        )

    receipt_controller = UploadReceiptController()
    return await receipt_controller.handle(
        user_id, files, groups, background_tasks, auto_billing, uso_cfdi, regimen
    )


@router.get("/receipts")
async def get_receipt_list(
    user_id: UserId = Depends(get_current_user_id),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
):
    """Returns a paginated list of receipts with merchant, total, and billing status."""
    from api.http.controllers.get_receipt_list_controller import (
        GetReceiptListController,
    )

    receipt_list_controller = GetReceiptListController()
    return await receipt_list_controller.handle(user_id, page, page_size)


@router.get("/cfdis")
async def get_cfdi_list(
    user_id: UserId = Depends(get_current_user_id),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
):
    """Returns a paginated list of the CFDIs issued for the user."""
    from api.http.controllers.get_cfdi_list_controller import (
        GetCfdiListController,
    )

    cfdi_list_controller = GetCfdiListController()
    return await cfdi_list_controller.handle(user_id, page, page_size)


@router.get("/cfdis/{receipt_uuid}")
async def get_cfdi_detail(
    receipt_uuid: str, user_id: UserId = Depends(get_current_user_id)
):
    """Returns the full CFDI content (snake_case) plus presigned XML/PDF urls."""
    from api.http.controllers.get_cfdi_detail_controller import (
        GetCfdiDetailController,
    )
    from api.http.requests.get_cfdi_detail_request import GetCfdiDetailRequest

    cfdi_detail_controller = GetCfdiDetailController()
    return await cfdi_detail_controller.handle(
        user_id=user_id,
        request=GetCfdiDetailRequest(receipt_uuid=receipt_uuid),
    )


@router.get("/receipts/{receipt_uuid}")
async def get_receipt_detail(
    receipt_uuid: str, user_id: UserId = Depends(get_current_user_id)
):
    """Returns the full Receipt aggregate as JSON, including a presigned image url."""
    from api.http.controllers.get_receipt_detail_controller import (
        GetReceiptDetailController,
    )
    from api.http.requests.get_receipt_detail_request import GetReceiptDetailRequest

    receipt_detail_controller = GetReceiptDetailController()
    return await receipt_detail_controller.handle(
        user_id=user_id,
        request=GetReceiptDetailRequest(receipt_uuid=receipt_uuid),
    )


@router.post("/fiscal-info")
async def create_fiscal_info(payload: CreateFiscalInfoRequest, user_id: UserId = Depends(get_current_user_id)):
    """Registers the fiscal info and tax regime of the user."""
    from api.http.controllers.create_fiscal_info_controller import (
        CreateFiscalInfoController,
    )

    fiscal_info_controller = CreateFiscalInfoController()
    return await fiscal_info_controller.handle(user_id=user_id, request_data=payload)


@router.post("/fiscal-info/csf")
async def create_fiscal_info_from_csf(
    user_id: UserId = Depends(get_current_user_id),
    file: UploadFile = File(..., alias="file"),
    email: EmailStr = Form(..., description="Email de contacto fiscal"),
    use_cfdi_code_default: InvoiceUse = Form(
        ..., description="Código de uso de CFDI por defecto (ej. 'G03')"
    ),
):
    """Registers the fiscal info extracted from a CSF (PDF, JPG or PNG)."""
    from api.http.controllers.create_fiscal_info_from_csf_controller import (
        CreateFiscalInfoFromCsfController,
    )
    from api.http.requests.fiscal_info_from_csf_request import (
        CreateFiscalInfoFromCsfRequest,
    )

    fiscal_info_controller = CreateFiscalInfoFromCsfController()
    return await fiscal_info_controller.handle(
        user_id=user_id,
        file=file,
        request_data=CreateFiscalInfoFromCsfRequest(
            email=email,
            use_cfdi_code_default=use_cfdi_code_default,
        ),
    )


@router.get("/fiscal-info/regimens")
async def get_fiscal_info_regimens(user_id: UserId = Depends(get_current_user_id)):
    """Returns the tax regimens associated with the user's RFC.

    The client must show this list before submitting a receipt, because the
    regimen is now sent in the request instead of being taken by default.
    """
    from api.http.controllers.get_user_regimens_controller import (
        GetUserRegimensController,
    )

    regimens_controller = GetUserRegimensController()
    return await regimens_controller.handle(user_id=user_id)


@router.get("/fiscal-info")
async def get_fiscal_info(user_id: UserId = Depends(get_current_user_id)):
    from api.http.controllers.get_fiscal_info_controller import (
        GetUserFiscalInfoController,
    )

    get_fiscal_info_controller = GetUserFiscalInfoController()
    return await get_fiscal_info_controller.handle(user_id=user_id)


@router.get("/reporting/receipts/count")
async def get_receipt_count_summary(
    user_id: UserId = Depends(get_current_user_id),
):
    """Returns total, billable, and non-billable receipt counts."""
    from api.http.controllers.get_receipt_count_summary_controller import (
        GetReceiptCountSummaryController,
    )

    receipt_count_controller = GetReceiptCountSummaryController()
    return await receipt_count_controller.handle(user_id)


@router.get("/reporting/completed-billing")
async def get_completed_billing_summary(
    user_id: UserId = Depends(get_current_user_id),
    period: str = Query(default="month", description="month, year, 3years, 5years"),
):
    """Returns total amount and count of completed billings for the given period."""
    from api.http.controllers.get_completed_billing_summary_controller import (
        GetCompletedBillingSummaryController,
    )

    completed_billing_controller = GetCompletedBillingSummaryController()
    return await completed_billing_controller.handle(user_id, period)


@router.post("/push-tokens")
async def register_push_token(
    payload: PushTokenRequest,
    user_id: UserId = Depends(get_current_user_id),
):
    """Registra o reasigna el token de notificaciones del dispositivo."""
    from api.http.controllers.register_push_token_controller import (
        RegisterPushTokenController,
    )

    controller = RegisterPushTokenController()
    return await controller.handle(user_id=user_id, request_data=payload)


@router.delete("/push-tokens/{token}")
async def unregister_push_token(
    token: str,
    user_id: UserId = Depends(get_current_user_id),
):
    """Desregistra un token del usuario autenticado (idempotente)."""
    from api.http.controllers.unregister_push_token_controller import (
        UnregisterPushTokenController,
    )

    controller = UnregisterPushTokenController()
    return await controller.handle(user_id=user_id, token=token)


@router.get("/plans")
async def list_plans():
    """Devuelve el catálogo de planes disponibles para la UI."""
    from api.http.controllers.list_plans_controller import ListPlansController

    controller = ListPlansController()
    return await controller.handle()


@router.post("/payments/checkout")
async def create_checkout(
    payload: CreateCheckoutRequest,
    user_id: UserId = Depends(get_current_user_id),
):
    """Crea un checkout de Stripe para el plan seleccionado."""
    from api.http.controllers.create_checkout_controller import (
        CreateCheckoutController,
    )

    controller = CreateCheckoutController()
    return await controller.handle(user_id=user_id, request_data=payload)


@router.get("/subscription")
async def get_subscription(user_id: UserId = Depends(get_current_user_id)):
    """Devuelve el plan, estado, fechas y consumo del usuario autenticado."""
    from api.http.controllers.get_subscription_controller import (
        GetSubscriptionController,
    )

    controller = GetSubscriptionController()
    return await controller.handle(user_id=user_id)


@router.get("/reporting/recent-activity")
async def get_recent_activity(
    user_id: UserId = Depends(get_current_user_id),
    receipt_uuid: str | None = Query(default=None),
    status_filter: str | None = Query(default=None),
    limit: int = Query(default=10, ge=1, le=100),
):
    """Returns recent activity ordered by date DESC, with optional filters."""
    from api.http.controllers.get_recent_activity_controller import (
        GetRecentActivityController,
    )
    from api.http.requests.get_recent_activity_request import (
        GetRecentActivityRequest,
    )

    recent_activity_controller = GetRecentActivityController()
    return await recent_activity_controller.handle(
        user_id=user_id,
        request_data=GetRecentActivityRequest(
            receipt_uuid=receipt_uuid,
            status_filter=status_filter,
            limit=limit,
        ),
    )
