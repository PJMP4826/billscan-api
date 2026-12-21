import asyncio
from datetime import date
from typing import Any

import pytest

from src.application.dtos.billing_customer_regime_dto import BillingCustomerRegimeDto
from src.application.dtos.csf_fiscal_identity_dto import CsfFiscalIdentityDto
from src.application.use_cases.claim_free_rfc_use_case import ClaimFreeRfcUseCase
from src.application.use_cases.create_fiscal_info_from_csf_use_case import (
    CreateFiscalInfoFromCsfUseCase,
)
from src.domain.entities.user_subscription import UserSubscription
from src.domain.enums.tax_regime import TaxRegime
from src.domain.value_objects.user_id import UserId
from src.shared.errors.base_exception import BadRequestError

_USER_ID = "ac9890c6-194b-4b7e-9aa0-2caae7db6c17"
_PDF_BYTES = b"%PDF-1.4\n%fake\n"


class _FakeEncryptor:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def encrypt(self, value: str) -> str:
        self.calls.append(value)
        return f"enc({value})"


class _FakeRfcFingerprint:
    def fingerprint(self, rfc: str) -> str:
        return f"hash:{rfc.strip().upper()}"


class _FakeFiscalInfoRepository:
    def __init__(self) -> None:
        self.inserted: list[dict[str, Any]] = []
        self.regimens_by_fiscal_info: dict[int, list[tuple[str, str, Any]]] = {}
        self.ids_by_user: dict[str, int] = {}
        self.hashes_by_user: dict[str, str] = {}

    async def upsert_fiscal_info(self, **kwargs: Any) -> tuple[int, bool]:
        self.inserted.append(kwargs)
        user_id = kwargs["user_id"]
        self.hashes_by_user[user_id] = kwargs["rfc_hash"]
        created = user_id not in self.ids_by_user
        if created:
            self.ids_by_user[user_id] = 42
        return self.ids_by_user[user_id], created

    async def get_rfc_hash_by_user_id(self, user_id: str) -> str | None:
        return self.hashes_by_user.get(user_id)

    async def replace_regimens(
        self, fiscal_info_id: int, regimens: list[tuple[str, str, Any]]
    ) -> None:
        self.regimens_by_fiscal_info[fiscal_info_id] = list(regimens)


class _FakeUserSubscriptionRepository:
    def __init__(self) -> None:
        self.subscriptions: dict[str, UserSubscription] = {}

    async def insert_free_if_not_exists(self, user_id: str) -> UserSubscription:
        if user_id not in self.subscriptions:
            self.subscriptions[user_id] = UserSubscription(user_id=user_id)
        return self.subscriptions[user_id]

    async def get_by_user_id(
        self, user_id: str, *, for_update: bool = False
    ) -> UserSubscription | None:
        return self.subscriptions.get(user_id)

    async def save(self, subscription: UserSubscription) -> None:
        self.subscriptions[subscription.user_id] = subscription


class _FakeFreeRfcClaimRepository:
    async def find_by_rfc_hash(self, rfc_hash: str, *, for_update: bool = False):
        return None

    async def find_by_user_id(self, user_id: str):
        return None

    async def claim_or_get(self, *, rfc_hash: str, user_id: str, first_receipt_id: int):
        raise AssertionError("El guardado fiscal no debe crear claims")


class _FakeUnitOfWork:
    def __init__(self, fiscal_repository: _FakeFiscalInfoRepository) -> None:
        self.fiscal_info = fiscal_repository
        self.user_subscriptions = _FakeUserSubscriptionRepository()
        self.free_rfc_claims = _FakeFreeRfcClaimRepository()

    async def __aenter__(self) -> "_FakeUnitOfWork":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None


class _FakeExtractor:
    def __init__(self, dto: CsfFiscalIdentityDto | None = None) -> None:
        self._dto = dto
        self.calls: list[dict[str, Any]] = []

    async def extract(self, file_bytes: bytes, mime_type: str) -> CsfFiscalIdentityDto:
        self.calls.append({"file_bytes": file_bytes, "mime_type": mime_type})
        if self._dto is None:
            raise BadRequestError("La constancia no es legible")
        return self._dto


def _csf_dto(*regimens: TaxRegime) -> CsfFiscalIdentityDto:
    return CsfFiscalIdentityDto(
        razon_social="ACME SA DE CV",
        rfc="ACM010101AAA",
        cp="06600",
        regimens=[BillingCustomerRegimeDto(code=regimen) for regimen in regimens],
        address="CALLE REFORMA 222, JUAREZ, CUAUHTEMOC, CIUDAD DE MEXICO",
    )


def _build_use_case(dto: CsfFiscalIdentityDto | None = None) -> tuple[
    CreateFiscalInfoFromCsfUseCase,
    _FakeFiscalInfoRepository,
    _FakeEncryptor,
    _FakeExtractor,
]:
    repository = _FakeFiscalInfoRepository()
    encryptor = _FakeEncryptor()
    extractor = _FakeExtractor(dto)

    use_case = CreateFiscalInfoFromCsfUseCase(
        unit_of_work_factory=lambda: _FakeUnitOfWork(repository),  # type: ignore[arg-type]
        encryptor=encryptor,  # type: ignore[arg-type]
        extractor=extractor,  # type: ignore[arg-type]
        rfc_fingerprint=_FakeRfcFingerprint(),  # type: ignore[arg-type]
        claim_free_rfc_use_case=ClaimFreeRfcUseCase(  # type: ignore[arg-type]
            claim_repository=_FakeFreeRfcClaimRepository()
        ),
    )
    return use_case, repository, encryptor, extractor


def test_execute_persists_all_regimens_from_csf():
    dto = _csf_dto(TaxRegime.R601, TaxRegime.R612)
    use_case, repository, _, extractor = _build_use_case(dto)

    asyncio.run(
        use_case.execute(
            user_id=UserId(_USER_ID),
            file_bytes=_PDF_BYTES,
            mime_type="application/pdf",
            email="facturas@acme.mx",
            use_cfdi_code_default="G03",
        )
    )

    # El archivo se delega al extractor tal cual lo recibió el caso de uso
    assert extractor.calls == [
        {"file_bytes": _PDF_BYTES, "mime_type": "application/pdf"}
    ]

    # Un solo registro de info fiscal, con los datos de la constancia
    assert len(repository.inserted) == 1
    inserted = repository.inserted[0]
    assert inserted["user_id"] == _USER_ID
    assert inserted["rfc"] == "enc(ACM010101AAA)"
    assert inserted["rfc_hash"] == "hash:ACM010101AAA"
    assert inserted["razon_social"] == "enc(ACME SA DE CV)"
    assert inserted["email"] == "enc(facturas@acme.mx)"
    assert inserted["cp"] == "enc(06600)"
    assert (
        inserted["address"]
        == "enc(CALLE REFORMA 222, JUAREZ, CUAUHTEMOC, CIUDAD DE MEXICO)"
    )
    assert inserted["use_cfdi_code_default"] == "G03"

    # La constancia trae dos regímenes vigentes: se guardan los dos
    saved_regimens = repository.regimens_by_fiscal_info[42]
    assert len(saved_regimens) == 2
    assert [r[0] for r in saved_regimens] == ["601", "612"]
    assert all(r[2] == date.today() for r in saved_regimens)
    assert saved_regimens[0][1] == TaxRegime.R601.description


def test_execute_does_not_encrypt_empty_address():
    dto = CsfFiscalIdentityDto(
        razon_social="ACME SA DE CV",
        rfc="ACM010101AAA",
        cp="06600",
        regimens=[BillingCustomerRegimeDto(code=TaxRegime.R601)],
        address=None,
    )
    use_case, repository, _, _ = _build_use_case(dto)

    asyncio.run(
        use_case.execute(
            user_id=UserId(_USER_ID),
            file_bytes=_PDF_BYTES,
            mime_type="application/pdf",
            email="facturas@acme.mx",
            use_cfdi_code_default="G03",
        )
    )

    assert repository.inserted[0]["address"] is None


def test_execute_propagates_bad_request_from_extractor():
    use_case, repository, _, _ = _build_use_case(None)

    with pytest.raises(BadRequestError):
        asyncio.run(
            use_case.execute(
                user_id=UserId(_USER_ID),
                file_bytes=b"no-es-un-pdf",
                mime_type="application/pdf",
                email="facturas@acme.mx",
                use_cfdi_code_default="G03",
            )
        )

    # Nada se persiste si el extractor falla
    assert repository.inserted == []
    assert repository.regimens_by_fiscal_info == {}
