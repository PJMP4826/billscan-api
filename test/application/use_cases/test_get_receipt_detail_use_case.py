import asyncio
from types import SimpleNamespace
from typing import Any

from src.application.use_cases.get_receipt_detail_use_case import (
    GetReceiptDetailUseCase,
)
from src.domain.value_objects.user_id import UserId

_RECEIPT_UUID = "receipt-uuid-1"
_USER_ID = UserId("user-1")


class _FakeFileStorage:
    async def get_url(self, key: str) -> str:
        return f"https://files.test/{key}"


class _FakeReceiptImageRepository:
    async def find_key_by_receipt_uuid(
        self, user_id: str, receipt_uuid: str
    ) -> str:
        return "receipt.jpg"


class _FakeReceiptRepository:
    def __init__(self, receipt_id: int | None = 10) -> None:
        self._receipt_id = receipt_id

    async def find_by_uuid(self, user_id: str, receipt_uuid: str) -> Any:
        return SimpleNamespace(receipt_uuid=receipt_uuid)

    async def find_id_by_uuid(self, receipt_uuid: str) -> int | None:
        return self._receipt_id


class _FakeBillingDetailRepository:
    def __init__(self, detail: dict[str, Any] | None) -> None:
        self._detail = detail

    async def find_by_receipt_id(self, receipt_id: int) -> dict[str, Any] | None:
        return self._detail


def _build_use_case(
    detail: dict[str, Any] | None,
    receipt_id: int | None = 10,
) -> GetReceiptDetailUseCase:
    return GetReceiptDetailUseCase(
        file_storage=_FakeFileStorage(),
        receipt_repository=_FakeReceiptRepository(receipt_id),
        receipt_image_repository=_FakeReceiptImageRepository(),
        billing_detail_repository=_FakeBillingDetailRepository(detail),
    )


def _detail(status: str, code: str | None, message: str | None) -> dict[str, Any]:
    return {
        "billing_status": status,
        "billing_error_code": code,
        "billing_error_message": message,
    }


def test_returns_business_error_message_when_failed():
    use_case = _build_use_case(
        _detail("FAILED", "RECEIPT_EXPIRED", "El ticket venció")
    )

    result = asyncio.run(use_case.execute(_USER_ID, _RECEIPT_UUID))

    assert result.billing_status == "FAILED"
    assert result.billing_error_message == "El ticket venció"


def test_hides_infrastructure_error_message_when_failed():
    use_case = _build_use_case(
        _detail("FAILED", "BROWSER_RUN_FAILED", "portal caído")
    )

    result = asyncio.run(use_case.execute(_USER_ID, _RECEIPT_UUID))

    assert result.billing_status == "FAILED"
    assert result.billing_error_message is None


def test_hides_message_when_status_is_not_failed():
    use_case = _build_use_case(
        _detail("COMPLETED", "RECEIPT_EXPIRED", "mensaje viejo")
    )

    result = asyncio.run(use_case.execute(_USER_ID, _RECEIPT_UUID))

    assert result.billing_error_message is None


def test_handles_missing_billing_detail():
    use_case = _build_use_case(None)

    result = asyncio.run(use_case.execute(_USER_ID, _RECEIPT_UUID))

    assert result.billing_status is None
    assert result.billing_error_message is None


def test_handles_unresolved_receipt_id():
    use_case = _build_use_case(_detail("FAILED", "RECEIPT_EXPIRED", "msg"), None)

    result = asyncio.run(use_case.execute(_USER_ID, _RECEIPT_UUID))

    assert result.billing_status is None
    assert result.billing_error_message is None
