# Registro de decisiones: Pagos y suscripciones con Stripe

Este documento conserva las decisiones de negocio, flujo y técnicas que dieron forma a la especificación. Todas las decisiones están cerradas para el MVP.

## DEC-001: Reset controlado de datos existentes

- **Categoría**: Negocio / Técnica
- **Contexto**: El proyecto aún no está en producción y no existen usuarios reales. Se necesita un esquema limpio para suscripciones, pagos y claims.
- **Decisión**: Borrar usuarios y recibos existentes; no migrar ni backfillear datos. Las nuevas tablas y campos se crean desde cero.
- **Justificación**: Evita migraciones complejas, datos inconsistentes y lógica temporal que retrase el MVP. El usuario confirmó que puede empezar con usuarios desde cero.
- **Alternativas descartadas**: Backfill de suscripciones FREE para usuarios existentes; migración conservando recibos; convivencia de esquemas viejo y nuevo.
- **Impacto / Consecuencias**: Se pierden datos de desarrollo. Las pruebas y el entorno local deben recrearse. No hay obligación de compatibilidad hacia atrás para datos previos. _(BR-028, FR-001, NFR-012)_

## DEC-002: Catálogo hardcodeado detrás de un puerto

- **Categoría**: Técnica
- **Contexto**: Los planes son pocos, estables y no requieren administración dinámica en el MVP. Se necesita una fuente única para límites, precios y periodicidad.
- **Decisión**: Usar un `PlanCatalogPort` con un adaptador hardcodeado que se construye y valida al arranque.
- **Justificación**: Mantiene el dominio desacoplado de la fuente de datos, evita una tabla de planes prematura y permite cambiar a base de datos o Stripe Prices sin tocar los casos de uso.
- **Alternativas descartadas**: Tabla `plans` administrable; leer precios directamente de Stripe en cada request; constantes dispersas en controladores.
- **Impacto / Consecuencias**: Un catálogo inválido impide el arranque. Los cambios de precio requieren despliegue. Las pruebas pueden inyectar un catálogo de prueba. _(BR-001, BR-026, FR-005, FR-006, NFR-013)_

## DEC-003: Planes, precios y límites acordados

- **Categoría**: Negocio
- **Contexto**: Se necesitaba definir la oferta comercial del MVP.
- **Decisión**: Usar FREE con 3 facturas vitalicias; EMPRENDEDOR 10 por 9,900 centavos; STANDARD 30 por 24,900; PRO 80 por 65,900; PLUS 200 por 164,900. Moneda MXN.
- **Justificación**: Es la oferta confirmada por el usuario y cubre distintos niveles de uso sin complejidad adicional.
- **Alternativas descartadas**: Planes por cantidad de RFCs; planes con features diferenciadas; precios en USD o multi-moneda.
- **Impacto / Consecuencias**: Los precios viven en el catálogo. Cualquier cambio comercial requiere nueva versión del catálogo. La UI debe mostrar MXN. _(BR-001, BR-002, BR-003, BR-004, BR-005, BR-006, FR-005)_

## DEC-004: Capacidades comunes y diferencias de plan

- **Categoría**: Negocio / Técnica
- **Contexto**: Los planes comparten las capacidades del producto, pero la interfaz comercial necesita presentar qué incluye cada oferta.
- **Decisión**: No modelar permisos ni entitlements por feature. Mantener las capacidades comunes en las ofertas del catálogo para su presentación comercial; las diferencias de acceso siguen determinadas por el límite de facturas y la regla de RFC (FREE = 1, pagados = ilimitados).
- **Justificación**: Evita sobreingeniería, simplifica el dominio y refleja el MVP real: el valor comercial está en la cantidad de facturas.
- **Alternativas descartadas**: `FeatureCode`, `PlanFeature`, flags por plan, entitlements genéricos.
- **Impacto / Consecuencias**: Las features descriptivas viven en `PlanOffer` y `GET /api/plans`, no en `Plan` ni en la respuesta de suscripción. No controlan permisos de ejecución. _(BR-007, FR-035, DEC-025, DEC-035)_

## DEC-005: FREE vitalicio y planes pagados mensuales con periodicidad explícita

- **Categoría**: Negocio
- **Contexto**: Se necesitaba representar la duración del plan sin usar `timedelta` opcional como única fuente de verdad.
- **Decisión**: Modelar `PlanPeriodicity` con `LIFETIME` para FREE y `MONTHLY` para pagados. FREE no tiene precio ni periodo de suscripción.
- **Justificación**: La periodicidad es una regla de negocio explícita y evita inferirla de un `None`. Facilita respuestas de API y validaciones.
- **Alternativas descartadas**: `duration: timedelta | None`; campo `is_paid` como única fuente; planes anuales.
- **Impacto / Consecuencias**: El cálculo de fin de periodo solo aplica a `MONTHLY`. La respuesta de planes expone `periodicity`. _(BR-002, BR-010, FR-005, FR-012)_

## DEC-006: Aniversario real en zona horaria de México

- **Categoría**: Negocio
- **Contexto**: Se discutió entre periodos calendario y periodos por aniversario. El usuario eligió aniversario.
- **Decisión**: El periodo pagado inicia en el instante exacto de confirmación del pago y termina un mes calendario después, calculado en `America/Mexico_City`. Si el día no existe en el mes siguiente, se usa el último día de ese mes.
- **Justificación**: Es predecible para el usuario, alineado con la fecha de compra y evita perder días por reglas de calendario.
- **Alternativas descartadas**: Periodo calendario mensual; periodos fijos de 30 días; UTC puro.
- **Impacto / Consecuencias**: Se deben persistir timestamps con zona y aplicar clamp de fin de mes. Las pruebas deben cubrir 31 de enero, 29 de febrero y cambios de horario. _(BR-016, BR-017, FR-012, NFR-008)_

## DEC-007: Cuota por usuario y periodo, sin mezclar FREE y pagado

- **Categoría**: Técnica / Negocio
- **Contexto**: La cuota actual se cuenta por RFC y no distingue usuario ni periodo. Eso impide separar el trial del uso pagado.
- **Decisión**: Contar la cuota por `user_id` y `period_start`. Para FREE, `period_start` es `NULL` y el conteo es vitalicio. Para pagados, `period_start` es el inicio exacto del periodo. La consulta usa `period_start IS NOT DISTINCT FROM :period_start`.
- **Justificación**: Evita que el uso pagado consuma el trial y permite renovaciones limpias. `IS NOT DISTINCT FROM` maneja correctamente `NULL` en PostgreSQL.
- **Alternativas descartadas**: Seguir contando por RFC; usar una tabla de cuota por plan; usar `IS NULL` y ramas separadas.
- **Impacto / Consecuencias**: Cambia el esquema de `invoice_quota_usages`. Los índices y locks deben incluir usuario y periodo. La lógica de reserva debe ser transaccional. _(BR-010, BR-011, FR-018, FR-021, NFR-002)_

## DEC-008: `first_paid_at` irreversible en lugar de booleano

- **Categoría**: Técnica / Negocio
- **Contexto**: Se necesitaba saber si un usuario sigue siendo elegible para el trial y evitar que vuelva a FREE después de pagar.
- **Decisión**: Agregar `first_paid_at` a la suscripción. Se establece una sola vez al confirmar el primer pago pagado y no se borra. La elegibilidad se deriva de `first_paid_at IS NULL`.
- **Justificación**: Es auditable, expresa el hecho histórico y evita un booleano que puede desincronizarse. Permite distinguir "nunca pagó" de "pagó y expiró".
- **Alternativas descartadas**: `free_trial_eligible` booleano; `has_paid` booleano; inferirlo solo de pagos existentes.
- **Impacto / Consecuencias**: La transición a pagado debe ser atómica con el pago confirmado. Un pago en REVIEW no lo establece. _(BR-012, BR-013, FR-001, FR-013)_

## DEC-009: Usuario vencido no vuelve a FREE y bloqueo selectivo

- **Categoría**: Negocio / Flujo
- **Contexto**: Si un usuario pagó y su plan expira, no debe recuperar el trial gratuito. Además, se necesitaba definir qué operaciones se bloquean.
- **Decisión**: Si no hay plan activo y no es elegible para FREE, la facturación responde `SUBSCRIPTION_EXPIRED`. Se bloquean subir recibos y facturarlos; las demás lecturas y escrituras permitidas siguen disponibles.
- **Justificación**: Evita abuso del trial y mantiene la utilidad de la cuenta para consultar historial.
- **Alternativas descartadas**: Devolver al usuario a FREE; bloquear toda la cuenta; borrar datos al expirar.
- **Impacto / Consecuencias**: La UI debe distinguir entre usuario vencido y error genérico. El backend debe aplicar el bloqueo en los casos de uso de subida y facturación, no en toda la autenticación. _(BR-013, BR-014, FR-004, FR-014)_

## DEC-010: Sin upgrades, downgrades ni prorrateo en el MVP

- **Categoría**: Negocio / Flujo
- **Contexto**: Cambiar de plan durante un periodo activo requiere prorrateo, reembolsos y reglas de negocio adicionales.
- **Decisión**: Un usuario con plan activo no puede comprar otro plan. Solo puede renovar después de que expire. No hay cambios de plan ni prorrateo.
- **Justificación**: Reduce complejidad y evita cálculos financieros delicados en el MVP.
- **Alternativas descartadas**: Upgrade inmediato con prorrateo; downgrade al final del periodo; crédito a favor.
- **Impacto / Consecuencias**: El checkout debe rechazar usuarios con suscripción activa. La renovación es una nueva compra después de `EXPIRED`. _(BR-015, FR-015, FR-016)_

## DEC-011: FREE = 1 RFC; pagados = RFCs ilimitados de uno en uno

- **Categoría**: Negocio
- **Contexto**: Se necesita limitar el abuso del trial sin impedir que usuarios pagados facturen para distintos RFCs.
- **Decisión**: El plan FREE permite un RFC. Los planes pagados permiten RFCs ilimitados, pero solo un perfil fiscal activo a la vez, sobrescribiéndolo cuando sea necesario.
- **Justificación**: Mantiene el modelo actual de perfil fiscal único, evita migraciones grandes y cubre el caso real de usuarios que facturan para varios RFCs.
- **Alternativas descartadas**: Múltiples perfiles fiscales simultáneos; límite de RFCs por plan; un RFC por compra.
- **Impacto / Consecuencias**: El usuario pagado debe poder reemplazar su perfil fiscal. La regla de RFC se deriva de `plan.is_paid`, no de un campo `rfcs`. _(BR-008, BR-009, DEC-016, FR-027)_

## DEC-012: Política 1 de claim gratuito por RFC

- **Categoría**: Negocio / Técnica
- **Contexto**: Un usuario podría crear cuentas nuevas para repetir el trial con el mismo RFC. Se evaluaron varias políticas.
- **Decisión**: Un RFC solo puede estar reclamado por un usuario FREE. La reclamación se crea al reservar la primera factura gratuita y se valida tanto al guardar datos fiscales como al reservar cuota.
- **Justificación**: Impide el abuso sin bloquear a usuarios pagados. La validación doble cubre tanto la captura temprana como la reserva autoritativa.
- **Alternativas descartadas**: Bloquear el RFC globalmente para siempre; validar solo al guardar fiscal info; validar solo al facturar; permitir múltiples FREE por RFC.
- **Impacto / Consecuencias**: Se agrega `free_rfc_claims` con unicidad por `rfc_hash`. La reserva de cuota y la creación del claim deben ocurrir en la misma transacción. _(BR-021, FR-023, FR-024, FR-025)_

## DEC-013: El claim persiste y sobrevive al borrado de usuarios

- **Categoría**: Técnica / Negocio
- **Contexto**: Si el claim se borrara al eliminar un usuario, el abuso volvería a ser posible. Además, una FK restrictiva podría impedir borrar usuarios en el futuro.
- **Decisión**: El claim no se borra en cascada. `free_rfc_claims.user_id` es nullable y usa `ON DELETE SET NULL`, o no tiene FK restrictiva, para conservar el `rfc_hash` aunque el usuario desaparezca.
- **Justificación**: La protección anti-abuso debe sobrevivir al ciclo de vida del usuario. Evita bloquear operaciones de borrado por integridad referencial.
- **Alternativas descartadas**: FK `ON DELETE CASCADE`; FK restrictiva; claim solo en memoria.
- **Impacto / Consecuencias**: El claim puede existir sin usuario asociado. Las consultas de abuso se basan en `rfc_hash`, no en el usuario. _(BR-021, BR-022, FR-023, FR-026, DEC-001)_

## DEC-014: El uso pagado no crea claims y los pagados pueden compartir RFC

- **Categoría**: Negocio
- **Contexto**: Se debía definir si un usuario pagado "reserva" un RFC y si dos pagados pueden usar el mismo.
- **Decisión**: Solo el uso gratuito crea claims. Un usuario pagado puede usar un RFC ya usado por otro pagado. Un usuario FREE puede usar un RFC ya usado por usuarios pagados si no existe un claim gratuito para ese RFC. Si existe un claim gratuito de otro usuario, la regla gratuita sigue aplicando para usuarios FREE, pero no impide el uso pagado.
- **Justificación**: El riesgo de abuso está en el trial gratuito, no en usuarios que pagan. Bloquear RFCs entre pagados sería innecesario y perjudicial.
- **Alternativas descartadas**: Claim global por RFC para todos los planes; un claim por usuario pagado; bloquear RFC compartido entre pagados.
- **Impacto / Consecuencias**: La validación de claim debe considerar el plan del usuario. Los pagados no insertan en `free_rfc_claims`. _(BR-023, BR-024, FR-027)_

## DEC-015: Cambio de RFC gratuito solo antes de la primera factura

- **Categoría**: Flujo / Negocio
- **Contexto**: Un usuario FREE podría corregir un RFC mal capturado, pero después de facturar podría usar el cambio para evadir el claim.
- **Decisión**: Antes de la primera factura gratuita, el usuario FREE puede corregir su RFC. Después de esa factura, cambiarlo requiere un plan pagado.
- **Justificación**: Permite corregir errores legítimos sin abrir una puerta de abuso después de consumir el trial.
- **Alternativas descartadas**: Bloquear cualquier cambio; permitir cambios ilimitados; permitir cambio solo con soporte.
- **Impacto / Consecuencias**: La validación debe consultar si el usuario ya tiene una factura gratuita. El cambio posterior se rechaza con un error que indique que requiere suscripción. _(BR-025, FR-028)_

## DEC-016: Un solo perfil fiscal activo por usuario

- **Categoría**: Negocio / Técnica
- **Contexto**: El esquema actual tiene `fiscal_info` con `UNIQUE(user_id)`. Soportar múltiples perfiles simultáneos requeriría cambios mayores.
- **Decisión**: Mantener un solo perfil fiscal por usuario. Para facturar con otro RFC, el usuario debe sobrescribir su perfil actual.
- **Justificación**: No rompe la implementación actual y evita complejidad en el MVP. La selección de perfil fiscal queda para una fase futura.
- **Alternativas descartadas**: Tabla `fiscal_profiles` con múltiples filas; selección de RFC por recibo; perfiles por plan.
- **Impacto / Consecuencias**: La UI debe advertir que el cambio reemplaza el perfil. El backend mantiene `UNIQUE(user_id)` y actualiza el registro existente. _(BR-009, FR-027, FR-028)_

## DEC-017: UoW acotado a pagos y suscripciones

- **Categoría**: Técnica
- **Contexto**: El repositorio no tiene Unit of Work. Las transacciones actuales se abren por repositorio y `SQLDatabaseConnectionManager.transaction()` envuelve errores en `PostgresDBException`, lo que pierde la semántica de dominio.
- **Decisión**: Implementar un UoW solo para pagos y suscripciones, usando `manager.engine.begin()` y repositorios connection-scoped. La reserva de cuota y el claim gratuito se ejecutan en la misma transacción cuando corresponde.
- **Justificación**: La activación de pago y la fijación del periodo y su límite contratado deben ser atómicas. Un UoW global sería sobreingeniería para el MVP.
- **Alternativas descartadas**: UoW global; seguir usando transacciones por repositorio; usar `transaction()` con traducción de excepciones.
- **Impacto / Consecuencias**: Los repositorios involucrados deben aceptar una conexión externa. La lógica de negocio debe decidir el límite transaccional. _(FR-017, FR-025, NFR-003, DEC-007)_

## DEC-018: Stripe SDK 17.2.0 y PaymentIntents sin suscripciones de Stripe

- **Categoría**: Técnica
- **Contexto**: Se investigó la versión estable del SDK de Stripe para Python y el modelo de cobro.
- **Decisión**: Fijar `stripe==17.2.0`. Usar PaymentIntents para cobros únicos y gestionar el periodo en BillScan; no usar Stripe Subscriptions en el MVP.
- **Justificación**: El SDK es estable para Python 3.9+ y soporta `PaymentIntent.create_async`. Las suscripciones de Stripe agregarían webhooks, prorrateo y estados que el MVP no necesita.
- **Alternativas descartadas**: Stripe Subscriptions; Checkout Sessions; cobros manuales fuera de Stripe; SDK sin versión fija.
- **Impacto / Consecuencias**: BillScan calcula expiración y renovación. La conciliación depende de PaymentIntents y sus eventos. Se debe documentar que no hay cobro automático. _(BR-018, FR-007, FR-012, NFR-007)_

## DEC-019: Tabla `payment_events` y procesamiento idempotente

- **Categoría**: Técnica
- **Contexto**: Stripe reintenta webhooks y puede enviar el mismo evento más de una vez. Se necesita auditoría y protección contra dobles efectos.
- **Decisión**: Persistir cada evento en `payment_events` con `provider_event_id` único antes de aplicar efectos. Si el evento ya existe, responder 200 sin reprocesar.
- **Justificación**: La base de datos es la fuente de idempotencia duradera. El identificador de Stripe es estable entre reintentos.
- **Alternativas descartadas**: Idempotencia en memoria; confiar solo en el estado del pago; usar `event.id` sin persistirlo.
- **Impacto / Consecuencias**: Se agrega una tabla de auditoría. Los eventos desconocidos también se registran. La transacción debe cubrir la persistencia del evento y los efectos. _(FR-037, FR-038, FR-047, NFR-002)_

## DEC-020: `livemode` debe coincidir con el entorno

- **Categoría**: Técnica / Seguridad
- **Contexto**: Un webhook de test podría afectar datos de producción o viceversa.
- **Decisión**: Comparar el `livemode` del evento con la configuración del entorno. Si no coincide, responder 200, registrar el incidente y no aplicar efectos.
- **Justificación**: Evita contaminación entre entornos y mantiene la idempotencia de Stripe sin provocar reintentos infinitos.
- **Alternativas descartadas**: Rechazar con 400; ignorar silenciosamente; confiar solo en la firma.
- **Impacto / Consecuencias**: Se requiere una variable de configuración de `livemode`. Los logs deben alertar sobre el mismatch. _(BR-013, FR-042, NFR-006)_

## DEC-021: Sin reembolsos automáticos; soporte revoca manualmente

- **Categoría**: Negocio / Flujo
- **Contexto**: La propuesta inicial mencionaba reembolso automático para REVIEW, pero el usuario decidió no implementar reembolsos en el MVP y que soporte gestione los casos manualmente.
- **Decisión**: BillScan no inicia reembolsos ni procesa `charge.refunded` o `charge.dispute.created`. Un pago en REVIEW no activa la suscripción, no fija `first_paid_at` y bloquea un nuevo checkout. Soporte revoca el acceso manualmente fuera de la API.
- **Justificación**: Evita automatizar un flujo financiero delicado y mantiene el MVP acotado. La revocación manual es suficiente para el volumen esperado y no requiere un panel administrativo.
- **Alternativas descartadas**: Reembolso automático en REVIEW; endpoint de reembolso; cancelación automática con reembolso; escuchar eventos de reembolso/disputa solo para revocar.
- **Impacto / Consecuencias**: Un usuario puede quedar cobrado y sin acceso hasta que soporte actúe. La revocación manual no se registra en la API ni se modela como transición automática. _(BR-019, BR-020, FR-045, FR-046, FR-048)_

## DEC-022: Checkout con reutilización, errores definitivos y fallback por metadata

- **Categoría**: Técnica / Flujo
- **Contexto**: Se necesitaba evitar PaymentIntents duplicados, manejar fallos de red y recuperar pagos si se pierde la respuesta.
- **Decisión**: Aplicar B + C + D: reutilizar un pago pendiente reciente; marcar FAILED solo ante errores definitivos; conservar PENDING ante ambigüedad; recuperar por `metadata.payment_id`; guardar `checkout_token` sin loguearlo; controlar concurrencia y TTL.
- **Justificación**: Reduce duplicados y mejora la recuperación sin agregar un sistema de colas o reconciliación complejo.
- **Alternativas descartadas**: Crear siempre un pago nuevo en el proveedor; marcar FAILED ante cualquier error; no persistir `checkout_token`; depender solo del navegador.
- **Impacto / Consecuencias**: Se necesita un identificador de pago antes de llamar a Stripe o un fallback por metadata. La UI debe poder reintentar. _(FR-007, FR-008, FR-009, FR-010)_

## DEC-023: Respuesta de suscripción con forma explícita y sin `rfcs`

- **Categoría**: Flujo / Técnica
- **Contexto**: Se propuso inicialmente incluir un objeto `rfcs` y fechas para FREE. El usuario decidió quitarlo y usar `null` para el inicio de FREE.
- **Decisión**: `GET /api/subscription` devuelve `plan`, `subscription`, `limits`. FREE tiene fechas nulas. Un usuario vencido devuelve `plan: null`, `subscription.status: EXPIRED`, `plan_code` y `limits: {}`. No se incluye `rfcs`.
- **Justificación**: Evita duplicar la regla de RFC en la respuesta y refleja que el límite se deriva del plan. La forma de expirado permite a la UI ofrecer renovación.
- **Alternativas descartadas**: Incluir `rfcs`; devolver el plan FREE para vencidos; devolver un error 404 para vencidos.
- **Impacto / Consecuencias**: La UI debe leer `limits` vacío en expirado y usar `plan_code` para mostrar el último plan. _(BR-013, BR-029, FR-031, FR-032, FR-033, FR-034)_

## DEC-024: Errores y códigos HTTP diferenciados

- **Categoría**: Técnica / Flujo
- **Contexto**: Se necesitaba distinguir suscripción vencida, abuso de RFC, plan inválido y catálogo roto.
- **Decisión**: `SUBSCRIPTION_EXPIRED` responde 403; `RFC_FREE_TRIAL_UNAVAILABLE` responde 409 con `requires_subscription: true`; `PAYMENT_REVIEW_IN_PROGRESS` responde 409; un plan ausente en el catálogo responde 500; un código inválido en la solicitud responde 422.
- **Justificación**: Permite a la UI reaccionar de forma distinta y evita mezclar un problema de negocio con un error interno.
- **Alternativas descartadas**: Usar 400 para todo; devolver 404 para expirados; usar el mismo error para RFC y suscripción.
- **Impacto / Consecuencias**: Se agregan errores de dominio y se documentan en los contratos. La UI debe mapear `requires_subscription` a la pantalla de planes. _(BR-030, FR-006, FR-029, FR-004)_

## DEC-025: Eliminar features de planes y respuestas

- **Estado**: Reemplazada por DEC-035 para el catálogo comercial; las respuestas de suscripción continúan sin features.

- **Categoría**: Técnica / Negocio
- **Contexto**: La declaración de features agregaba complejidad sin uso real en el MVP.
- **Decisión**: No modelar features ni exponerlas. El catálogo y la suscripción solo describen plan, periodicidad, precio, estado y límites de facturas.
- **Justificación**: Menos código, menos datos y menos superficie de error. La única diferencia funcional acordada son las facturas.
- **Alternativas descartadas**: Mantener features vacías; modelar capacidades futuras; usar flags por plan.
- **Impacto / Consecuencias**: Si se necesitan features, se agrega un nuevo diseño. No hay migración de features. _(BR-007, FR-035, DEC-004)_

## DEC-026: Validación del catálogo al arranque

- **Categoría**: Técnica
- **Contexto**: Un catálogo incompleto o con precios faltantes causaría errores en checkout y suscripción.
- **Decisión**: Validar códigos únicos, todos los planes presentes, precios en pagados, ausencia de precio en FREE y default FREE al construir el adaptador. Si falla, el arranque falla.
- **Justificación**: Falla temprano y evita desplegar un servicio que no puede vender o resolver planes.
- **Alternativas descartadas**: Validar en cada request; permitir catálogo parcial; usar valores por defecto silenciosos.
- **Impacto / Consecuencias**: El arranque depende del catálogo. Las pruebas deben cubrir catálogos inválidos. _(BR-026, FR-006, NFR-013)_

## DEC-027: Sin periodo de gracia en el MVP

- **Categoría**: Negocio / Flujo
- **Contexto**: No se definió un periodo de gracia y se requiere claridad para la expiración.
- **Decisión**: Al terminar `current_period_end`, la suscripción pasa a `EXPIRED` y se bloquea la facturación. No hay periodo de gracia.
- **Justificación**: Es la opción confirmada por el usuario y consistente con el bloqueo de acceso acordado.
- **Alternativas descartadas**: 1 o 3 días de gracia; acceso limitado después de expirar.
- **Impacto / Consecuencias**: La UI debe renovar antes del vencimiento. No se implementa acceso posterior al fin del periodo. _(BR-027, FR-014)_

## DEC-028: Catálogo acotado de eventos y protección contra desorden

- **Categoría**: Técnica
- **Contexto**: El usuario mencionó inicialmente manejar todos los eventos y mapearlos a enums, pero luego limitó el alcance y excluyó reembolsos.
- **Decisión**: Manejar explícitamente `payment_intent.succeeded`, `payment_intent.payment_failed` y `payment_intent.canceled`. Los desconocidos se registran y responden 200 sin efecto. Los eventos de reembolso y disputa quedan fuera del MVP salvo aclaración. Los eventos fuera de orden no deben retroceder un estado terminal.
- **Justificación**: Cubre el ciclo de PaymentIntent sin introducir estados de reembolso o disputa no definidos.
- **Alternativas descartadas**: Manejar todos los eventos; ignorar desconocidos con 400; procesar sin orden.
- **Impacto / Consecuencias**: El catálogo de webhooks es explícito. Si se habilitan reembolsos, se requiere nueva decisión y nuevos efectos. _(FR-039, FR-040, FR-041, FR-043, FR-044, DEC-033)_

## DEC-029: Idempotencia y concurrencia en base de datos

- **Categoría**: Técnica
- **Contexto**: Webhooks, checkout y facturación pueden recibir solicitudes concurrentes.
- **Decisión**: Usar restricciones únicas para `provider_event_id`, `receipt_id` y `rfc_hash` de claims; usar advisory locks o `SELECT FOR UPDATE` para reservas de cuota y activaciones. La creación del claim y la reserva de cuota comparten transacción.
- **Justificación**: PostgreSQL ofrece garantías fuertes sin introducir Redis o un sistema de locks externo.
- **Alternativas descartadas**: Locks en memoria; idempotencia solo en aplicación; colas externas.
- **Impacto / Consecuencias**: El esquema debe tener índices únicos. Las pruebas deben incluir concurrencia. _(FR-017, FR-019, FR-023, FR-037, NFR-002, NFR-003)_

## DEC-030: Seguridad y manejo de secretos

- **Categoría**: Técnica / Seguridad
- **Contexto**: La integración maneja llaves de Stripe y datos de pago.
- **Decisión**: Usar variables de entorno para llaves y secretos; no loguear `checkout_token`, llaves ni tokens; validar firma; no almacenar datos de tarjeta; usar `environment` (`LIVE`/`TEST`, derivado de `livemode` en Stripe) para separar entornos.
- **Justificación**: Reduce riesgo de filtración y cumple prácticas mínimas de seguridad.
- **Alternativas descartadas**: Guardar llaves en código; loguear payloads completos; desactivar validación de firma en producción.
- **Impacto / Consecuencias**: Se requieren variables de entorno y revisión de logs. Los errores de Stripe no deben exponer detalles internos. _(NFR-001, NFR-006, NFR-009, DEC-020)_

## DEC-031: Estrategia de pruebas por capas

- **Categoría**: Técnica
- **Contexto**: El flujo involucra dominio, base de datos, Stripe y webhooks.
- **Decisión**: Pruebas unitarias para dominio y cálculos; integración para repositorios, UoW y cuota; mocks de Stripe para checkout; Stripe CLI o fixtures firmados para webhooks; pruebas de concurrencia y casos borde de fechas.
- **Justificación**: Permite validar las reglas críticas sin depender siempre de Stripe y cubre integración real donde importa.
- **Alternativas descartadas**: Solo pruebas end-to-end; solo mocks; pruebas manuales.
- **Impacto / Consecuencias**: Se necesita infraestructura de test y fixtures. La suite debe poder correr en CI. _(NFR-010, NFR-014)_

## DEC-032: Migración y rollback

- **Categoría**: Técnica
- **Contexto**: Se reemplaza el esquema de cuota y se agregan tablas nuevas.
- **Decisión**: Crear una migración Alembic sobre `f5a9c2e7d1b4` que elimine/reemplace `invoice_quota_usages`, agregue `user_subscriptions`, `payments`, `payment_events`, `free_rfc_claims` y `fiscal_info.rfc_hash`. El rollback elimina las tablas nuevas y restaura el esquema anterior de cuota.
- **Justificación**: Mantiene trazabilidad y permite revertir en desarrollo. El reset de datos evita migraciones de datos complejas.
- **Alternativas descartadas**: Varias migraciones pequeñas; migración con backfill; cambios manuales en base de datos.
- **Impacto / Consecuencias**: El rollback pierde datos de suscripciones/pagos creados después de la migración. Debe probarse en una base limpia. _(BR-028, NFR-012, DEC-001)_

## DEC-033: Reembolsos y disputas fuera del MVP; revocación manual de soporte

- **Categoría**: Negocio / Técnica
- **Contexto**: El usuario indicó que no se implementan reembolsos y que soporte revoca el acceso manualmente en el MVP. Se necesitaba definir si BillScan escucharía eventos de reembolso o disputa solo para revocar.
- **Decisión**: No iniciar reembolsos, no implementar endpoints de reembolso y no procesar `charge.refunded` ni `charge.dispute.created`. Esos eventos responden 200 y se registran como ignorados. Soporte revoca el acceso manualmente fuera de la API.
- **Justificación**: Mantiene el MVP acotado, evita automatizar un flujo financiero no requerido y deja la operación manual en manos de soporte.
- **Alternativas descartadas**: Revocación automática por reembolso/disputa; endpoint de reembolso; panel administrativo de soporte.
- **Impacto / Consecuencias**: La revocación manual no se registra en la API ni se modela como transición automática. Si en el futuro se requiere automatización, se agregan eventos y transiciones nuevas. _(BR-020, FR-046, FR-048, DEC-021)_

## DEC-034: Snapshot del límite de facturas contratado

- **Categoría**: Técnica / Negocio
- **Contexto**: La cuota se deriva del conteo por usuario y periodo, pero el límite vive en el catálogo. Un cambio futuro del catálogo alteraría los límites de periodos pagados ya comprados y la respuesta de suscripción.
- **Decisión**: Mantener la cuota derivada sin contadores `usadas/restantes`; persistir `payments.contracted_invoices_limit` desde el catálogo al crear el checkout y copiarlo a `user_subscriptions.contracted_invoices_limit` al confirmar el pago. Para planes pagados, la cuota y `GET /api/subscription` usan el snapshot de la suscripción; FREE sigue usando el límite del catálogo. No se normaliza `payments` en tablas adicionales en el MVP.
- **Justificación**: El límite contratado queda congelado por compra y periodo sin introducir un contador que pueda desincronizarse. El diseño actual de pagos es suficiente para el alcance del MVP y evita joins y estados duplicados innecesarios.
- **Alternativas descartadas**: Contadores materializados de usadas/restantes; calcular siempre el límite desde el catálogo; tabla de cuota por plan; separar `payments` en `checkout_sessions`, `subscription_periods` e historial de estados.
- **Impacto / Consecuencias**: La migración `8a1f3c7d9e20` agrega columnas y constraints; `Payment.contracted_invoices_limit` es obligatorio y `UserSubscription.contracted_invoices_limit` es nulo en FREE y positivo en pagado. El snapshot se conserva al expirar y se reemplaza en la renovación. _(BR-031, FR-049, DEC-002, DEC-007, DEC-010)_

## DEC-035: Descripción y features comerciales en las ofertas

- **Categoría**: Negocio / API
- **Contexto**: La UI de precios necesita una recomendación breve para cada plan y una lista de lo que ofrece.
- **Decisión**: Añadir `description` y `features` a `PlanOffer` y exponerlos en `GET /api/plans`. Estos textos son contenido comercial, no permisos ni garantías de procesamiento. No se incluyen en `GET /api/subscription`.
- **Justificación**: Permite mostrar la oferta y orientar la selección del plan sin introducir un sistema genérico de entitlements.
- **Alternativas descartadas**: Ocultar las features del catálogo; agregarlas a `Plan`; usarlas como flags de acceso.
- **Impacto / Consecuencias**: Cada oferta debe tener una descripción no vacía y sus features ordenadas como se mostrarán al usuario. _(BR-007, FR-035, DEC-004)_
