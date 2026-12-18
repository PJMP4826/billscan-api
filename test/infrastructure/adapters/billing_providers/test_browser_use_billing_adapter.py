import asyncio
import base64
from types import SimpleNamespace
from typing import Any

import pytest
from browser_use_sdk.v4 import (
    APIKeySpendLimitError,
    BrowserSessionStatus,
    BrowserUseError,
    CredentialNotSupportedError,
)

from src.application.commands.invoice_request_command import InvoiceRequestCommand
from src.application.dtos.billing_customer_dto import BillingCustomerInfoDto
from src.application.dtos.invoice_files_dto import InvoiceFiles
from src.domain.enums.billing_status import BillingStatus
from src.domain.enums.invoice_use import InvoiceUse
from src.domain.enums.tax_regime import TaxRegime
from src.infrastructure.adapters.billing_providers import (
    browser_use_billing_adapter as adapter_module,
)
from src.infrastructure.adapters.billing_providers.browser_use_billing_adapter import (
    BrowserUseBillingAdapter,
)
from src.infrastructure.adapters.billing_providers.browser_use_prompt_builder import (
    build_invoice_task,
)
from src.shared.errors.billing_exceptions import BillingProviderError


class _FakeResponse:
    def __init__(self, content: bytes = b"<xml/>") -> None:
        self.content = content
        self.headers = {"Content-Type": "application/xml"}

    def raise_for_status(self) -> None:
        return None


class _FakeAsyncClient:
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        pass

    async def __aenter__(self) -> "_FakeAsyncClient":
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None

    async def get(self, url: str) -> _FakeResponse:
        return _FakeResponse()

    async def put(
        self, url: str, content: bytes, headers: dict[str, str]
    ) -> _FakeResponse:
        return _FakeResponse()


class _FakeFileStorage:
    def __init__(self) -> None:
        self.uploads: list[dict[str, Any]] = []

    async def upload(self, key: str, data: bytes, mime_type: str) -> str:
        self.uploads.append({"key": key, "data": data, "mime_type": mime_type})
        return key


class _FakeWorkspaces:
    def __init__(self, files: list[Any]) -> None:
        self._files = files

    async def create(self, name: str) -> Any:
        return SimpleNamespace(id="workspace-1")

    async def upload_files(self, workspace_id: str, items: list[Any]) -> Any:
        return SimpleNamespace(
            files=[
                SimpleNamespace(id="file-1", upload_url="https://upload.test/put")
            ]
        )

    async def files(
        self, workspace_id: str, prefix: str | None = None, include_urls: bool = True
    ) -> Any:
        selected = [
            f for f in self._files if prefix is None or f.path.startswith(prefix)
        ]
        return SimpleNamespace(files=selected)


class _FakeRuns:
    def __init__(self, run: Any) -> None:
        self._run = run
        self.create_kwargs: dict[str, Any] = {}
        self.cancelled: list[str] = []

    async def create(self, task: str, **kwargs: Any) -> Any:
        self.create_kwargs = kwargs
        return SimpleNamespace(id="run-1", session_id="session-1")

    async def get(self, run_id: str) -> Any:
        return self._run

    async def cancel(self, run_id: str) -> None:
        self.cancelled.append(run_id)


class _FakeBrowsers:
    def __init__(self, browsers: list[Any] | None = None) -> None:
        self._browsers = browsers or []
        self.stopped: list[str] = []

    async def list(self, **kwargs: Any) -> Any:
        return SimpleNamespace(items=self._browsers)

    async def stop(self, browser_id: str) -> None:
        self.stopped.append(browser_id)


class _FakeClient:
    def __init__(
        self, run: Any, files: list[Any], browsers: list[Any] | None = None
    ) -> None:
        self.workspaces = _FakeWorkspaces(files)
        self.runs = _FakeRuns(run)
        self.browsers = _FakeBrowsers(browsers)

    async def __aenter__(self) -> "_FakeClient":
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None


def _request(**overrides: Any) -> InvoiceRequestCommand:
    values: dict[str, Any] = {
        "external_id": "receipt-uuid-1",
        "ticket_image_b64": base64.b64encode(b"fake-image").decode("utf-8"),
        "customer_info": BillingCustomerInfoDto(
            razon_social="ACME SA DE CV",
            rfc="ACM010101AAA",
            email="facturas@acme.mx",
            regimen=TaxRegime.R601,
            cp="06600",
            address="CALLE REFORMA 222",
        ),
        "invoice_use": InvoiceUse.G03,
    }
    values.update(overrides)
    return InvoiceRequestCommand(**values)


def _run(
    *,
    status: str = "completed",
    output: dict[str, Any] | None = None,
    error: str | None = None,
) -> Any:
    return SimpleNamespace(
        status=SimpleNamespace(value=status),
        output=output,
        error=error,
        session_id="session-1",
        workspace_id="workspace-1",
        metadata={"external_id": "receipt-uuid-1"},
    )


def _build_adapter(
    monkeypatch: pytest.MonkeyPatch, client: _FakeClient
) -> tuple[BrowserUseBillingAdapter, _FakeFileStorage]:
    storage = _FakeFileStorage()
    adapter = BrowserUseBillingAdapter(
        api_key="test-key",
        file_storage=storage,
        client_factory=lambda api_key: client,
    )

    async def fake_upload_file(
        client: Any,
        workspace_id: str,
        filename: str,
        data: bytes,
        mime_type: str,
    ) -> Any:
        return SimpleNamespace(id="file-1")

    monkeypatch.setattr(adapter, "_upload_file", fake_upload_file)
    monkeypatch.setattr(adapter_module.httpx, "AsyncClient", _FakeAsyncClient)
    return adapter, storage


def test_build_invoice_task_injects_fiscal_data():
    task = build_invoice_task(_request())

    assert "ACM010101AAA" in task
    assert "ACME SA DE CV" in task
    assert "facturas@acme.mx" in task
    assert "General de Ley Personas Morales" in task
    assert "G03" in task
    assert "Constancia de Situación Fiscal" not in task


def test_build_invoice_task_adds_nonempty_metadata_with_line_breaks():
    metadata = {"folio": "123", "fecha": "2026-12-11"}

    task = build_invoice_task(_request(metadata=metadata))

    assert "5. REFERENCIAS" in task
    assert "6. RESULTADO" in task
    assert (
        '<metadata>\n{\n  "folio": "123",\n  "fecha": "2026-12-11"\n}\n</metadata>'
        in task
    )


@pytest.mark.parametrize("metadata", [None, {}])
def test_build_invoice_task_omits_empty_metadata(metadata: dict[str, Any] | None):
    task = build_invoice_task(_request(metadata=metadata))

    assert "REFERENCIAS" not in task
    assert "5. RESULTADO" in task
    assert "6. RESULTADO" not in task


def test_build_invoice_task_requires_customer_info():
    with pytest.raises(BillingProviderError) as exc_info:
        build_invoice_task(_request(customer_info=None))

    assert exc_info.value.error_code == "BILLING_MISSING_CUSTOMER_INFO"


def test_submit_invoice_is_fast_and_returns_processing(monkeypatch):
    client = _FakeClient(run=_run(output={}), files=[])
    adapter, storage = _build_adapter(monkeypatch, client)

    result = asyncio.run(adapter.submit_invoice(_request()))

    assert result.status is BillingStatus.PROCESSING
    assert result.session_id == "run-1"
    assert result.external_id == "receipt-uuid-1"
    assert storage.uploads == []
    assert client.runs.create_kwargs["max_cost_usd"] == 0.20
    assert client.runs.create_kwargs["attached_file_ids"] == ["file-1"]
    assert client.runs.create_kwargs["metadata"] == {"external_id": "receipt-uuid-1"}


def test_submit_invoice_maps_insufficient_balance(monkeypatch):
    client = _FakeClient(run=_run(output={}), files=[])
    adapter, _ = _build_adapter(monkeypatch, client)

    async def raise_insufficient_balance(task: str, **kwargs: Any) -> Any:
        raise BrowserUseError(402, "Insufficient balance: credits are used up.")

    client.runs.create = raise_insufficient_balance

    with pytest.raises(BillingProviderError) as exc_info:
        asyncio.run(adapter.submit_invoice(_request()))

    assert exc_info.value.error_code == "BILLING_INSUFFICIENT_BALANCE"
    assert "Insufficient balance" in str(exc_info.value)


def test_submit_invoice_maps_spend_limit(monkeypatch):
    client = _FakeClient(run=_run(output={}), files=[])
    adapter, _ = _build_adapter(monkeypatch, client)

    async def raise_spend_limit(task: str, **kwargs: Any) -> Any:
        raise APIKeySpendLimitError(
            402,
            "Monthly spend limit reached.",
            code="spend_limit_exceeded",
            cap=10.0,
            spent=10.0,
        )

    client.runs.create = raise_spend_limit

    with pytest.raises(BillingProviderError) as exc_info:
        asyncio.run(adapter.submit_invoice(_request()))

    assert exc_info.value.error_code == "BILLING_SPEND_LIMIT_EXCEEDED"


def test_submit_invoice_maps_unsupported_credentials_to_auth_error(monkeypatch):
    client = _FakeClient(run=_run(output={}), files=[])
    adapter, _ = _build_adapter(monkeypatch, client)

    async def raise_unsupported_credentials(task: str, **kwargs: Any) -> Any:
        raise CredentialNotSupportedError(400, "Restricted credential.")

    client.runs.create = raise_unsupported_credentials

    with pytest.raises(BillingProviderError) as exc_info:
        asyncio.run(adapter.submit_invoice(_request()))

    assert exc_info.value.error_code == "BILLING_AUTH_ERROR"


def test_submit_invoice_maps_non_billing_browser_use_error_to_provider_error(
    monkeypatch,
):
    client = _FakeClient(run=_run(output={}), files=[])
    adapter, _ = _build_adapter(monkeypatch, client)

    async def raise_browser_use_error(task: str, **kwargs: Any) -> Any:
        raise BrowserUseError(500, "Internal server error.")

    client.runs.create = raise_browser_use_error

    with pytest.raises(BillingProviderError) as exc_info:
        asyncio.run(adapter.submit_invoice(_request()))

    assert exc_info.value.error_code == "BROWSER_USE_ERROR"


def test_get_invoice_status_maps_processing(monkeypatch):
    client = _FakeClient(run=_run(status="running"), files=[])
    adapter, _ = _build_adapter(monkeypatch, client)

    result = asyncio.run(adapter.get_invoice_status("run-1"))

    assert result.status is BillingStatus.PROCESSING
    assert result.external_id == "receipt-uuid-1"


def test_get_invoice_status_maps_completed(monkeypatch):
    client = _FakeClient(
        run=_run(status="completed", output={"facturado": True}), files=[]
    )
    adapter, _ = _build_adapter(monkeypatch, client)

    result = asyncio.run(adapter.get_invoice_status("run-1"))

    assert result.status is BillingStatus.COMPLETED


def test_get_invoice_status_maps_completed_not_invoiced_to_failed(monkeypatch):
    client = _FakeClient(
        run=_run(
            status="completed",
            output={
                "facturado": False,
                "codigo_motivo": "RECEIPT_EXPIRED",
                "motivo": "El ticket ya venció",
                "reintentable": False,
            },
        ),
        files=[],
    )
    adapter, _ = _build_adapter(monkeypatch, client)

    result = asyncio.run(adapter.get_invoice_status("run-1"))

    assert result.status is BillingStatus.FAILED
    assert result.error_code == "RECEIPT_EXPIRED"
    assert "El ticket ya venció" in result.error_message


def test_get_invoice_status_not_invoiced_without_reason_uses_not_invoiced(
    monkeypatch,
):
    client = _FakeClient(
        run=_run(status="completed", output={"facturado": False}),
        files=[],
    )
    adapter, _ = _build_adapter(monkeypatch, client)

    result = asyncio.run(adapter.get_invoice_status("run-1"))

    assert result.status is BillingStatus.FAILED
    assert result.error_code == "NOT_INVOICED"


def test_get_invoice_status_completed_invalid_output_maps_to_failed(monkeypatch):
    client = _FakeClient(run=_run(status="completed", output=None), files=[])
    adapter, _ = _build_adapter(monkeypatch, client)

    result = asyncio.run(adapter.get_invoice_status("run-1"))

    assert result.status is BillingStatus.FAILED
    assert result.error_code == "BROWSER_INVALID_OUTPUT"


def test_get_invoice_status_maps_failed_run(monkeypatch):
    client = _FakeClient(
        run=_run(status="failed", output=None, error="portal caído"), files=[]
    )
    adapter, _ = _build_adapter(monkeypatch, client)

    result = asyncio.run(adapter.get_invoice_status("run-1"))

    assert result.status is BillingStatus.FAILED
    assert result.error_code == "BROWSER_RUN_FAILED"
    assert result.error_message == "portal caído"


def test_get_invoice_status_maps_cancelled_to_failed(monkeypatch):
    client = _FakeClient(run=_run(status="cancelled", output=None), files=[])
    adapter, _ = _build_adapter(monkeypatch, client)

    result = asyncio.run(adapter.get_invoice_status("run-1"))

    assert result.status is BillingStatus.FAILED
    assert result.error_code == "BROWSER_RUN_CANCELLED"


def test_cancel_invoice_cancels_processing_run_and_stops_browsers(monkeypatch):
    browser = SimpleNamespace(id="browser-1", status=BrowserSessionStatus.active)
    client = _FakeClient(run=_run(status="running"), files=[], browsers=[browser])
    adapter, _ = _build_adapter(monkeypatch, client)

    asyncio.run(adapter.cancel_invoice("run-1"))

    assert client.runs.cancelled == ["run-1"]
    assert client.browsers.stopped == ["browser-1"]


def test_cancel_invoice_skips_cancel_for_terminal_run_but_stops_browsers(monkeypatch):
    browser = SimpleNamespace(id="browser-1", status=BrowserSessionStatus.active)
    client = _FakeClient(run=_run(status="completed"), files=[], browsers=[browser])
    adapter, _ = _build_adapter(monkeypatch, client)

    asyncio.run(adapter.cancel_invoice("run-1"))

    assert client.runs.cancelled == []
    assert client.browsers.stopped == ["browser-1"]


def test_cancel_invoice_maps_errors_to_provider_error(monkeypatch):
    client = _FakeClient(run=_run(status="running"), files=[])
    adapter, _ = _build_adapter(monkeypatch, client)

    async def raise_error(run_id: str) -> None:
        raise BrowserUseError(500, "boom")

    client.runs.cancel = raise_error

    with pytest.raises(BillingProviderError) as exc_info:
        asyncio.run(adapter.cancel_invoice("run-1"))

    assert exc_info.value.error_code == "BROWSER_CANCEL_ERROR"


def test_cancel_invoice_treats_already_terminal_conflict_as_benign(monkeypatch):
    browser = SimpleNamespace(id="browser-1", status=BrowserSessionStatus.active)
    client = _FakeClient(run=_run(status="running"), files=[], browsers=[browser])
    adapter, _ = _build_adapter(monkeypatch, client)

    async def raise_conflict(run_id: str) -> None:
        raise BrowserUseError(409, "run already finished")

    client.runs.cancel = raise_conflict

    asyncio.run(adapter.cancel_invoice("run-1"))

    assert client.browsers.stopped == ["browser-1"]


def test_get_invoice_files_resolves_workspace_urls(monkeypatch):
    client = _FakeClient(
        run=_run(
            output={
                "facturado": True,
                "folio_fiscal": "UUID-123",
                "archivo_xml": "outputs/factura.xml",
                "archivo_pdf": "outputs/factura.pdf",
            }
        ),
        files=[
            SimpleNamespace(path="outputs/factura.xml", url="https://files.test/xml"),
            SimpleNamespace(path="outputs/factura.pdf", url="https://files.test/pdf"),
        ],
    )
    adapter, _ = _build_adapter(monkeypatch, client)

    files = asyncio.run(adapter.get_invoice_files("run-1"))

    assert isinstance(files, InvoiceFiles)
    assert files.xml_url == "https://files.test/xml"
    assert files.pdf_url == "https://files.test/pdf"


def test_get_invoice_files_maps_invalid_output_to_provider_error(monkeypatch):
    client = _FakeClient(run=_run(output={"facturado": "invalid"}), files=[])
    adapter, _ = _build_adapter(monkeypatch, client)

    with pytest.raises(BillingProviderError) as exc_info:
        asyncio.run(adapter.get_invoice_files("run-1"))

    assert exc_info.value.error_code == "BROWSER_INVALID_OUTPUT"
    assert "salida estructurada inválida" in exc_info.value.get_message().lower()


def test_download_invoice_file_returns_bytes(monkeypatch):
    client = _FakeClient(run=_run(output={}), files=[])
    adapter, _ = _build_adapter(monkeypatch, client)

    data, mime_type = asyncio.run(
        adapter.download_invoice_file("https://files.test/xml")
    )

    assert data == b"<xml/>"
    assert mime_type == "application/xml"


def test_submit_invoice_rejects_invalid_base64():
    adapter = BrowserUseBillingAdapter(
        api_key="test-key", file_storage=_FakeFileStorage()
    )

    with pytest.raises(BillingProviderError) as exc_info:
        asyncio.run(adapter.submit_invoice(_request(ticket_image_b64="not-base64")))

    assert exc_info.value.error_code == "BILLING_INVALID_TICKET_IMAGE"


def test_upload_file_presigns_and_puts_ticket(monkeypatch):
    client = _FakeClient(run=_run(output={}), files=[])
    adapter = BrowserUseBillingAdapter(
        api_key="test-key", file_storage=_FakeFileStorage()
    )
    monkeypatch.setattr(adapter_module.httpx, "AsyncClient", _FakeAsyncClient)

    uploaded = asyncio.run(
        adapter._upload_file(
            client=client,
            workspace_id="workspace-1",
            filename="ticket.jpg",
            data=b"fake-image",
            mime_type="image/jpeg",
        )
    )

    assert uploaded.id == "file-1"
