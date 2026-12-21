import asyncio
from datetime import date, time
from decimal import Decimal
from typing import Any

import pytest

from src.application.use_cases.initiate_billing_use_case import (
    InitiateBillingUseCase,
)
from src.application.dtos.invoice_result_dto import InvoiceResult
from src.domain.entities.receipt import Receipt
from src.domain.enums.billing_status import BillingStatus
from src.domain.enums.job_names import JobName
from src.shared.errors.infrastructure_exceptions import InfrastructureException
from src.shared.errors.billing_exceptions import BillingProviderError
from src.domain.enums.invoice_use import InvoiceUse
from src.domain.errors.billing_error import InvoiceQuotaExceededError
from src.domain.enums.sat_payment_methods import (
    SatPaymentMethodCode,
    SatPaymentMethodDescription,
)
from src.domain.value_objects.line_item import LineItem
from src.domain.value_objects.merchant_data import MerchantData
from src.domain.value_objects.payment_info import PaymentInfo
from src.domain.value_objects.totals_and_taxes import TotalsAndTaxes
from src.domain.value_objects.transaction_metadata import TransactionMetadata

_RECEIPT_ID = 15
_USER_ID = "ac9890c6-194b-4b7e-9aa0-2caae7db6c17"


class _FakeEncryptor:
    def decrypt(self, value: str) -> str:
        return value.replace("enc(", "").rstrip(")") if value else value


class _FakeFileStorage:
    async def download(self, key: str) -> tuple[bytes, str]:
        return b"image-bytes", "image/jpeg"


class _FailingFileStorage:
    def __init__(self, error: Exception) -> None:
        self._error = error

    async def download(self, key: str) -> tuple[bytes, str]:
        raise self._error


class _FakeQueuePublisher:
    def __init__(self) -> None:
        self.jobs: list[dict[str, Any]] = []

    def enqueue_job(self, job_name: str, payload: dict[str, Any]) -> None:
        self.jobs.append({"job_name": job_name, "payload": payload})


class _FakeReceiptImageRepository:
    async def find_by_receipt_id(self, receipt_id: int) -> list[dict[str, Any]]:
        return [{"file_key": "folios/abc.jpg"}]


class _FakeFiscalInfoRepository:
    def __init__(self) -> None:
        self.default_uso_cfdi = "G03"
        self.default_regimen = "601"

    async def get_latest_by_user_id(self, user_id: str) -> dict[str, Any]:
        return {
            "fiscal_info_id": 1,
            "user_id": user_id,
            "rfc": "enc(ACM010101AAA)",
            "razon_social": "enc(ACME SA DE CV)",
            "fiscal_email": "enc(facturas@acme.mx)",
            "cp": "enc(06600)",
            "address": "enc(CALLE REFORMA 222)",
            "use_cfdi_default": self.default_uso_cfdi,
            "regimen_id": 9,
            "regimen_code": self.default_regimen,
            "regimen_description": "General de Ley Personas Morales",
            "fecha_alta": date(2026, 1, 1),
        }


class _FakeRfcFingerprint:
    def fingerprint(self, rfc: str) -> str:
        return f"hash:{rfc.strip().upper()}"


class _FakeInvoiceQuotaRepository:
    def __init__(self, allow: bool = True) -> None:
        self.allow = allow
        self.reserved: list[dict[str, Any]] = []
        self.released: list[int] = []
        self.consumed: list[int] = []

    async def try_reserve(
        self, receipt_id: int, rfc_hash: str, max_invoices: int
    ) -> bool:
        self.reserved.append(
            {
                "receipt_id": receipt_id,
                "rfc_hash": rfc_hash,
                "max_invoices": max_invoices,
            }
        )
        return self.allow

    async def release(self, receipt_id: int) -> None:
        self.released.append(receipt_id)

    async def mark_consumed(self, receipt_id: int) -> None:
        self.consumed.append(receipt_id)

    async def count_in_use(self, rfc_hash: str) -> int:
        return len(self.reserved) if self.allow else 3


class _FakeReserveInvoiceQuotaUseCase:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[dict[str, Any]] = []

    async def execute(
        self, *, user_id: str, rfc_hash: str, receipt_id: int
    ) -> None:
        self.calls.append(
            {
                "user_id": user_id,
                "rfc_hash": rfc_hash,
                "receipt_id": receipt_id,
            }
        )
        if self.error is not None:
            raise self.error


class _FakeBillingDetailRepository:
    def __init__(self, detail: dict[str, Any] | None = None) -> None:
        self._detail = detail or {"receipt_id": _RECEIPT_ID}
        self.status_updates: list[dict[str, Any]] = []
        self.preference_updates: list[dict[str, Any]] = []

    async def find_by_receipt_id(self, receipt_id: int) -> dict[str, Any] | None:
        return self._detail

    async def set_billing_preferences(
        self,
        receipt_id: int,
        uso_cfdi: str | None = None,
        regimen_code: str | None = None,
    ) -> None:
        self.preference_updates.append(
            {
                "receipt_id": receipt_id,
                "uso_cfdi": uso_cfdi,
                "regimen_code": regimen_code,
            }
        )

    async def update_billing_status(self, **kwargs: Any) -> None:
        self.status_updates.append(kwargs)


class _FakeReceiptRepository:
    async def find_by_id(self, receipt_id: int) -> Receipt:
        return Receipt(
            receipt_uuid="37348a21bab649429916946b26a4d789",
            merchant=MerchantData(name="Comercio Ficticio", tax_id="CFI010101AA1"),
            transaction=TransactionMetadata(
                transaction_date=date(2026, 9, 24),
                transaction_time=time(12, 30, 0),
                ticket_number="T-1",
            ),
            items=[
                LineItem(
                    quantity=1.0,
                    description="Producto ficticio",
                    unit_price=Decimal("50.00"),
                    total_price=Decimal("50.00"),
                )
            ],
            totals=TotalsAndTaxes(
                subtotal=Decimal("50.00"),
                total_discount=Decimal("0.00"),
                taxes=[],
                total=Decimal("50.00"),
                amount_paid=Decimal("50.00"),
                change=Decimal("0.00"),
            ),
            payment=PaymentInfo(
                method_code=SatPaymentMethodCode.EFECTIVO,
                method_description=SatPaymentMethodDescription.EFECTIVO,
            ),
        )


class _FakeBillingProvider:
    def __init__(
        self,
        error: Exception | None = None,
        result: InvoiceResult | None = None,
    ) -> None:
        self.submitted: list[Any] = []
        self._error = error
        self._result = result

    async def submit_invoice(self, request: Any) -> InvoiceResult:
        self.submitted.append(request)
        if self._error:
            raise self._error
        return self._result or InvoiceResult(session_id="session-123")


def _build_use_case(
    billing_detail_repository: _FakeBillingDetailRepository,
    billing_provider: _FakeBillingProvider | None = None,
    quota_repository: _FakeInvoiceQuotaRepository | None = None,
    reserve_use_case: _FakeReserveInvoiceQuotaUseCase | None = None,
    file_storage: Any | None = None,
    queue_publisher: _FakeQueuePublisher | None = None,
    max_storage_retries: int = 3,
) -> tuple[InitiateBillingUseCase, _FakeBillingProvider]:
    provider = billing_provider or _FakeBillingProvider()
    use_case = InitiateBillingUseCase(
        billing_provider=provider,  # type: ignore[arg-type]
        billing_detail_repository=billing_detail_repository,  # type: ignore[arg-type]
        fiscal_info_repository_port=_FakeFiscalInfoRepository(),  # type: ignore[arg-type]
        receipt_image_repository_port=_FakeReceiptImageRepository(),  # type: ignore[arg-type]
        receipt_repository=_FakeReceiptRepository(),  # type: ignore[arg-type]
        encryptor=_FakeEncryptor(),  # type: ignore[arg-type]
        file_storage=file_storage or _FakeFileStorage(),  # type: ignore[arg-type]
        invoice_quota_repository=(
            quota_repository or _FakeInvoiceQuotaRepository()
        ),  # type: ignore[arg-type]
        reserve_invoice_quota_use_case=(
            reserve_use_case or _FakeReserveInvoiceQuotaUseCase()
        ),  # type: ignore[arg-type]
        rfc_fingerprint=_FakeRfcFingerprint(),  # type: ignore[arg-type]
        queue_publisher=queue_publisher,  # type: ignore[arg-type]
        max_storage_retries=max_storage_retries,
        storage_retry_delay_seconds=0,
    )
    return use_case, provider


def test_uses_persisted_preferences_sent_by_the_client():
    detail_repository = _FakeBillingDetailRepository(
        detail={
            "receipt_id": _RECEIPT_ID,
            "uso_cfdi": "D01",
            "regimen_code": "612",
        }
    )
    use_case, provider = _build_use_case(detail_repository)

    asyncio.run(
        use_case.execute(payload={"receipt_id": _RECEIPT_ID, "user_id": _USER_ID})
    )

    request = provider.submitted[0]
    assert request.invoice_use is InvoiceUse.D01
    assert request.customer_info.regimen.value == "612"
    assert detail_repository.status_updates[0]["billing_status"] == (
        BillingStatus.PROCESSING
    )


def test_falls_back_to_fiscal_info_defaults_when_nothing_persisted():
    detail_repository = _FakeBillingDetailRepository()
    use_case, provider = _build_use_case(detail_repository)

    asyncio.run(
        use_case.execute(payload={"receipt_id": _RECEIPT_ID, "user_id": _USER_ID})
    )

    request = provider.submitted[0]
    assert request.invoice_use is InvoiceUse.G03
    assert request.customer_info.regimen.value == "601"
    # Los valores efectivos se guardan para auditoría
    assert detail_repository.preference_updates == [
        {"receipt_id": _RECEIPT_ID, "uso_cfdi": "G03", "regimen_code": "601"}
    ]


def test_marks_billing_as_failed_when_provider_raises():
    detail_repository = _FakeBillingDetailRepository(
        detail={"receipt_id": _RECEIPT_ID, "uso_cfdi": "D01", "regimen_code": "612"}
    )
    provider = _FakeBillingProvider(error=BillingProviderError("boom"))
    use_case, _ = _build_use_case(detail_repository, provider)

    asyncio.run(
        use_case.execute(payload={"receipt_id": _RECEIPT_ID, "user_id": _USER_ID})
    )

    assert detail_repository.status_updates[0]["billing_status"] == (
        BillingStatus.FAILED
    )
    assert detail_repository.status_updates[0]["billing_error_message"] == "boom"


def test_marks_quota_exceeded_and_skips_provider_when_limit_reached():
    detail_repository = _FakeBillingDetailRepository()
    quota_repository = _FakeInvoiceQuotaRepository(allow=False)
    reserve_use_case = _FakeReserveInvoiceQuotaUseCase(
        error=InvoiceQuotaExceededError(limit=3, used=3, requested=1)
    )
    use_case, provider = _build_use_case(
        detail_repository,
        quota_repository=quota_repository,
        reserve_use_case=reserve_use_case,
    )

    asyncio.run(
        use_case.execute(payload={"receipt_id": _RECEIPT_ID, "user_id": _USER_ID})
    )

    assert provider.submitted == []
    assert reserve_use_case.calls[0]["receipt_id"] == _RECEIPT_ID
    assert quota_repository.released == []
    assert detail_repository.status_updates[0]["billing_status"] == (
        BillingStatus.QUOTA_EXCEEDED
    )
    assert (
        detail_repository.status_updates[0]["billing_error_code"]
        == InvoiceQuotaExceededError.default_error_code
    )
    assert detail_repository.status_updates[0]["billing_error_message"] == (
        "Ya usaste 3 de 3 facturas gratis; "
        "tu solicitud de 1 factura gratis no se procesó."
    )


def test_releases_reserved_quota_when_provider_fails():
    detail_repository = _FakeBillingDetailRepository()
    quota_repository = _FakeInvoiceQuotaRepository(allow=True)
    provider = _FakeBillingProvider(error=BillingProviderError("boom"))
    use_case, _ = _build_use_case(
        detail_repository,
        provider,
        quota_repository=quota_repository,
    )

    asyncio.run(
        use_case.execute(payload={"receipt_id": _RECEIPT_ID, "user_id": _USER_ID})
    )

    assert quota_repository.released == [_RECEIPT_ID]


def test_requeues_billing_on_transient_storage_error():
    detail_repository = _FakeBillingDetailRepository()
    queue_publisher = _FakeQueuePublisher()
    use_case, provider = _build_use_case(
        detail_repository,
        file_storage=_FailingFileStorage(
            InfrastructureException(
                "R2 download failed",
                error_code="R2_DOWNLOAD_ERROR",
                retryable=True,
            )
        ),
        queue_publisher=queue_publisher,
    )

    asyncio.run(
        use_case.execute(payload={"receipt_id": _RECEIPT_ID, "user_id": _USER_ID})
    )

    assert provider.submitted == []
    assert detail_repository.status_updates[0]["billing_status"] == (
        BillingStatus.PENDING
    )
    assert queue_publisher.jobs == [
        {
            "job_name": JobName.INITIATE_BILLING,
            "payload": {
                "receipt_id": _RECEIPT_ID,
                "user_id": _USER_ID,
                "storage_retry_count": 1,
            },
        }
    ]


def test_marks_failed_after_storage_retries_are_exhausted():
    detail_repository = _FakeBillingDetailRepository()
    queue_publisher = _FakeQueuePublisher()
    use_case, provider = _build_use_case(
        detail_repository,
        file_storage=_FailingFileStorage(
            InfrastructureException(
                "R2 download failed",
                error_code="R2_DOWNLOAD_ERROR",
                retryable=True,
            )
        ),
        queue_publisher=queue_publisher,
        max_storage_retries=2,
    )

    asyncio.run(
        use_case.execute(
            payload={
                "receipt_id": _RECEIPT_ID,
                "user_id": _USER_ID,
                "storage_retry_count": 2,
            }
        )
    )

    assert provider.submitted == []
    assert queue_publisher.jobs == []
    assert detail_repository.status_updates[0]["billing_status"] == (
        BillingStatus.FAILED
    )
    assert detail_repository.status_updates[0]["billing_error_code"] == (
        "R2_DOWNLOAD_ERROR"
    )


def test_marks_failed_immediately_on_non_retryable_storage_error():
    detail_repository = _FakeBillingDetailRepository()
    queue_publisher = _FakeQueuePublisher()
    use_case, provider = _build_use_case(
        detail_repository,
        file_storage=_FailingFileStorage(
            InfrastructureException(
                "R2 access denied",
                error_code="R2_ACCESS_DENIED",
                retryable=False,
            )
        ),
        queue_publisher=queue_publisher,
    )

    asyncio.run(
        use_case.execute(payload={"receipt_id": _RECEIPT_ID, "user_id": _USER_ID})
    )

    assert provider.submitted == []
    assert queue_publisher.jobs == []
    assert detail_repository.status_updates[0]["billing_status"] == (
        BillingStatus.FAILED
    )
