from fastapi import BackgroundTasks

from src.config.settings import settings


def get_claim_free_rfc_use_case():
    from src.application.use_cases.claim_free_rfc_use_case import (
        ClaimFreeRfcUseCase,
    )
    from .repositories.repositories_bootstrap import get_free_rfc_claim_repository

    return ClaimFreeRfcUseCase(claim_repository=get_free_rfc_claim_repository())


def get_reserve_invoice_quota_use_case():
    from src.application.use_cases.reserve_invoice_quota_use_case import (
        ReserveInvoiceQuotaUseCase,
    )
    from src.bootstraps.services.infrastructure_bootstrap_services import (
        get_plan_catalog,
    )
    from src.domain.services.entitlement_policy import EntitlementPolicy
    from .repositories.repositories_bootstrap import get_sql_unit_of_work

    return ReserveInvoiceQuotaUseCase(
        unit_of_work_factory=get_sql_unit_of_work,
        entitlement_policy=EntitlementPolicy(),
        plan_catalog=get_plan_catalog(),
        claim_free_rfc_use_case=get_claim_free_rfc_use_case(),
    )


def get_submit_receipt_use_case(background_tasks: BackgroundTasks):
    from src.application.use_cases.submit_receipt_use_case import SubmitReceiptUseCase
    from src.bootstraps.services.infrastructure_bootstrap_services import (
        get_cloudflare_r2_file_storage_adapter,
        get_background_task_queue_adapter,
        get_fernet_encryptor,
        get_rfc_fingerprint,
    )
    from .repositories.repositories_bootstrap import (
        get_fiscal_info_repository,
        get_receipt_image_repository,
        get_receipt_job_details_repository,
    )

    return SubmitReceiptUseCase(
        file_storage=get_cloudflare_r2_file_storage_adapter(),
        queue_publisher=get_background_task_queue_adapter(
            background_tasks=background_tasks
        ),
        receipt_image_repository=get_receipt_image_repository(),
        receipt_job_details_repository=get_receipt_job_details_repository(),
        fiscal_info_repository=get_fiscal_info_repository(),
        data_encryptor=get_fernet_encryptor(),
        reserve_invoice_quota_use_case=get_reserve_invoice_quota_use_case(),
        rfc_fingerprint=get_rfc_fingerprint(),
    )


def get_process_receipt_extraction_use_case(
    background_tasks: BackgroundTasks | None = None,
):
    from src.application.use_cases.process_receipt_extraction_use_case import (
        ProcessReceiptExtractionUseCase,
    )
    from src.infrastructure.adapters.queue_adapters.background_task_queue_adapter import (
        BackgroundTaskQueueAdapter,
    )
    from src.infrastructure.adapters.queue_adapters.asyncio_queue_publisher import (
        AsyncioQueuePublisher,
    )
    from src.bootstraps.services.infrastructure_bootstrap_services import (
        get_cloudflare_r2_file_storage_adapter,
        get_llama_index_ai_extractor_service,
    )
    from .repositories.repositories_bootstrap import (
        get_receipt_repository,
        get_receipt_job_details_repository,
        get_receipt_image_repository,
        get_merchant_repository,
        get_receipt_billing_detail_repository,
    )

    # Si viene desde el controlador HTTP, usamos el real de FastAPI
    if background_tasks is not None:
        queue_publisher = BackgroundTaskQueueAdapter(background_tasks=background_tasks)
    else:
        # Si viene desde el Handler/Worker de fondo, usamos el Null adapter
        queue_publisher = AsyncioQueuePublisher()

    return ProcessReceiptExtractionUseCase(
        file_storage=get_cloudflare_r2_file_storage_adapter(),
        receipt_repository=get_receipt_repository(),
        receipt_job_details_repository=get_receipt_job_details_repository(),
        receipt_image_repository=get_receipt_image_repository(),
        merchant_repository=get_merchant_repository(),
        billing_detail_repository=get_receipt_billing_detail_repository(),
        extractor=get_llama_index_ai_extractor_service(),
        queue_publisher=queue_publisher,
    )


def get_create_fiscal_info_use_case():
    from src.application.use_cases.create_fiscal_info_use_case import (
        CreateFiscalInfoUseCase,
    )
    from src.bootstraps.services.infrastructure_bootstrap_services import (
        get_fernet_encryptor,
        get_rfc_fingerprint,
    )
    from .repositories.repositories_bootstrap import get_sql_unit_of_work

    return CreateFiscalInfoUseCase(
        unit_of_work_factory=get_sql_unit_of_work,
        encryptor=get_fernet_encryptor(),
        rfc_fingerprint=get_rfc_fingerprint(),
        claim_free_rfc_use_case=get_claim_free_rfc_use_case(),
    )


def get_create_fiscal_info_from_csf_use_case():
    from src.application.use_cases.create_fiscal_info_from_csf_use_case import (
        CreateFiscalInfoFromCsfUseCase,
    )
    from src.bootstraps.services.infrastructure_bootstrap_services import (
        get_fernet_encryptor,
        get_billing_customer_info_extractor,
        get_rfc_fingerprint,
    )
    from .repositories.repositories_bootstrap import get_sql_unit_of_work

    return CreateFiscalInfoFromCsfUseCase(
        unit_of_work_factory=get_sql_unit_of_work,
        encryptor=get_fernet_encryptor(),
        extractor=get_billing_customer_info_extractor(),
        rfc_fingerprint=get_rfc_fingerprint(),
        claim_free_rfc_use_case=get_claim_free_rfc_use_case(),
    )


def get_user_fiscal_info_use_case():
    from src.application.use_cases.get_user_fiscal_info_use_case import (
        GetUserFiscalInfoUseCase,
    )
    from src.bootstraps.services.infrastructure_bootstrap_services import (
        get_fernet_encryptor,
    )
    from .repositories.repositories_bootstrap import get_fiscal_info_repository

    return GetUserFiscalInfoUseCase(
        fiscal_info_repository=get_fiscal_info_repository(),
        encryptor=get_fernet_encryptor(),
    )


def get_user_regimens_use_case():
    from src.application.use_cases.get_user_regimens_use_case import (
        GetUserRegimensUseCase,
    )
    from .repositories.repositories_bootstrap import get_fiscal_info_repository

    return GetUserRegimensUseCase(
        fiscal_info_repository=get_fiscal_info_repository(),
    )


def _get_billing_provider():
    """Selecciona el adapter de facturación según `settings.billing_provider`."""
    from src.bootstraps.services.infrastructure_bootstrap_services import (
        get_browser_use_billing_adapter,
        get_facturagpt_billing_adapter,
    )

    if settings.billing_provider == "browser_use":
        return get_browser_use_billing_adapter()
    return get_facturagpt_billing_adapter()


def get_initiate_billing_use_case():
    from src.application.use_cases.initiate_billing_use_case import (
        InitiateBillingUseCase,
    )
    from src.bootstraps.services.infrastructure_bootstrap_services import (
        get_fernet_encryptor,
        get_cloudflare_r2_file_storage_adapter,
        get_rfc_fingerprint,
    )
    from src.infrastructure.adapters.queue_adapters.asyncio_queue_publisher import (
        AsyncioQueuePublisher,
    )
    from .repositories.repositories_bootstrap import (
        get_receipt_billing_detail_repository,
        get_receipt_image_repository,
        get_fiscal_info_repository,
        get_receipt_repository,
        get_invoice_quota_repository,
    )

    return InitiateBillingUseCase(
        billing_provider=_get_billing_provider(),
        billing_detail_repository=get_receipt_billing_detail_repository(),
        receipt_image_repository_port=get_receipt_image_repository(),
        fiscal_info_repository_port=get_fiscal_info_repository(),
        receipt_repository=get_receipt_repository(),
        encryptor=get_fernet_encryptor(),
        file_storage=get_cloudflare_r2_file_storage_adapter(),
        invoice_quota_repository=get_invoice_quota_repository(),
        reserve_invoice_quota_use_case=get_reserve_invoice_quota_use_case(),
        rfc_fingerprint=get_rfc_fingerprint(),
        queue_publisher=AsyncioQueuePublisher(),
        max_storage_retries=settings.billing_storage_max_retries,
        storage_retry_delay_seconds=settings.billing_storage_retry_delay_seconds,
    )


def get_completed_billing_summary_use_case():
    from src.application.use_cases.get_completed_billing_summary_use_case import (
        GetCompletedBillingSummaryUseCase,
    )
    from .repositories.repositories_bootstrap import get_reporting_repository

    return GetCompletedBillingSummaryUseCase(
        reporting_repository=get_reporting_repository()
    )


def get_receipt_count_summary_use_case():
    from src.application.use_cases.get_receipt_count_summary_use_case import (
        GetReceiptCountSummaryUseCase,
    )
    from .repositories.repositories_bootstrap import get_reporting_repository

    return GetReceiptCountSummaryUseCase(
        reporting_repository=get_reporting_repository()
    )


def get_receipt_list_use_case():
    from src.application.use_cases.get_receipt_list_use_case import (
        GetReceiptListUseCase,
    )
    from src.bootstraps.services.infrastructure_bootstrap_services import (
        get_cloudflare_r2_file_storage_adapter,
    )
    from .repositories.repositories_bootstrap import get_reporting_repository

    return GetReceiptListUseCase(
        reporting_repository=get_reporting_repository(),
        file_storage=get_cloudflare_r2_file_storage_adapter(),
    )


def get_cfdi_list_use_case():
    from src.application.use_cases.get_cfdi_list_use_case import (
        GetCfdiListUseCase,
    )
    from .repositories.repositories_bootstrap import get_reporting_repository

    return GetCfdiListUseCase(reporting_repository=get_reporting_repository())


def get_cfdi_detail_use_case():
    from src.application.use_cases.get_cfdi_detail_use_case import (
        GetCfdiDetailUseCase,
    )
    from src.bootstraps.services.infrastructure_bootstrap_services import (
        get_cloudflare_r2_file_storage_adapter,
    )
    from .repositories.repositories_bootstrap import get_reporting_repository

    return GetCfdiDetailUseCase(
        file_storage=get_cloudflare_r2_file_storage_adapter(),
        reporting_repository=get_reporting_repository(),
    )


def get_recent_activity_use_case():
    from src.application.use_cases.get_recent_activity_use_case import (
        GetRecentActivityUseCase,
    )
    from src.bootstraps.services.infrastructure_bootstrap_services import (
        get_cloudflare_r2_file_storage_adapter,
    )
    from .repositories.repositories_bootstrap import get_reporting_repository

    return GetRecentActivityUseCase(
        file_storage=get_cloudflare_r2_file_storage_adapter(),
        reporting_repository=get_reporting_repository(),
    )


def get_receipt_detail_use_case():
    from src.application.use_cases.get_receipt_detail_use_case import (
        GetReceiptDetailUseCase,
    )
    from src.bootstraps.services.infrastructure_bootstrap_services import (
        get_cloudflare_r2_file_storage_adapter,
    )
    from .repositories.repositories_bootstrap import (
        get_receipt_repository,
        get_receipt_image_repository,
        get_receipt_billing_detail_repository,
    )

    return GetReceiptDetailUseCase(
        file_storage=get_cloudflare_r2_file_storage_adapter(),
        receipt_repository=get_receipt_repository(),
        receipt_image_repository=get_receipt_image_repository(),
        billing_detail_repository=get_receipt_billing_detail_repository(),
    )


def get_process_facturagpt_webhook_use_case():
    """Use case worker (sin BackgroundTasks): corre fuera del request HTTP,
    invocado por el handler de cola. Recibe solo `{"idempotency_key": ...}`
    y relee el payload crudo desde BD (store-before-process)."""
    from src.application.use_cases.process_facturagpt_webhook_use_case import (
        ProcessFacturaGPTWebhookUseCase,
    )
    from src.bootstraps.services.infrastructure_bootstrap_services import (
        get_facturagpt_webhook_handler,
        get_facturagpt_billing_adapter,
        get_cloudflare_r2_file_storage_adapter,
        get_expo_push_adapter,
    )
    from .repositories.repositories_bootstrap import (
        get_facturagpt_webhook_repository,
        get_receipt_repository,
        get_receipt_billing_detail_repository,
        get_billing_file_repository,
        get_invoice_quota_repository,
        get_push_token_repository,
    )

    return ProcessFacturaGPTWebhookUseCase(
        webhook_repository=get_facturagpt_webhook_repository(),
        receipt_repository=get_receipt_repository(),
        billing_detail_repository=get_receipt_billing_detail_repository(),
        billing_file_repository=get_billing_file_repository(),
        webhook_handler=get_facturagpt_webhook_handler(),
        billing_provider=get_facturagpt_billing_adapter(),
        file_storage=get_cloudflare_r2_file_storage_adapter(),
        invoice_quota_repository=get_invoice_quota_repository(),
        push_notificator=get_expo_push_adapter(),
        push_token_repository=get_push_token_repository(),
    )


def get_process_browser_use_billing_result_use_case():
    """Use case worker (sin BackgroundTasks) que finaliza timbrados de Browser
    Use por polling. Lo invoca el loop de reconciliación del lifespan."""
    from src.application.use_cases.process_browser_use_billing_result_use_case import (
        ProcessBrowserUseBillingResultUseCase,
    )
    from src.bootstraps.services.infrastructure_bootstrap_services import (
        get_browser_use_billing_adapter,
        get_cloudflare_r2_file_storage_adapter,
        get_expo_push_adapter,
    )
    from .repositories.repositories_bootstrap import (
        get_receipt_repository,
        get_receipt_billing_detail_repository,
        get_billing_file_repository,
        get_invoice_quota_repository,
        get_push_token_repository,
    )

    return ProcessBrowserUseBillingResultUseCase(
        billing_provider=get_browser_use_billing_adapter(),
        receipt_repository=get_receipt_repository(),
        billing_detail_repository=get_receipt_billing_detail_repository(),
        billing_file_repository=get_billing_file_repository(),
        file_storage=get_cloudflare_r2_file_storage_adapter(),
        invoice_quota_repository=get_invoice_quota_repository(),
        push_notificator=get_expo_push_adapter(),
        push_token_repository=get_push_token_repository(),
        run_timeout_seconds=settings.browser_use_timeout_seconds,
    )


def get_receive_facturagpt_webhook_use_case(background_tasks: BackgroundTasks):
    """Use case de ingesta HTTP: orquesta firma + store-before-process +
    encolado. Se construye por request porque el queue_publisher vive en los
    BackgroundTasks de ese request (corre justo después de responder 200)."""
    from src.application.use_cases.receive_facturagpt_webhook_use_case import (
        ReceiveFacturaGPTWebhookUseCase,
    )
    from src.bootstraps.services.infrastructure_bootstrap_services import (
        get_facturagpt_webhook_handler,
        get_background_task_queue_adapter,
    )
    from .repositories.repositories_bootstrap import (
        get_facturagpt_webhook_repository,
    )

    return ReceiveFacturaGPTWebhookUseCase(
        webhook_handler=get_facturagpt_webhook_handler(),
        webhook_repository=get_facturagpt_webhook_repository(),
        queue_publisher=get_background_task_queue_adapter(
            background_tasks=background_tasks
        ),
    )


def get_list_plans_use_case():
    from src.application.use_cases.list_plans_use_case import ListPlansUseCase
    from src.bootstraps.services.infrastructure_bootstrap_services import (
        get_plan_catalog,
    )

    return ListPlansUseCase(plan_catalog=get_plan_catalog())


def get_create_checkout_use_case():
    from src.application.use_cases.create_checkout_use_case import (
        CreateCheckoutUseCase,
    )
    from src.bootstraps.services.infrastructure_bootstrap_services import (
        get_plan_catalog,
        get_stripe_gateway,
    )
    from src.domain.enums.payment_provider import PaymentProvider
    from src.domain.services.period_calculator import PeriodCalculator
    from .repositories.repositories_bootstrap import get_sql_unit_of_work

    return CreateCheckoutUseCase(
        unit_of_work_factory=get_sql_unit_of_work,
        plan_catalog=get_plan_catalog(),
        payment_gateway=get_stripe_gateway(),
        provider=PaymentProvider.STRIPE,
        checkout_ttl_seconds=settings.payment_checkout_ttl_seconds,
        period_calculator=PeriodCalculator(
            timezone_name=settings.billing_timezone
        ),
    )


def get_handle_stripe_webhook_use_case():
    from src.application.use_cases.handle_stripe_webhook_use_case import (
        HandleStripeWebhookUseCase,
    )
    from src.bootstraps.services.infrastructure_bootstrap_services import (
        get_stripe_webhook_handler,
    )
    from src.domain.enums.payment_environment import PaymentEnvironment
    from src.domain.services.period_calculator import PeriodCalculator
    from .repositories.repositories_bootstrap import get_sql_unit_of_work

    expected_environment = PaymentEnvironment.LIVE
    if not settings.stripe_livemode:
        expected_environment = PaymentEnvironment.TEST

    return HandleStripeWebhookUseCase(
        unit_of_work_factory=get_sql_unit_of_work,
        webhook_handler=get_stripe_webhook_handler(),
        period_calculator=PeriodCalculator(
            timezone_name=settings.billing_timezone
        ),
        expected_environment=expected_environment,
    )


def get_get_subscription_use_case():
    from src.application.use_cases.get_subscription_use_case import (
        GetSubscriptionUseCase,
    )
    from src.bootstraps.services.infrastructure_bootstrap_services import (
        get_plan_catalog,
    )
    from src.domain.services.entitlement_policy import EntitlementPolicy
    from .repositories.repositories_bootstrap import get_sql_unit_of_work

    return GetSubscriptionUseCase(
        unit_of_work_factory=get_sql_unit_of_work,
        entitlement_policy=EntitlementPolicy(),
        plan_catalog=get_plan_catalog(),
    )


def get_ensure_user_use_case():
    from src.application.use_cases.ensure_user_exists_use_case import (
        EnsureUserExistsUseCase,
    )
    from src.bootstraps.repositories.repositories_bootstrap import (
        get_user_repository,
        get_user_subscription_repository,
    )

    return EnsureUserExistsUseCase(
        users_repository=get_user_repository(),
        user_subscription_repository=get_user_subscription_repository(),
    )


def get_register_push_token_use_case():
    from src.application.use_cases.register_push_token_use_case import (
        RegisterPushTokenUseCase,
    )
    from .repositories.repositories_bootstrap import get_push_token_repository

    return RegisterPushTokenUseCase(
        push_token_repository=get_push_token_repository()
    )


def get_unregister_push_token_use_case():
    from src.application.use_cases.unregister_push_token_use_case import (
        UnregisterPushTokenUseCase,
    )
    from .repositories.repositories_bootstrap import get_push_token_repository

    return UnregisterPushTokenUseCase(
        push_token_repository=get_push_token_repository()
    )
