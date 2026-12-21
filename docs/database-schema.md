# Database Schema - billscan-api

> Diagrama generado a partir del historial de migraciones de Alembic (20 migraciones).
> Última migración: `8a1f3c7d9e20` (2026-12-20)

## Entity Relationship Diagram

```mermaid
erDiagram
    users {
        varchar id PK "VARCHAR(255)"
        varchar email UK "VARCHAR(255) NOT NULL"
        timestamptz created_at "DEFAULT NOW()"
    }

    push_tokens {
        bigserial id PK
        varchar user_id FK "VARCHAR(255) NOT NULL"
        varchar token UK "VARCHAR(255) NOT NULL, UNIQUE"
        varchar platform "VARCHAR(16) NOT NULL, CHECK android|ios"
        timestamptz created_at "DEFAULT NOW()"
        timestamptz updated_at "DEFAULT NOW()"
    }

    fiscal_info {
        bigserial id PK
        varchar user_id FK "VARCHAR(255) NOT NULL, UNIQUE"
        varchar rfc "VARCHAR(255) NOT NULL"
        varchar razon_social "VARCHAR(255) NOT NULL"
        varchar email "VARCHAR(255) NOT NULL"
        varchar cp "VARCHAR(255) NOT NULL"
        text address "NULLABLE"
        varchar use_cfdi_default "VARCHAR(50) DEFAULT 'G03'"
        varchar rfc_hash "VARCHAR(64) NOT NULL, INDEX"
    }

    regimenes {
        bigserial id PK
        bigint fiscal_info FK "NOT NULL"
        varchar regimen_code "VARCHAR(255) NOT NULL"
        varchar regimen_description "VARCHAR(255) NOT NULL"
        date fecha_alta "NOT NULL"
    }

    merchants {
        bigserial id PK
        varchar name "VARCHAR(255) NOT NULL"
        text tax_id "NULLABLE"
        text address "NULLABLE"
        text branch_id "NULLABLE"
        varchar phone "VARCHAR(50) NULLABLE"
        timestamptz created_at "DEFAULT NOW()"
    }

    payment_methods {
        varchar code PK "VARCHAR(10)"
        varchar description "VARCHAR(100) NOT NULL"
    }

    receipts {
        bigserial id PK
        varchar receipt_uuid UK "VARCHAR(36) UNIQUE NOT NULL"
        varchar user_id FK "VARCHAR(255) NULLABLE"
        bigint merchant_id FK "NOT NULL"
        varchar payment_method_code FK "VARCHAR(10) NULLABLE"
        date transaction_date "NULLABLE"
        time transaction_time "NULLABLE"
        varchar ticket_number "VARCHAR(100)"
        varchar pos_id "VARCHAR(50)"
        varchar cashier "VARCHAR(100)"
        numeric subtotal "NUMERIC(15,2)"
        numeric total_discount "NUMERIC(15,2) DEFAULT 0"
        numeric total "NUMERIC(15,2) NOT NULL"
        numeric amount_paid "NUMERIC(15,2) NOT NULL"
        numeric change "NUMERIC(15,2)"
        varchar card_last_four "VARCHAR(10)"
        varchar authorization_code "VARCHAR(100)"
        text context_notes "NULLABLE"
        jsonb extra_metadata "NULLABLE"
        timestamptz created_at "DEFAULT NOW()"
        timestamptz updated_at "DEFAULT NOW()"
    }

    receipt_payments {
        bigserial id PK
        bigint receipt_id FK "NOT NULL"
        varchar payment_method_code FK "VARCHAR(10) NOT NULL"
        numeric amount "NUMERIC(15,2) NOT NULL"
        varchar card_last_four "VARCHAR(10)"
        varchar authorization_code "VARCHAR(100)"
        timestamptz created_at "DEFAULT NOW()"
    }

    receipt_billing_details {
        bigint receipt_id PK "FK"
        boolean is_billable "DEFAULT FALSE"
        boolean has_qr_code "DEFAULT FALSE"
        text billing_url "NULLABLE"
        text barcode "NULLABLE"
        text billing_code "NULLABLE"
        date expiration_date "NULLABLE"
        jsonb billing_metadata "NULLABLE"
        varchar uso_cfdi "VARCHAR(10) NULLABLE"
        varchar regimen_code "VARCHAR(10) NULLABLE"
        varchar facturagpt_session_id "VARCHAR(100)"
        varchar billing_status "VARCHAR(50) DEFAULT 'NOT_REQUESTED'"
        varchar billing_error_code "VARCHAR(100)"
        text billing_error_message "NULLABLE"
        timestamptz updated_at "DEFAULT NOW()"
        jsonb cfdi_summary "NULLABLE"
        timestamptz completed_at "NULLABLE"
    }

    billing_files {
        bigserial id PK
        bigint receipt_id FK "NOT NULL"
        varchar file_type "VARCHAR(10) NULLABLE"
        varchar file_key "VARCHAR(255) NOT NULL"
        varchar mime_type "VARCHAR(50)"
        timestamptz created_at "DEFAULT NOW()"
    }

    receipt_items {
        bigserial id PK
        bigint receipt_id FK "NOT NULL"
        float quantity "NOT NULL"
        varchar description "VARCHAR(500) NOT NULL"
        varchar sku "VARCHAR(100)"
        numeric unit_price "NUMERIC(15,2)"
        numeric total_price "NUMERIC(15,2) NOT NULL"
        numeric discount "NUMERIC(15,2) DEFAULT 0"
        jsonb item_metadata "NULLABLE"
    }

    receipt_taxes {
        bigserial id PK
        bigint receipt_id FK "NOT NULL"
        varchar tax_name "VARCHAR(50) NOT NULL"
        numeric tax_rate "NUMERIC(5,2)"
        numeric amount "NUMERIC(15,2) NOT NULL"
    }

    receipt_images {
        bigserial id PK
        bigint receipt_id FK "NULLABLE"
        varchar file_key "VARCHAR(255) NOT NULL"
        varchar mime_type "VARCHAR(50) DEFAULT 'image/jpeg'"
        int page_number "DEFAULT 1"
        timestamptz created_at "DEFAULT NOW()"
        bigint receipt_job_id FK "NOT NULL"
    }

    receipt_jobs_details {
        bigserial id PK
        varchar user_id FK "VARCHAR(255) NOT NULL"
        varchar job_name "VARCHAR(255) NOT NULL"
        text status "CHECK: RECEIVED|EXTRACTING|COMPLETED|FAILED"
        text error_message "NULLABLE"
        bigint receipt_id FK "NULLABLE"
        timestamptz created_at "DEFAULT NOW()"
        timestamptz updated_at "DEFAULT NOW()"
    }

    facturagpt_webhooks {
        varchar idempotency_key PK "VARCHAR(255)"
        varchar event_type "VARCHAR(50) NOT NULL"
        varchar session_id "VARCHAR(100) NOT NULL"
        jsonb payload "NOT NULL"
        timestamptz processed_at "NULLABLE"
        timestamptz received_at "DEFAULT NOW()"
        text last_error "NULLABLE"
        bigint receipt_id FK "NULLABLE"
    }

    billing_attempts {
        bigserial id PK
        bigint receipt_id FK "NOT NULL"
        varchar session_id "VARCHAR(100)"
        varchar status "VARCHAR(50) NOT NULL"
        timestamptz attempted_at "DEFAULT NOW()"
        varchar error_code "VARCHAR(100)"
        text error_message "NULLABLE"
        jsonb response_payload "NULLABLE"
    }

    user_subscriptions {
        bigserial id PK
        varchar user_id FK "VARCHAR(255) NOT NULL, UNIQUE"
        varchar plan_code "VARCHAR(32) NOT NULL, DEFAULT 'free', CHECK free|emprendedor|standard|pro|plus"
        varchar status "VARCHAR(20) NOT NULL, DEFAULT 'ACTIVE', CHECK ACTIVE|EXPIRED"
        timestamptz current_period_start "NULLABLE"
        timestamptz current_period_end "NULLABLE"
        timestamptz first_paid_at "NULLABLE"
        integer contracted_invoices_limit "NULLABLE; NULL para FREE, > 0 para pagado"
        timestamptz created_at "DEFAULT NOW()"
        timestamptz updated_at "DEFAULT NOW()"
    }

    payments {
        bigserial id PK
        varchar user_id FK "VARCHAR(255) NULLABLE"
        varchar plan_code "VARCHAR(32) NOT NULL, CHECK free|emprendedor|standard|pro|plus"
        integer amount_centavos "NOT NULL, CHECK > 0"
        integer contracted_invoices_limit "NOT NULL, CHECK > 0"
        varchar currency "CHAR(3) NOT NULL, DEFAULT 'mxn', CHECK = 'mxn'"
        varchar status "VARCHAR(20) NOT NULL, DEFAULT 'PENDING', CHECK PENDING|PROCESSING|SUCCEEDED|FAILED|CANCELED|REVIEW"
        varchar provider "VARCHAR(32) NOT NULL, CHECK stripe|google_play_billing"
        varchar provider_payment_id "VARCHAR(255) NULLABLE, UNIQUE parcial(provider, provider_payment_id)"
        text checkout_token "NULLABLE"
        varchar idempotency_key "VARCHAR(255) NULLABLE, UNIQUE parcial"
        varchar failure_code "VARCHAR(100) NULLABLE"
        text failure_message "NULLABLE"
        jsonb metadata "NOT NULL DEFAULT '{}'"
        timestamptz period_start "NULLABLE"
        timestamptz period_end "NULLABLE"
        timestamptz last_event_at "NULLABLE"
        timestamptz created_at "DEFAULT NOW()"
        timestamptz updated_at "DEFAULT NOW()"
        timestamptz confirmed_at "NULLABLE"
        timestamptz failed_at "NULLABLE"
        timestamptz canceled_at "NULLABLE"
    }

    payment_events {
        bigserial id PK
        varchar provider "VARCHAR(32) NOT NULL, CHECK stripe|google_play_billing"
        varchar provider_event_id "VARCHAR(255) NOT NULL"
        varchar event_type "VARCHAR(100) NOT NULL"
        varchar environment "VARCHAR(10) NOT NULL, CHECK LIVE|TEST"
        bigint payment_id FK "NULLABLE"
        jsonb payload "NOT NULL"
        varchar outcome "VARCHAR(20) NOT NULL, DEFAULT 'RECEIVED', CHECK RECEIVED|PROCESSED|IGNORED|FAILED"
        timestamptz occurred_at "NOT NULL"
        timestamptz received_at "DEFAULT NOW()"
        timestamptz processed_at "NULLABLE"
    }

    free_rfc_claims {
        bigserial id PK
        varchar rfc_hash UK "VARCHAR(64) NOT NULL, UNIQUE"
        varchar user_id FK "VARCHAR(255) NULLABLE"
        bigint first_receipt_id FK "NULLABLE"
        timestamptz created_at "DEFAULT NOW()"
    }

    invoice_quota_usages {
        bigserial id PK
        varchar user_id FK "VARCHAR(255) NOT NULL"
        timestamptz period_start "NULLABLE (NULL para FREE)"
        varchar rfc_hash "VARCHAR(64) NOT NULL"
        bigint receipt_id FK "NOT NULL, UNIQUE"
        varchar status "VARCHAR(20) NOT NULL, DEFAULT 'RESERVED', CHECK RESERVED|CONSUMED|RELEASED"
        timestamptz created_at "DEFAULT NOW()"
    }

    users ||--|| fiscal_info : "has"
    users ||--o| user_subscriptions : "has"
    users ||--o{ payments : "has"
    users ||--o{ free_rfc_claims : "has"
    users ||--o{ invoice_quota_usages : "consumes"
    users ||--o{ push_tokens : "has"
    users ||--o{ receipts : "has"
    users ||--o{ receipt_jobs_details : "has"

    fiscal_info ||--o{ regimenes : "has"

    merchants ||--o{ receipts : "has"

    payment_methods ||--o{ receipts : "has"
    payment_methods ||--o{ receipt_payments : "has"

    payments ||--o{ payment_events : "receives"

    receipts ||--o{ receipt_payments : "has"
    receipts ||--|| receipt_billing_details : "has"
    receipts ||--o{ billing_files : "has"
    receipts ||--o{ receipt_items : "has"
    receipts ||--o{ receipt_taxes : "has"
    receipts ||--o{ receipt_images : "has"
    receipts ||--o{ billing_attempts : "has"
    receipts ||--o{ free_rfc_claims : "originates"
    receipts ||--o{ invoice_quota_usages : "reserves"

    receipts ||--o{ receipt_jobs_details : "has"
    receipts ||--o{ facturagpt_webhooks : "has"

    receipt_jobs_details ||--o{ receipt_images : "has"
```

## Relaciones

| Tabla padre            | Tabla hijo                | FK                    | On Delete |
| ---------------------- | ------------------------- | --------------------- | --------- |
| `users`                | `fiscal_info`             | `user_id`             | RESTRICT  |
| `users`                | `user_subscriptions`      | `user_id`             | CASCADE   |
| `users`                | `payments`                | `user_id`             | SET NULL  |
| `users`                | `free_rfc_claims`         | `user_id`             | SET NULL  |
| `users`                | `invoice_quota_usages`    | `user_id`             | CASCADE   |
| `users`                | `push_tokens`             | `user_id`             | CASCADE   |
| `users`                | `receipts`                | `user_id`             | CASCADE   |
| `users`                | `receipt_jobs_details`    | `user_id`             | CASCADE   |
| `fiscal_info`          | `regimenes`               | `fiscal_info`         | RESTRICT  |
| `merchants`            | `receipts`                | `merchant_id`         | RESTRICT  |
| `payment_methods`      | `receipts`                | `payment_method_code` | SET NULL  |
| `payment_methods`      | `receipt_payments`        | `payment_method_code` | RESTRICT  |
| `payments`             | `payment_events`          | `payment_id`          | SET NULL  |
| `receipts`             | `receipt_payments`        | `receipt_id`          | CASCADE   |
| `receipts`             | `receipt_billing_details` | `receipt_id`          | CASCADE   |
| `receipts`             | `billing_files`           | `receipt_id`          | CASCADE   |
| `receipts`             | `receipt_items`           | `receipt_id`          | CASCADE   |
| `receipts`             | `receipt_taxes`           | `receipt_id`          | CASCADE   |
| `receipts`             | `receipt_images`          | `receipt_id`          | CASCADE   |
| `receipts`             | `receipt_jobs_details`    | `receipt_id`          | SET NULL  |
| `receipts`             | `billing_attempts`        | `receipt_id`          | CASCADE   |
| `receipts`             | `facturagpt_webhooks`     | `receipt_id`          | SET NULL  |
| `receipts`             | `free_rfc_claims`         | `first_receipt_id`    | SET NULL  |
| `receipts`             | `invoice_quota_usages`    | `receipt_id`          | CASCADE   |
| `receipt_jobs_details` | `receipt_images`          | `receipt_job_id`      | CASCADE   |

## Notas de diseño

- **`push_tokens.token`** tiene `UNIQUE` global: un mismo dispositivo puede cambiar de usuario (gana el último login) y el registro es idempotente vía `ON CONFLICT (token)`. Un usuario puede tener múltiples tokens (varios dispositivos). El `DELETE` solo borra si el token pertenece al `user_id` autenticado.
- **`fiscal_info.user_id`** tiene `UNIQUE(user_id)`: cada usuario tiene un único registro fiscal, por lo que `POST /api/fiscal-info` hace upsert en lugar de insertar filas nuevas.
- **`receipts.user_id`** es nullable porque en el flujo MVP el usuario puede no estar autenticado al momento de crear el receipt.
- **`receipt_images.receipt_id`** es nullable porque las imágenes se insertan al crear el job de extracción, antes de que exista el receipt. Se backfilla al completar la extracción.
- **`receipt_images.receipt_job_id`** referencia a la tabla de jobs para trazabilidad del pipeline de procesamiento.
- **`facturagpt_webhooks.processed_at`** es nullable: NULL indica que el webhook fue recibido pero aún no procesado correctamente.
- **`facturagpt_webhooks.receipt_id`** usa SET NULL para no bloquear borrados de receipts (la tabla de webhooks es solo auditoría).
- **`billing_files`** tiene un índice único parcial `(receipt_id, file_type) WHERE file_type IS NOT NULL` para garantizar un solo XML y un solo PDF por receipt.
- **`receipt_billing_details.cfdi_summary`** guarda **siempre** la salida de `CfdiDto.to_dict()` (claves `snake_case`). No se escriben otras convenciones: el XML del SAT se traduce a este formato en `CfdiPayloadMapper`, y las consultas SQL usan una sola ruta de clave (`cfdi_summary->'emisor'`, no `->'Emisor'`).
- **`merchants`** no tiene constraints únicos compuestos; originalmente tenía `UNIQUE(tax_id, branch_id)` pero fue eliminado en la migración #8.
- **`fiscal_info.rfc_hash`** almacena la huella HMAC-SHA256 (64 caracteres) del RFC normalizado. Es `NOT NULL`, tiene el índice `idx_fiscal_info_rfc_hash`, no es único ni FK; se comparte lógicamente con `free_rfc_claims.rfc_hash` e `invoice_quota_usages.rfc_hash`.
- **`user_subscriptions`** tiene una sola fila por usuario (`user_id UNIQUE`). En `free` los periodos, `first_paid_at` e `contracted_invoices_limit` deben ser `NULL`; en un plan pagado `contracted_invoices_limit` es obligatorio y positivo, los periodos son obligatorios en `ACTIVE` y `current_period_end > current_period_start`. `EXPIRED` conserva el último límite contratado. Índice `idx_user_subscriptions_status_period_end(status, current_period_end)`.
- **`payments`** conserva el historial aunque se borre el usuario (`user_id` con SET NULL). `contracted_invoices_limit` guarda el snapshot del límite de facturas contratado al crear el checkout y no cambia tras la compra. Tiene índices únicos parciales `(provider, provider_payment_id)` e `idempotency_key`; un pago `SUCCEEDED` exige `confirmed_at`, `period_start` y `period_end`. Índices `(user_id, status, created_at DESC)` y `(status, created_at)`.
- **`payment_events`** es auditoría e idempotencia de webhooks con `UNIQUE(provider, provider_event_id)`. `payment_id` usa SET NULL; `event_type` guarda el valor crudo del proveedor y `outcome` inicia en `RECEIVED`. Índices `(event_type, occurred_at)` y `(payment_id)`. `event_kind` no se persiste.
- **`free_rfc_claims`** garantiza un solo uso gratuito por `rfc_hash` (`UNIQUE`). `user_id` y `first_receipt_id` usan SET NULL para que el claim sobreviva al borrado del usuario o recibo y se conserve aunque el usuario pase a plan pagado. Índice `idx_free_rfc_claims_user_id`.
- **`invoice_quota_usages`** fue recreada en la migración `8a1f3c7d9e20` para cuota por usuario/periodo; ya no es solo por RFC. `period_start` es NULL para cuota gratuita y el periodo de suscripción para planes pagados; `receipt_id` es único. Índices `(user_id, period_start, status)`, `(rfc_hash)` y `(status)`. La cuota no persiste contadores: `usadas` se cuenta sobre esta tabla y el límite pagado se toma de `user_subscriptions.contracted_invoices_limit`; para FREE se usa el catálogo.
- **Reset manual de Fase 0**: la migración `8a1f3c7d9e20` falla si `users`, `receipts`, `fiscal_info`, `regimenes` o `invoice_quota_usages` contienen filas, y no borra datos por sí sola. El script `scripts/reset_stripe_payments_data.py --yes` ejecuta el `TRUNCATE ... CASCADE` de tablas de usuarios/recibos y conserva `merchants` y `payment_methods`.
