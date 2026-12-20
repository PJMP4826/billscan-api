from calendar import monthrange
from datetime import datetime, timezone, tzinfo
from zoneinfo import ZoneInfo

DEFAULT_TIMEZONE = "America/Mexico_City"


class PeriodCalculator:
    """Calcula el fin de un periodo pagado por aniversario exacto.

    El periodo inicia en el instante exacto de confirmación del pago y dura un
    mes calendario en `America/Mexico_City`. Si el día de aniversario no existe
    en el mes siguiente, el fin se ajusta al último día de ese mes.
    """

    def __init__(self, timezone_name: str = DEFAULT_TIMEZONE) -> None:
        if not isinstance(timezone_name, str) or not timezone_name.strip(): # type: ignore
            raise ValueError("timezone_name must not be empty.")
        self._timezone_name = timezone_name
        self._timezone: tzinfo = ZoneInfo(timezone_name)

    @property
    def timezone_name(self) -> str:
        return self._timezone_name

    def calculate(self, start: datetime) -> tuple[datetime, datetime]:
        """Devuelve `(start, end)` en UTC para el periodo que inicia en `start`.

        `start` debe ser timezone-aware. El fin se calcula en la zona local
        configurada y se devuelve convertido a UTC.
        """

        if start.tzinfo is None or start.utcoffset() is None:
            raise ValueError("start must be timezone-aware.")

        local_start = start.astimezone(self._timezone)

        next_year = local_start.year
        next_month = local_start.month + 1
        if next_month > 12:
            next_month = 1
            next_year += 1

        last_day = monthrange(next_year, next_month)[1]
        next_day = min(local_start.day, last_day)

        local_end = local_start.replace(
            year=next_year, month=next_month, day=next_day
        )
        return start.astimezone(timezone.utc), local_end.astimezone(timezone.utc)
