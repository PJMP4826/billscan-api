from abc import abstractmethod

from src.domain.ports.billing_provider import BillingProviderPort


class CancellableBillingProviderPort(BillingProviderPort):
    """
    Billing provider that can actively cancel an in-flight invoice run.

    Kept separate from BillingProviderPort intentionally:
    - Not all providers expose a cancellation API (e.g. webhook-only flows).
    - Only providers with long-running/polling flows need it (Browser Use).

    Callers should treat cancellation as best-effort: it frees provider
    resources and reduces the chance of a late invoice, but it cannot undo a
    timbrado that the external portal already performed.
    """

    @abstractmethod
    async def cancel_invoice(self, session_id: str) -> None:
        """
        Cancel the invoice run identified by `session_id`, if still running.

        Must be idempotent: if the run already reached a terminal state, it
        should not raise. Implementations should also release any lingering
        provider resources (e.g. browsers) on a best-effort basis.

        Raises:
            BillingProviderError: if the cancellation request fails for a
                reason other than the run already being terminal.
        """
        ...
