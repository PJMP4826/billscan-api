from typing import Any

from src.application.dtos.receipt_detail_dto import ReceiptDetailDto
from src.domain.ports.file_storage_port import FileStoragePort
from src.domain.ports.repositories.receipt_billing_detail_repository_port import (
    ReceiptBillingDetailRepositoryPort,
)
from src.domain.ports.repositories.receipt_image_repository_port import (
    ReceiptImageRepositoryPort,
)
from src.domain.ports.repositories.receipt_repository_port import (
    ReceiptRepositoryPort,
)
from src.domain.value_objects.billing_failure import BillingFailure
from src.domain.value_objects.user_id import UserId


class GetReceiptDetailUseCase:
    def __init__(
        self,
        file_storage: FileStoragePort,
        receipt_repository: ReceiptRepositoryPort,
        receipt_image_repository: ReceiptImageRepositoryPort,
        billing_detail_repository: ReceiptBillingDetailRepositoryPort,
    ) -> None:
        self._file_storage = file_storage
        self._receipt_repository = receipt_repository
        self._receipt_image_repository = receipt_image_repository
        self._billing_detail_repository = billing_detail_repository

    async def execute(self, user_id: UserId, receipt_uuid: str) -> ReceiptDetailDto:
        receipt = await self._receipt_repository.find_by_uuid(
            user_id.value, receipt_uuid
        )
        file_key = await self._receipt_image_repository.find_key_by_receipt_uuid(
            user_id=user_id.value,
            receipt_uuid=receipt.receipt_uuid,
        )
        file_url = await self._file_storage.get_url(str(file_key))

        billing_detail = await self._find_billing_detail(receipt.receipt_uuid)

        return ReceiptDetailDto(
            receipt=receipt,
            file_url=file_url,
            billing_status=self._billing_status(billing_detail),
            billing_error_message=self._billing_error_message(billing_detail),
        )

    async def _find_billing_detail(
        self, receipt_uuid: str
    ) -> dict[str, Any] | None:
        receipt_id = await self._receipt_repository.find_id_by_uuid(
            receipt_uuid=receipt_uuid
        )
        if receipt_id is None:
            return None
        return await self._billing_detail_repository.find_by_receipt_id(
            receipt_id=receipt_id
        )

    @staticmethod
    def _billing_status(detail: dict[str, Any] | None) -> str | None:
        if detail is None:
            return None
        status = detail.get("billing_status")
        return str(status) if status is not None else None

    @staticmethod
    def _billing_error_message(detail: dict[str, Any] | None) -> str | None:
        if detail is None:
            return None

        status = detail.get("billing_status")
        error_code = detail.get("billing_error_code")
        if not BillingFailure.is_user_facing(status, error_code):
            return None

        message = detail.get("billing_error_message")
        return str(message) if message is not None else None
