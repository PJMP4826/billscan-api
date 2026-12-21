# Plan de implementación: snapshot del límite de facturas contratado

- **Feature**: `001-stripe-payments`
- **Plan base**: [plan.md](./plan.md)
- **Especificación**: [spec.md](./spec.md)
- **Decisiones**: [decisions.md](./decisions.md)
- **Modelo de datos**: [data-model.md](./data-model.md)
- **Estado**: Pasos 1–3 y verificación unitaria ejecutados; Paso 4 pendiente para Fases 2 y 4; validación Alembic pendiente de autorización.
- **Dependencia**: Fase 0 ya tiene archivos creados pero aún no aplicados en base de datos.

## 1. Objetivo

Cerrar el hueco de diseño detectado en la cuota de facturación:

- La cuota sigue siendo **derivada** de `invoice_quota_usages`; no se agregan contadores de usadas/restantes.
- No se normaliza `payments` en varias tablas en esta iteración.
- Se persiste el **límite de facturas contratado** como snapshot para que un cambio futuro del catálogo no altere periodos pagados ya comprados.
- Se aclara la especificación: al confirmar un pago no se “crea una cuota”, se activa un periodo y se fija el snapshot del límite.

## 2. Decisiones de diseño

1. **Mantener cuota derivada**
   - `invoice_quota_usages` continúa siendo el ledger por recibo, usuario, periodo y RFC.
   - `usadas = COUNT(RESERVED, CONSUMED)` por `user_id` y `period_start`; `restantes = límite_contratado - usadas`.
   - No se agregan columnas `used`, `remaining` ni una tabla de saldos.

2. **No normalizar `payments` todavía**
   - No se separa en `checkout_sessions`, `payment_attempts`, `subscription_periods` ni `payment_status_history` en este MVP.
   - `payments` conserva el snapshot comercial de la compra: `plan_code`, `amount_centavos`, `currency` y se agrega `contracted_invoices_limit`.
   - La normalización de `payments` queda como evaluación futura si cambian las necesidades de historial o multi-proveedor.

3. **Snapshot en pago y suscripción**
   - `payments.contracted_invoices_limit`: se captura desde el catálogo al crear el checkout, junto con el precio. No cambia si el catálogo cambia antes del webhook.
   - `user_subscriptions.contracted_invoices_limit`: se copia desde el pago al activar la suscripción; se conserva al expirar y se sobrescribe en la renovación.
   - Para planes pagados, la cuota, `GET /api/subscription` y cualquier entitlement usan `user_subscriptions.contracted_invoices_limit`, no el límite actual del catálogo.
   - Para FREE, el límite sigue viniendo del catálogo (`3`), porque el trial no es una compra y su límite es vitalicio.

4. **Migración existente**
   - La migración `alembic/versions/8a1f3c7d9e20_stripe_payments_and_subscriptions.py` aún no se aplicó ni se commiteó.
   - Se modifica esa misma migración para agregar los campos y constraints; no se crea una revisión Alembic nueva.
   - Si en el futuro ya estuviera aplicada en algún entorno, se deberá crear una migración incremental en lugar de editarla.

5. **Sin nueva tabla de periodos**
   - El historial de compras pagadas queda en `payments` (`SUCCEEDED`, `period_start`, `period_end`, `contracted_invoices_limit`).
   - La suscripción actual queda en `user_subscriptions`.
   - Si más adelante se requiere reporte histórico de periodos o múltiples cambios de plan, se evalúa `subscription_periods`.

## 3. Modelo de datos objetivo

### 3.1 `payments`

Agregar:

| Campo | Tipo | Nulo | Restricciones |
| --- | --- | --- | --- |
| `contracted_invoices_limit` | `INTEGER` | No | `CHECK (contracted_invoices_limit > 0)` |

Semántica:

- Se guarda desde `PlanOffer.invoices_limit` al crear el pago (`PENDING`).
- Es inmutable después de creado el pago.
- Aplica también a pagos fallidos o cancelados para conservar la oferta que se intentó comprar.

### 3.2 `user_subscriptions`

Agregar:

| Campo | Tipo | Nulo | Restricciones |
| --- | --- | --- | --- |
| `contracted_invoices_limit` | `INTEGER` | Sí | `NULL` para FREE; `> 0` para pagado |

Constraints lógicos:

- `plan_code = 'free'` implica `contracted_invoices_limit IS NULL`.
- `plan_code <> 'free'` implica `contracted_invoices_limit IS NOT NULL AND contracted_invoices_limit > 0`.
- Un usuario `EXPIRED` conserva el último `contracted_invoices_limit`, igual que conserva el último `plan_code` y periodo.
- Al renovar, `activate_paid` recibe y sobrescribe el límite del nuevo pago.

### 3.3 `invoice_quota_usages`

Sin cambios de esquema.

- `period_start` sigue siendo `NULL` para FREE y el inicio del periodo para pagados.
- El conteo sigue usando `period_start IS NOT DISTINCT FROM :period_start`.
- El límite de comparación pasa a ser:
  - FREE: `PlanCatalog.FREE.invoices_limit`.
  - Pagado: `user_subscriptions.contracted_invoices_limit`.

## 4. Archivos a modificar

| Archivo | Cambio |
| --- | --- |
| `alembic/versions/8a1f3c7d9e20_stripe_payments_and_subscriptions.py` | Agregar `payments.contracted_invoices_limit`, `user_subscriptions.contracted_invoices_limit` y constraints; ajustar docstring. |
| `docs/database-schema.md` | Agregar ambos campos, checks y nota de snapshot en `payments`/`user_subscriptions`. |
| `src/domain/entities/payment.py` | Agregar `contracted_invoices_limit` obligatorio y validar entero positivo. |
| `src/domain/entities/user_subscription.py` | Agregar `contracted_invoices_limit` opcional; invariantes FREE/pagado; aceptar y copiar en `activate_paid`. |
| `test/domain/entities/test_payment.py` | Actualizar fixtures y cubrir límite faltante/cero/negativo. |
| `test/domain/entities/test_user_subscription.py` | Cubrir FREE con límite nulo, pagado con límite positivo, activación y expiración. |
| `test/application/mappers/test_payment_checkout_mapper.py` | Actualizar construcción de `Payment` con el nuevo campo. |
| `specs/001-stripe-payments/decisions.md` | Agregar `DEC-034` con la decisión de snapshot. |
| `specs/001-stripe-payments/spec.md` | Agregar `FR-049` y `BR-031`, y corregir el wording de “crear cuota del periodo”. |
| `specs/001-stripe-payments/data-model.md` | Documentar campos, constraints y semántica del snapshot. |
| `specs/001-stripe-payments/plan.md` | Actualizar principios, mapa de archivos y entregables de Fases 0, 1, 2 y 4. |
| `specs/001-stripe-payments/tasks.md` | Agregar tareas de migración, dominio, casos de uso y pruebas para el snapshot. |
| `specs/001-stripe-payments/contracts/api-endpoints.md` | Aclarar que `limits` de un plan pagado refleja el snapshot contratado; no cambia la forma de respuesta. |

## 5. Componentes de fases posteriores que deben respetar el snapshot

Estos archivos aún no existen o no están cableados completos; se deben implementar con el campo desde el inicio:

| Componente | Responsabilidad |
| --- | --- |
| Repositorio de pagos | Insertar y leer `payments.contracted_invoices_limit`. |
| Repositorio de suscripciones | Insertar, leer y actualizar `user_subscriptions.contracted_invoices_limit`. |
| `CreateCheckoutUseCase` | Construir `Payment` con `offer.invoices_limit`, que se persiste como `Payment.contracted_invoices_limit`. |
| `HandleStripeWebhookUseCase` | Al confirmar pago, activar suscripción copiando `payment.contracted_invoices_limit`; no consultar el catálogo para ese límite. |
| `ResolveEntitlementsUseCase` | Devolver límite del catálogo para FREE y `subscription.contracted_invoices_limit` para pagado activo o vencido según corresponda. |
| `ReserveInvoiceQuotaUseCase` | Comparar conteo contra el límite resuelto por entitlements. |
| `GetSubscriptionUseCase` / DTO de suscripción | Exponer `limits.invoices_per_period.limit` usando el snapshot para pagados. |

## 6. Orden de ejecución

### Paso 1 — Alinear documentación de diseño

- [x] Agregar `DEC-034` a `decisions.md`.
- [x] Agregar `BR-031` y `FR-049` a `spec.md`.
- [x] Cambiar “crear cuota del periodo” por “activar el periodo y fijar el snapshot del límite contratado” en `spec.md`, `plan.md` y `tasks.md`.
- [x] Actualizar `data-model.md` con campos y constraints.
- [x] Actualizar el mapa de impacto y tareas de `plan.md`/`tasks.md`.

### Paso 2 — Ajustar migración de Fase 0

- [x] En `8a1f3c7d9e20`, agregar `contracted_invoices_limit` a `payments` y `user_subscriptions`.
- [x] Agregar/modificar constraints de `user_subscriptions` para FREE/pagado.
- [x] Confirmar que no se crea una nueva revisión Alembic.
- [x] Actualizar `docs/database-schema.md`.
- [x] No ejecutar migración/reset sin autorización y respaldo.

### Paso 3 — Dominio y pruebas unitarias

- [x] Actualizar `Payment` y sus validaciones.
- [x] Actualizar `UserSubscription`, `activate_paid` y `expire`.
- [x] Actualizar tests existentes de entidades y mapper de checkout.
- [x] Agregar casos de prueba de snapshot.

### Paso 4 — Integrar en Fases 2 y 4

- [ ] Repositorios de suscripción y pagos con `contracted_invoices_limit`.
- [ ] `CreateCheckoutUseCase` captura el límite del catálogo.
- [ ] Webhook de pago exitoso copia el límite del pago a la suscripción.
- [ ] Entitlements, reserva de cuota y `GET /api/subscription` usan el snapshot en pagados.
- [ ] Pruebas de aplicación: cambio de catálogo entre checkout y confirmación no altera el límite contratado; FREE sigue usando catálogo.

### Paso 5 — Verificación

- [x] `python -m pytest -q` completo en el contenedor de la app.
- [x] Pruebas nuevas de dominio/pago/suscripción/cuota pasan.
- [x] Revisar `git diff --check` en archivos modificados.
- [ ] Cuando el usuario autorice: validar `alembic upgrade head` y `alembic downgrade -1` sobre base limpia, y actualizar T006 de Fase 0.

_Verificación 2026-12-20: renombre a `contracted_invoices_limit` aplicado; `455 passed in 4.37s` en el contenedor; `git diff --check` y `py_compile` sin errores._

## 7. Criterios de aceptación

- Un `Payment` no puede existir sin `contracted_invoices_limit > 0`.
- Un `UserSubscription` FREE tiene `contracted_invoices_limit` nulo; uno pagado tiene límite positivo.
- Un checkout guarda el límite de la oferta vigente en ese momento.
- Un pago confirmado copia su límite a la suscripción; si el catálogo cambia después, el periodo activo conserva su límite.
- Un usuario vencido conserva el límite del último periodo para auditoría/UI.
- La cuota pagada y `GET /api/subscription` usan el snapshot; la cuota FREE sigue usando el catálogo.
- `invoice_quota_usages` no cambia y la cuota continúa derivándose por conteo.
- La documentación de esquema y decisiones queda consistente con el comportamiento implementado.

## 8. Riesgos y mitigaciones

| Riesgo | Mitigación |
| --- | --- |
| Editar una migración ya aplicada en otro entorno. | Confirmar que `8a1f3c7d9e20` no está aplicada; si lo está, crear migración incremental. |
| Cambio de catálogo entre checkout y webhook. | El pago conserva el snapshot tomado al crear checkout; el webhook no vuelve a consultar el límite. |
| Duplicar el límite en varias capas. | El catálogo es fuente de oferta de venta; el pago es snapshot de compra; la suscripción es snapshot del periodo vigente. |
| Romper fixtures existentes de `Payment`. | Actualizar tests y mapper de checkout en el mismo cambio; ejecutar suite completa. |
| Confundir snapshot con saldo. | Mantener explícito que el snapshot es solo el límite contratado; usado/restante siguen derivándose. |
