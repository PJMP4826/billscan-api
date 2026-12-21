from collections.abc import Callable

from src.application.use_cases.claim_free_rfc_use_case import ClaimFreeRfcUseCase
from src.application.use_cases.persist_fiscal_info_use_case import (
    PersistFiscalInfoUseCase,
)
from src.domain.ports.billing_customer_info_extractor_port import (
    BillingCustomerInfoExtractorPort,
)
from src.domain.ports.data_encryptor import DataEncryptor
from src.domain.ports.rfc_fingerprint_port import RfcFingerprintPort
from src.domain.ports.unit_of_work_port import UnitOfWorkPort
from src.domain.value_objects.user_id import UserId


class CreateFiscalInfoFromCsfUseCase(PersistFiscalInfoUseCase):
    """Registra la información fiscal leída de una Constancia de Situación Fiscal.

    El archivo (PDF, JPG o PNG) se recibe como ``bytes`` + ``mime_type`` porque
    el controller es quien lo extrae del ``UploadFile``; así el caso de uso no
    depende de FastAPI.

    El ``email`` y el ``use_cfdi_code_default`` **no** vienen en la constancia,
    por lo que se piden como parámetros de :meth:`execute`.
    """

    def __init__(
        self,
        unit_of_work_factory: Callable[[], UnitOfWorkPort],
        encryptor: DataEncryptor,
        extractor: BillingCustomerInfoExtractorPort,
        rfc_fingerprint: RfcFingerprintPort,
        claim_free_rfc_use_case: ClaimFreeRfcUseCase,
    ) -> None:
        super().__init__(
            unit_of_work_factory=unit_of_work_factory,
            encryptor=encryptor,
            rfc_fingerprint=rfc_fingerprint,
            claim_free_rfc_use_case=claim_free_rfc_use_case,
        )
        self._extractor = extractor

    async def execute(
        self,
        user_id: UserId,
        file_bytes: bytes,
        mime_type: str,
        email: str,
        use_cfdi_code_default: str,
    ) -> bool:
        """Extrae los datos de la constancia, los encripta y los persiste."""
        fiscal_identity = await self._extractor.extract(
            file_bytes=file_bytes, mime_type=mime_type
        )

        return await self._persist_fiscal_info(
            user_id=user_id.value,
            rfc=fiscal_identity.rfc,
            razon_social=fiscal_identity.razon_social,
            email=email,
            cp=fiscal_identity.cp,
            address=fiscal_identity.address,
            # La constancia puede reportar varios regímenes vigentes: se
            # registran todos y la elección queda para el usuario.
            regimens=fiscal_identity.regimens,
            use_cfdi_code_default=use_cfdi_code_default,
        )
