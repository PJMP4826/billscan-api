"""add_provider_session_id_to_receipt_billing_details

Revision ID: f5a9c2e7d1b4
Revises: 9c1f4a7b2d30
Create Date: 2026-12-10

Agrega `provider_session_id`: identificador de sesión/run que devuelve un
proveedor de facturación, agnóstico a su implementación. Permite que el loop
de reconciliación (polling) localice los timbrados en curso de proveedores
que no entregan el resultado por webhook (p.ej. Browser Use Cloud).

El índice parcial acelera la consulta del reconciliador
(`billing_status='PROCESSING' AND provider_session_id IS NOT NULL`).
"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f5a9c2e7d1b4"
down_revision: Union[str, Sequence[str], None] = "9c1f4a7b2d30"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE receipt_billing_details
        ADD COLUMN IF NOT EXISTS provider_session_id TEXT;
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_receipt_billing_details_provider_processing
        ON receipt_billing_details (billing_status, updated_at)
        WHERE provider_session_id IS NOT NULL;
    """)


def downgrade() -> None:
    op.execute(
        "DROP INDEX IF EXISTS ix_receipt_billing_details_provider_processing;"
    )
    op.execute(
        "ALTER TABLE receipt_billing_details "
        "DROP COLUMN IF EXISTS provider_session_id;"
    )
