"""stripe_payments_and_subscriptions

Revision ID: 8a1f3c7d9e20
Revises: f5a9c2e7d1b4
Create Date: 2026-12-20

Agrega el esquema de suscripciones, pagos, eventos de pago, claims de RFC y la
nueva cuota por usuario/periodo, incluyendo snapshots del límite contratado. La
migración no borra datos: exige que el reset manual se haya ejecutado antes.
"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "8a1f3c7d9e20"
down_revision: Union[str, Sequence[str], None] = "f5a9c2e7d1b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE user_subscriptions (
            id BIGSERIAL PRIMARY KEY,
            user_id VARCHAR(255) NOT NULL UNIQUE
                REFERENCES users(id) ON DELETE CASCADE,
            plan_code VARCHAR(32) NOT NULL DEFAULT 'free'
                CHECK (plan_code IN ('free', 'emprendedor', 'standard', 'pro', 'plus')),
            status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE'
                CHECK (status IN ('ACTIVE', 'EXPIRED')),
            current_period_start TIMESTAMP WITH TIME ZONE,
            current_period_end TIMESTAMP WITH TIME ZONE,
            first_paid_at TIMESTAMP WITH TIME ZONE,
            contracted_invoices_limit INTEGER,
            created_at TIMESTAMP WITH TIME ZONE
                DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE
                DEFAULT CURRENT_TIMESTAMP NOT NULL,
            CONSTRAINT chk_user_subscriptions_free_period
                CHECK (
                    plan_code <> 'free'
                    OR (
                        current_period_start IS NULL
                        AND current_period_end IS NULL
                        AND first_paid_at IS NULL
                        AND contracted_invoices_limit IS NULL
                    )
                ),
            CONSTRAINT chk_user_subscriptions_active_paid_period
                CHECK (
                    status <> 'ACTIVE'
                    OR plan_code = 'free'
                    OR (
                        current_period_start IS NOT NULL
                        AND current_period_end IS NOT NULL
                    )
                ),
            CONSTRAINT chk_user_subscriptions_paid_contracted_invoices_limit
                CHECK (
                    plan_code = 'free'
                    OR (contracted_invoices_limit IS NOT NULL AND contracted_invoices_limit > 0)
                ),
            CONSTRAINT chk_user_subscriptions_period_order
                CHECK (
                    current_period_start IS NULL
                    OR current_period_end IS NULL
                    OR current_period_end > current_period_start
                )
        );
    """)

    op.execute("""
        CREATE INDEX idx_user_subscriptions_status_period_end
        ON user_subscriptions(status, current_period_end);
    """)

    op.execute("""
        CREATE TABLE payments (
            id BIGSERIAL PRIMARY KEY,
            user_id VARCHAR(255) REFERENCES users(id) ON DELETE SET NULL,
            plan_code VARCHAR(32) NOT NULL
                CHECK (plan_code IN ('free', 'emprendedor', 'standard', 'pro', 'plus')),
            amount_centavos INTEGER NOT NULL CHECK (amount_centavos > 0),
            contracted_invoices_limit INTEGER NOT NULL CHECK (contracted_invoices_limit > 0),
            currency CHAR(3) NOT NULL DEFAULT 'mxn' CHECK (currency = 'mxn'),
            status VARCHAR(20) NOT NULL DEFAULT 'PENDING'
                CHECK (
                    status IN (
                        'PENDING',
                        'PROCESSING',
                        'SUCCEEDED',
                        'FAILED',
                        'CANCELED',
                        'REVIEW'
                    )
                ),
            provider VARCHAR(32) NOT NULL
                CHECK (provider IN ('stripe', 'google_play_billing')),
            provider_payment_id VARCHAR(255),
            checkout_token TEXT,
            idempotency_key VARCHAR(255),
            failure_code VARCHAR(100),
            failure_message TEXT,
            metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
            period_start TIMESTAMP WITH TIME ZONE,
            period_end TIMESTAMP WITH TIME ZONE,
            last_event_at TIMESTAMP WITH TIME ZONE,
            created_at TIMESTAMP WITH TIME ZONE
                DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE
                DEFAULT CURRENT_TIMESTAMP NOT NULL,
            confirmed_at TIMESTAMP WITH TIME ZONE,
            failed_at TIMESTAMP WITH TIME ZONE,
            canceled_at TIMESTAMP WITH TIME ZONE,
            CONSTRAINT chk_payments_succeeded_fields
                CHECK (
                    status <> 'SUCCEEDED'
                    OR (
                        confirmed_at IS NOT NULL
                        AND period_start IS NOT NULL
                        AND period_end IS NOT NULL
                    )
                ),
            CONSTRAINT chk_payments_period_order
                CHECK (
                    period_start IS NULL
                    OR period_end IS NULL
                    OR period_end > period_start
                )
        );
    """)

    op.execute("""
        CREATE UNIQUE INDEX uq_payments_provider_payment_id
        ON payments(provider, provider_payment_id)
        WHERE provider_payment_id IS NOT NULL;
    """)

    op.execute("""
        CREATE UNIQUE INDEX uq_payments_idempotency_key
        ON payments(idempotency_key)
        WHERE idempotency_key IS NOT NULL;
    """)

    op.execute("""
        CREATE INDEX idx_payments_user_status_created_at
        ON payments(user_id, status, created_at DESC);
    """)

    op.execute("""
        CREATE INDEX idx_payments_status_created_at
        ON payments(status, created_at);
    """)

    op.execute("""
        CREATE TABLE payment_events (
            id BIGSERIAL PRIMARY KEY,
            provider VARCHAR(32) NOT NULL
                CHECK (provider IN ('stripe', 'google_play_billing')),
            provider_event_id VARCHAR(255) NOT NULL,
            event_type VARCHAR(100) NOT NULL,
            environment VARCHAR(10) NOT NULL
                CHECK (environment IN ('LIVE', 'TEST')),
            payment_id BIGINT REFERENCES payments(id) ON DELETE SET NULL,
            payload JSONB NOT NULL,
            outcome VARCHAR(20) NOT NULL DEFAULT 'RECEIVED'
                CHECK (outcome IN ('RECEIVED', 'PROCESSED', 'IGNORED', 'FAILED')),
            occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
            received_at TIMESTAMP WITH TIME ZONE
                DEFAULT CURRENT_TIMESTAMP NOT NULL,
            processed_at TIMESTAMP WITH TIME ZONE,
            CONSTRAINT uq_payment_events_provider_event
                UNIQUE (provider, provider_event_id)
        );
    """)

    op.execute("""
        CREATE INDEX idx_payment_events_event_type_occurred_at
        ON payment_events(event_type, occurred_at);
    """)

    op.execute("""
        CREATE INDEX idx_payment_events_payment_id
        ON payment_events(payment_id);
    """)

    op.execute("""
        CREATE TABLE free_rfc_claims (
            id BIGSERIAL PRIMARY KEY,
            rfc_hash VARCHAR(64) NOT NULL UNIQUE,
            user_id VARCHAR(255) REFERENCES users(id) ON DELETE SET NULL,
            first_receipt_id BIGINT REFERENCES receipts(id) ON DELETE SET NULL,
            created_at TIMESTAMP WITH TIME ZONE
                DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
    """)

    op.execute("""
        CREATE INDEX idx_free_rfc_claims_user_id
        ON free_rfc_claims(user_id);
    """)

    op.execute("""
        ALTER TABLE fiscal_info
        ADD COLUMN rfc_hash VARCHAR(64) NOT NULL;
    """)

    op.execute("""
        CREATE INDEX idx_fiscal_info_rfc_hash
        ON fiscal_info(rfc_hash);
    """)

    op.execute("DROP TABLE invoice_quota_usages CASCADE;")

    op.execute("""
        CREATE TABLE invoice_quota_usages (
            id BIGSERIAL PRIMARY KEY,
            user_id VARCHAR(255) NOT NULL
                REFERENCES users(id) ON DELETE CASCADE,
            period_start TIMESTAMP WITH TIME ZONE,
            rfc_hash VARCHAR(64) NOT NULL,
            receipt_id BIGINT NOT NULL UNIQUE
                REFERENCES receipts(id) ON DELETE CASCADE,
            status VARCHAR(20) NOT NULL DEFAULT 'RESERVED'
                CHECK (status IN ('RESERVED', 'CONSUMED', 'RELEASED')),
            created_at TIMESTAMP WITH TIME ZONE
                DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
    """)

    op.execute("""
        CREATE INDEX idx_invoice_quota_usages_user_period_status
        ON invoice_quota_usages(user_id, period_start, status);
    """)

    op.execute("""
        CREATE INDEX idx_invoice_quota_usages_rfc_hash
        ON invoice_quota_usages(rfc_hash);
    """)

    op.execute("""
        CREATE INDEX idx_invoice_quota_usages_status
        ON invoice_quota_usages(status);
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS payment_events CASCADE;")
    op.execute("DROP TABLE IF EXISTS payments CASCADE;")
    op.execute("DROP TABLE IF EXISTS user_subscriptions CASCADE;")
    op.execute("DROP TABLE IF EXISTS free_rfc_claims CASCADE;")

    op.execute("DROP TABLE IF EXISTS invoice_quota_usages CASCADE;")
    op.execute("""
        CREATE TABLE invoice_quota_usages (
            id BIGSERIAL PRIMARY KEY,
            rfc_hash VARCHAR(64) NOT NULL,
            receipt_id BIGINT NOT NULL UNIQUE
                REFERENCES receipts(id) ON DELETE CASCADE,
            status VARCHAR(20) NOT NULL DEFAULT 'RESERVED'
                CHECK (status IN ('RESERVED', 'CONSUMED', 'RELEASED')),
            created_at TIMESTAMP WITH TIME ZONE
                DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_invoice_quota_usages_rfc_hash
        ON invoice_quota_usages(rfc_hash);
    """)

    op.execute("DROP INDEX IF EXISTS idx_fiscal_info_rfc_hash;")
    op.execute("ALTER TABLE fiscal_info DROP COLUMN IF EXISTS rfc_hash;")
