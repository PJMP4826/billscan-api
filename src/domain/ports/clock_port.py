from abc import ABC, abstractmethod
from datetime import datetime


class ClockPort(ABC):
    """Puerto de reloj para pruebas deterministas de expiración y periodos."""

    @abstractmethod
    def now(self) -> datetime:
        """Devuelve el instante actual con zona horaria (UTC)."""
        pass
