from src.config.settings import settings
from fastapi import BackgroundTasks

_facturagpt_billing_adapter_instance = None
_browser_use_billing_adapter_instance = None
_facturagpt_webhook_handler_instance = None
_stripe_gateway_instance = None
_stripe_webhook_handler_instance = None
_token_verifier_adapter_instance = None
_expo_push_adapter_instance = None


def get_http_client_adapter():
    from src.infrastructure.adapters.http_adapter import HttpClientAdapter

    return HttpClientAdapter()


def get_gemini_multimodal_adapter_llm():
    from src.infrastructure.adapters.llm_providers.gemini_multi_modal_llm_adapter import (
        GeminiMultiModalAdapter,
    )

    return GeminiMultiModalAdapter(
        api_key=settings.google_api_key, llm_model_name=settings.llm_gemini_model
    )


def get_llama_index_ai_extractor_service():
    from src.infrastructure.services.llama_index_ai_extractor import (
        LlamaIndexAiExtractor,
    )

    llm_provider = get_gemini_multimodal_adapter_llm().get_multi_modal_llm_model
    return LlamaIndexAiExtractor(
        http_adapter=get_http_client_adapter(), llm_provider=llm_provider
    )


def get_billing_customer_info_extractor():
    """Extractor de datos fiscales a partir de una CSF (PDF, JPG o PNG)."""
    from csf_scraper import GeminiImageReader

    from src.infrastructure.adapters.billing_customer_info_extractor import (
        BillingCustomerInfoExtractor,
    )

    image_reader = GeminiImageReader(
        api_key=settings.google_api_key,
        model_name=settings.llm_gemini_model,
    )
    return BillingCustomerInfoExtractor(image_reader=image_reader)


def get_cloudflare_r2_file_storage_adapter():
    from src.infrastructure.adapters.files_storage.cloudflare_r2_file_storage_adapter import (
        CloudFlareR2FileStorageAdapter,
    )

    return CloudFlareR2FileStorageAdapter(
        access_key_id=settings.r2_access_key_id,
        account_id=settings.r2_account_id,
        bucket_name=settings.r2_bucket_name,
        public_base_url=settings.r2_public_base_url,
        secret_access_key=settings.r2_secret_access_key,
    )


def get_disk_file_storage_adapter():
    from src.infrastructure.adapters.files_storage.disk_file_storage_adapter import (
        DiskFileStorageAdapter,
    )

    return DiskFileStorageAdapter()


def get_background_task_queue_adapter(background_tasks: BackgroundTasks):
    from src.infrastructure.adapters.queue_adapters.background_task_queue_adapter import (
        BackgroundTaskQueueAdapter,
    )

    return BackgroundTaskQueueAdapter(background_tasks=background_tasks)


def get_fernet_encryptor():
    from src.infrastructure.adapters.security.fernet_encryptor import FernetEncryptor

    return FernetEncryptor(encryption_key=settings.encryption_key)


def get_rfc_fingerprint():
    from src.infrastructure.adapters.security.hmac_rfc_fingerprint import (
        HmacRfcFingerprint,
    )

    secret = settings.rfc_hash_secret or settings.encryption_key
    return HmacRfcFingerprint(secret=secret)


def get_plan_catalog():
    from src.infrastructure.adapters.catalog.hardcoded_plan_catalog_adapter import (
        HardcodedPlanCatalogAdapter,
    )

    return HardcodedPlanCatalogAdapter()


def get_stripe_gateway():
    global _stripe_gateway_instance
    if _stripe_gateway_instance is None:
        from src.infrastructure.adapters.payment_providers.stripe.stripe_gateway import (
            StripeGateway,
        )

        _stripe_gateway_instance = StripeGateway(
            secret_key=settings.stripe_secret_key,
            api_version=settings.stripe_api_version,
        )
    return _stripe_gateway_instance


def get_stripe_webhook_handler():
    global _stripe_webhook_handler_instance
    if _stripe_webhook_handler_instance is None:
        from src.infrastructure.adapters.payment_providers.stripe.stripe_webhook_handler import (
            StripeWebhookHandler,
        )

        _stripe_webhook_handler_instance = StripeWebhookHandler(
            webhook_secret=settings.stripe_webhook_secret
        )
    return _stripe_webhook_handler_instance


def get_facturagpt_billing_adapter():
    global _facturagpt_billing_adapter_instance
    if _facturagpt_billing_adapter_instance is None:
        from src.infrastructure.adapters.billing_providers.facturagpt_billing_adapter import (
            FacturaGPTBillingAdapter,
        )

        _facturagpt_billing_adapter_instance = FacturaGPTBillingAdapter(
            api_key=settings.facturagpt_api_key,
            base_url=settings.facturagpt_base_url,
        )
    return _facturagpt_billing_adapter_instance


def get_browser_use_billing_adapter():
    """Adapter de facturación basado en Browser Use Cloud (singleton).

    Usa el cliente R2 para persistir el XML/PDF que descarga el agente. La API
    key se exige al construir el adapter, no en el boot, para no romper entornos
    que todavía usan FacturaGPT.
    """
    global _browser_use_billing_adapter_instance
    if _browser_use_billing_adapter_instance is None:
        if not settings.browser_use_api_key:
            raise RuntimeError(
                "Falta configurar browser_use_api_key (BROWSER_USE_API_KEY) "
                "para usar el adapter de Browser Use."
            )
        from src.infrastructure.adapters.billing_providers.browser_use_billing_adapter import (
            BrowserUseBillingAdapter,
        )

        _browser_use_billing_adapter_instance = BrowserUseBillingAdapter(
            api_key=settings.browser_use_api_key,
            file_storage=get_cloudflare_r2_file_storage_adapter(),
            model=settings.browser_use_model,
            max_cost_usd=settings.browser_use_max_cost_usd,
            timeout_seconds=settings.browser_use_timeout_seconds,
            proxy_country_code=settings.browser_use_proxy_country_code,
            keep_alive=settings.browser_use_keep_alive,
        )
    return _browser_use_billing_adapter_instance


def get_facturagpt_webhook_handler():
    """Handler singleton de verificación/firma + parseo de webhooks.

    Exige `settings.facturagpt_webhook_secret` (whsec_...): se valida en el
    primer uso (cuando llega un webhook o al armar el worker), no al arrancar,
    para no romper el boot si el entorno aún no lo define.
    """
    global _facturagpt_webhook_handler_instance
    if _facturagpt_webhook_handler_instance is None:
        if not settings.facturagpt_webhook_secret:
            raise RuntimeError(
                "Falta configurar facturagpt_webhook_secret (whsec_...) "
                "en el entorno para procesar webhooks de FacturaGPT."
            )
        from src.infrastructure.adapters.billing_providers.facturagpt_webhook_handler import (
            FacturaGPTWebhookHandler,
        )

        _facturagpt_webhook_handler_instance = FacturaGPTWebhookHandler(
            webhook_secret=settings.facturagpt_webhook_secret
        )
    return _facturagpt_webhook_handler_instance


def get_expo_push_adapter():
    """Adapter de notificaciones push de Expo (singleton).

    El access token es opcional: Expo solo lo exige si push security está
    habilitado en el dashboard.
    """
    global _expo_push_adapter_instance
    if _expo_push_adapter_instance is None:
        from src.infrastructure.adapters.push_notifications.expo_push_adapter import (
            ExpoPushNotificationAdapter,
        )

        _expo_push_adapter_instance = ExpoPushNotificationAdapter(
            base_url=settings.expo_push_base_url,
            access_token=settings.expo_push_access_token,
            timeout_seconds=settings.expo_push_timeout_seconds,
            max_retries=settings.expo_push_max_retries,
            retry_min_delay=settings.expo_push_retry_min_delay_seconds,
            max_messages_per_request=settings.expo_push_max_messages_per_request,
            max_receipts_per_request=settings.expo_push_max_receipts_per_request,
        )
    return _expo_push_adapter_instance


def get_token_verifier_adapter():
    """Verificador de tokens de Clerk (singleton).

    Se instancia una sola vez para reutilizar los clientes HTTP y la caché de
    JWKS del SDK. El secret key se exige aquí (no al arrancar) para no romper
    el boot en entornos que aún no lo configuran.
    """
    global _token_verifier_adapter_instance
    if _token_verifier_adapter_instance is None:
        if not settings.clerk_secret_key:
            raise RuntimeError(
                "Falta configurar clerk_secret_key (sk_test_.../sk_live_...) "
                "en el entorno para autenticar peticiones."
            )
        from src.infrastructure.adapters.auth_adapters.clerk_token_verifier_adapter import (
            ClerkTokenVerifier,
        )

        _token_verifier_adapter_instance = ClerkTokenVerifier(
            secret_key=settings.clerk_secret_key,
            authorized_parties=settings.clerk_authorized_parties_list,
            audience=settings.clerk_audience,
        )
    return _token_verifier_adapter_instance
