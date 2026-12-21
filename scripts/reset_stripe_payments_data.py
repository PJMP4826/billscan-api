"""Reset manual de datos de usuarios, recibos y facturación para Fase 0."""

import argparse
import asyncio
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import text

from src.infrastructure.database.sql.sql_database_connection_manager import (
    SQLDatabaseConnectionManager,
)

TABLES = ("users", "receipts", "fiscal_info", "regimenes")
COUNT_QUERY = "SELECT COUNT(*) FROM {}"
RESET_QUERY = f"TRUNCATE TABLE {', '.join(TABLES)} RESTART IDENTITY CASCADE;"


async def _run(reset: bool) -> None:
    manager = SQLDatabaseConnectionManager()
    try:
        async with manager.engine.begin() as conn:
            counts = {}
            for table in TABLES:
                result = await conn.execute(text(COUNT_QUERY.format(table)))
                counts[table] = int(result.scalar_one())

            for table, count in counts.items():
                print(f"{table}: {count} filas")

            if not reset:
                print(
                    "Dry-run: no se borraron datos. "
                    "Usa --yes para ejecutar el reset."
                )
                return

            await conn.execute(text(RESET_QUERY))
            print(
                "Reset completado: tablas de usuarios, recibos, perfiles "
                "fiscales y regímenes vaciadas."
            )
    finally:
        await manager.close()


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Borra usuarios, recibos, perfiles fiscales y datos relacionados."
        )
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Confirma la ejecución destructiva del reset.",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    asyncio.run(_run(reset=args.yes))


if __name__ == "__main__":
    main()
