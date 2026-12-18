import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any

from src.application.use_cases.process_browser_use_billing_result_use_case import (
    ProcessBrowserUseBillingResultUseCase,
)
from src.application.dtos.invoice_files_dto import InvoiceFiles
from src.application.dtos.invoice_result_dto import InvoiceResult
from src.domain.enums.billing_status import BillingStatus
from src.shared.errors.billing_exceptions import BillingProviderError

_RECEIPT_ID = 15
_SESSION_ID = "run-1"


class _FakeBillingDetailRepository:
    def __init__(self, detail: dict[str, Any]) -> None:
        self._detail = detail
        self.status_updates: list[dict[str, Any]] = []

    async def find_by_receipt_id(self, receipt_id: int) -> dict[str, Any] | None:
        return self._detail

    async def update_billing_status(self, **kwargs: Any) -> None:
        self.status_updates.append(kwargs)


class _FakeReceiptRepository:
    class _Receipt:
        receipt_uuid = "receipt-uuid-1"

    async def find_by_id(self, receipt_id: int) -> Any:
        return self._Receipt()

    async def find_user_id_by_receipt_id(self, receipt_id: int) -> str | None:
        return None


class _FakeBillingFileRepository:
    def __init__(self) -> None:
        self.inserted: list[dict[str, Any]] = []
        self.existing: list[dict[str, Any]] = []

    async def insert(
        self,
        receipt_id: int,
        file_type: str | None,
        file_key: str,
        mime_type: str | None = None,
    ) -> int:
        self.inserted.append(
            {
                "receipt_id": receipt_id,
                "file_type": file_type,
                "file_key": file_key,
                "mime_type": mime_type,
            }
        )
        return len(self.inserted)

    async def find_by_receipt_id(self, receipt_id: int) -> list[dict[str, Any]]:
        return self.existing

    async def delete_by_receipt_id(self, receipt_id: int) -> None:
        self.existing = []


class _FakeFileStorage:
    def __init__(self) -> None:
        self.uploads: list[dict[str, Any]] = []

    async def upload(self, key: str, data: bytes, mime_type: str) -> str:
        self.uploads.append({"key": key, "data": data, "mime_type": mime_type})
        return key


class _FakeInvoiceQuotaRepository:
    def __init__(self) -> None:
        self.consumed: list[int] = []
        self.released: list[int] = []

    async def mark_consumed(self, receipt_id: int) -> None:
        self.consumed.append(receipt_id)

    async def release(self, receipt_id: int) -> None:
        self.released.append(receipt_id)


class _FakePushTokenRepository:
    async def find_tokens_by_user_id(self, user_id: str) -> list[str]:
        return []


class _FakePushNotificator:
    async def send(self, notification: Any, tokens: Any) -> list[Any]:
        return []


class _FakeBillingProvider:
    def __init__(
        self,
        status_result: InvoiceResult | None = None,
        files: InvoiceFiles | None = None,
        status_error: Exception | None = None,
        cancel_error: Exception | None = None,
    ) -> None:
        self._status_result = status_result
        self._files = files or InvoiceFiles()
        self._status_error = status_error
        self._cancel_error = cancel_error
        self.cancelled: list[str] = []

    async def get_invoice_status(self, session_id: str) -> InvoiceResult:
        if self._status_error:
            raise self._status_error
        return self._status_result or InvoiceResult(
            session_id=session_id, status=BillingStatus.PROCESSING
        )

    async def get_invoice_files(self, session_id: str) -> InvoiceFiles:
        return self._files

    async def download_invoice_file(self, url: str) -> tuple[bytes, str]:
        return b"<xml/>", "application/xml"

    async def cancel_invoice(self, session_id: str) -> None:
        self.cancelled.append(session_id)
        if self._cancel_error:
            raise self._cancel_error


def _build_use_case(
    detail_repository: _FakeBillingDetailRepository,
    provider: _FakeBillingProvider,
    quota_repository: _FakeInvoiceQuotaRepository | None = None,
    billing_file_repository: _FakeBillingFileRepository | None = None,
    run_timeout_seconds: float = 600.0,
) -> tuple[
    ProcessBrowserUseBillingResultUseCase,
    _FakeInvoiceQuotaRepository,
    _FakeBillingFileRepository,
]:
    quota = quota_repository or _FakeInvoiceQuotaRepository()
    files = billing_file_repository or _FakeBillingFileRepository()
    use_case = ProcessBrowserUseBillingResultUseCase(
        billing_provider=provider,  # type: ignore[arg-type]
        receipt_repository=_FakeReceiptRepository(),  # type: ignore[arg-type]
        billing_detail_repository=detail_repository,  # type: ignore[arg-type]
        billing_file_repository=files,  # type: ignore[arg-type]
        file_storage=_FakeFileStorage(),  # type: ignore[arg-type]
        invoice_quota_repository=quota,  # type: ignore[arg-type]
        push_notificator=_FakePushNotificator(),  # type: ignore[arg-type]
        push_token_repository=_FakePushTokenRepository(),  # type: ignore[arg-type]
        run_timeout_seconds=run_timeout_seconds,
    )
    return use_case, quota, files


def _processing_detail(updated_at: datetime | None = None) -> dict[str, Any]:
    return {
        "receipt_id": _RECEIPT_ID,
        "billing_status": BillingStatus.PROCESSING.value,
        "provider_session_id": _SESSION_ID,
        "updated_at": updated_at or datetime.now(timezone.utc),
    }


def test_ignores_receipts_not_in_processing():
    detail_repository = _FakeBillingDetailRepository(
        {"receipt_id": _RECEIPT_ID, "billing_status": BillingStatus.COMPLETED.value}
    )
    provider = _FakeBillingProvider(
        status_result=InvoiceResult(status=BillingStatus.COMPLETED)
    )
    use_case, quota, _ = _build_use_case(detail_repository, provider)

    asyncio.run(use_case.execute(_RECEIPT_ID))

    assert detail_repository.status_updates == []
    assert quota.consumed == []


def test_applies_completed_and_consumes_quota():
    detail_repository = _FakeBillingDetailRepository(_processing_detail())
    provider = _FakeBillingProvider(
        status_result=InvoiceResult(
            session_id=_SESSION_ID, status=BillingStatus.COMPLETED
        ),
        files=InvoiceFiles(),
    )
    use_case, quota, _ = _build_use_case(detail_repository, provider)

    asyncio.run(use_case.execute(_RECEIPT_ID))

    update = detail_repository.status_updates[0]
    assert update["billing_status"] == BillingStatus.COMPLETED.value
    assert update["provider_session_id"] == _SESSION_ID
    assert quota.consumed == [_RECEIPT_ID]


def test_applies_failed_and_releases_quota():
    detail_repository = _FakeBillingDetailRepository(_processing_detail())
    provider = _FakeBillingProvider(
        status_result=InvoiceResult(
            session_id=_SESSION_ID,
            status=BillingStatus.FAILED,
            error_code="RECEIPT_EXPIRED",
            error_message="El ticket está vencido.",
        )
    )
    use_case, quota, _ = _build_use_case(detail_repository, provider)

    asyncio.run(use_case.execute(_RECEIPT_ID))

    update = detail_repository.status_updates[0]
    assert update["billing_status"] == BillingStatus.FAILED.value
    assert update["billing_error_code"] == "RECEIPT_EXPIRED"
    assert quota.released == [_RECEIPT_ID]


def test_times_out_stale_processing_run():
    stale = datetime.now(timezone.utc) - timedelta(seconds=1200)
    detail_repository = _FakeBillingDetailRepository(_processing_detail(stale))
    provider = _FakeBillingProvider(
        status_result=InvoiceResult(
            session_id=_SESSION_ID, status=BillingStatus.PROCESSING
        )
    )
    use_case, quota, _ = _build_use_case(
        detail_repository, provider, run_timeout_seconds=600
    )

    asyncio.run(use_case.execute(_RECEIPT_ID))

    update = detail_repository.status_updates[0]
    assert update["billing_status"] == BillingStatus.FAILED.value
    assert update["billing_error_code"] == "BROWSER_RUN_TIMEOUT"
    assert quota.released == [_RECEIPT_ID]


def test_timeout_cancels_run_before_marking_failed():
    stale = datetime.now(timezone.utc) - timedelta(seconds=1200)
    detail_repository = _FakeBillingDetailRepository(_processing_detail(stale))
    provider = _FakeBillingProvider(
        status_result=InvoiceResult(
            session_id=_SESSION_ID, status=BillingStatus.PROCESSING
        )
    )
    use_case, quota, _ = _build_use_case(
        detail_repository, provider, run_timeout_seconds=600
    )

    asyncio.run(use_case.execute(_RECEIPT_ID))

    assert provider.cancelled == [_SESSION_ID]
    update = detail_repository.status_updates[0]
    assert update["billing_status"] == BillingStatus.FAILED.value
    assert update["billing_error_code"] == "BROWSER_RUN_TIMEOUT"
    assert quota.released == [_RECEIPT_ID]


def test_timeout_marks_failed_even_if_cancel_fails():
    stale = datetime.now(timezone.utc) - timedelta(seconds=1200)
    detail_repository = _FakeBillingDetailRepository(_processing_detail(stale))
    provider = _FakeBillingProvider(
        status_result=InvoiceResult(
            session_id=_SESSION_ID, status=BillingStatus.PROCESSING
        ),
        cancel_error=BillingProviderError(
            "no se pudo cancelar", error_code="BROWSER_CANCEL_ERROR"
        ),
    )
    use_case, quota, _ = _build_use_case(
        detail_repository, provider, run_timeout_seconds=600
    )

    asyncio.run(use_case.execute(_RECEIPT_ID))

    assert provider.cancelled == [_SESSION_ID]
    update = detail_repository.status_updates[0]
    assert update["billing_status"] == BillingStatus.FAILED.value
    assert update["billing_error_code"] == "BROWSER_RUN_TIMEOUT"
    assert quota.released == [_RECEIPT_ID]


def test_keeps_processing_when_run_still_running_and_fresh():
    detail_repository = _FakeBillingDetailRepository(_processing_detail())
    provider = _FakeBillingProvider(
        status_result=InvoiceResult(
            session_id=_SESSION_ID, status=BillingStatus.PROCESSING
        )
    )
    use_case, quota, _ = _build_use_case(
        detail_repository, provider, run_timeout_seconds=600
    )

    asyncio.run(use_case.execute(_RECEIPT_ID))

    assert detail_repository.status_updates == []
    assert quota.released == []


def test_provider_error_leaves_receipt_processing():
    detail_repository = _FakeBillingDetailRepository(_processing_detail())
    provider = _FakeBillingProvider(
        status_error=BillingProviderError("boom", error_code="BROWSER_STATUS_ERROR")
    )
    use_case, quota, _ = _build_use_case(detail_repository, provider)

    asyncio.run(use_case.execute(_RECEIPT_ID))

    assert detail_repository.status_updates == []
    assert quota.released == []
