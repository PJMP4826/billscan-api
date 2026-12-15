# Cambios de código de aplicación PROPUESTOS — NO aplicados

Estos tres diffs tocan lógica de aplicación, así que por regla no se
aplicaron en `chore/prod-deploy`. Son necesarios para que la Fase 2 sea
completa: sin ellos, el HEALTHCHECK es solo liveness, el límite de upload
solo existe en Caddy, y cada deploy sigue perdiendo jobs en vuelo.

**Para aprobar:** di qué diffs (1, 2, 3) aplico, y los aplico en un commit
aparte en esta misma rama, con sus tests si existen. Ninguno se aplica
por defecto.

---

## Diff 1 — Endpoints `/health` y `/health/ready` (main.py)

**Por qué:** hoy solo existe `GET /`, que responde 200 aunque Postgres
esté caído. El HEALTHCHECK del Dockerfile y el `up --wait` del deploy
no pueden distinguir "proceso vivo" de "app lista".

**Tras aprobarlo:** cambiar el HEALTHCHECK de la app en
`deploy/docker-compose.yml` y en el Dockerfile de `GET /` a
`GET /health/ready`, para que `--wait` espere también a la BD.

```diff
--- a/main.py
+++ b/main.py
@@
 from fastapi import FastAPI
-from fastapi.responses import JSONResponse
+from fastapi.responses import JSONResponse
+from src.infrastructure.database.sql.sql_database_connection_manager import (
+    database_connection_manager,
+)
@@
 @app.get("/")
 async def root():
     return JSONResponse(
         status_code=200,
         content={"status": 200, "message": "Funcionando"},
     )
+
+
+@app.get("/health")
+async def health():
+    # Liveness: solo dice que el proceso responde. Sin BD.
+    return {"status": "ok"}
+
+
+@app.get("/health/ready")
+async def health_ready():
+    # Readiness: proceso + Postgres. 503 si la BD no responde.
+    # Reutiliza test_connection(), que ya existe y hace SELECT version().
+    result = await database_connection_manager.test_connection()
+    if result.get("status") != "success":
+        return JSONResponse(status_code=503, content={"status": "degraded", "database": "error"})
+    return {"status": "ok", "database": "ok"}
```

Riesgo: bajo. Dos endpoints GET sin auth, sin datos sensibles.
No cambia ninguna ruta existente.

---

## Diff 2 — Límite de upload: 10 MB por archivo, 10 archivos por lote

**Por qué:** aprobado 2026-12-01 (10 MB por archivo). Hoy `file.read()`
es ilimitado y Caddy solo pone 105 MB de tope total. Sin este diff,
un lote de 10 x 10 MB pasa Caddy y se carga 2–3 veces en RAM en la app.

**Idea clave:** leer como máximo `MAX + 1` bytes, nunca `read()` sin
argumento. Si llega el byte 10 MB + 1, se rechaza antes de guardar nada.

```diff
--- a/api/routes/http_api_routes.py
+++ b/api/routes/http_api_routes.py
@@
     if not files:
         raise BadRequestError(
             "Debes enviar al menos un archivo",
             error_code="NO_FILES_PROVIDED",
         )
+    if len(files) > 10:
+        raise BadRequestError(
+            "Máximo 10 archivos por lote",
+            error_code="TOO_MANY_FILES",
+        )
 
--- a/api/http/controllers/upload_receipt_controller.py
+++ b/api/http/controllers/upload_receipt_controller.py
@@
 class UploadReceiptController:
+    MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB por archivo
+
@@
         for file, group_key in zip(files, groups):
             mime_type = await self._validate(file)
-            content = await file.read()
+            # Lectura acotada: si el archivo supera el límite, read()
+            # devuelve MAX+1 bytes y se rechaza sin cargarlo entero.
+            content = await file.read(self.MAX_FILE_SIZE_BYTES + 1)
+            if len(content) > self.MAX_FILE_SIZE_BYTES:
+                raise BadRequestError(
+                    "Cada archivo debe pesar 10 MB o menos",
+                    error_code="FILE_TOO_LARGE",
+                )
 
--- a/api/http/controllers/create_fiscal_info_from_csf_controller.py
+++ b/api/http/controllers/create_fiscal_info_from_csf_controller.py
@@
 class CreateFiscalInfoFromCsfController:
     ALLOWED_MIME_TYPES = ["image/jpeg", "image/jpg", "image/png", "application/pdf"]
+    MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB por archivo
@@
         mime_type = await self._validate(file)
-        content = await file.read()
+        content = await file.read(self.MAX_FILE_SIZE_BYTES + 1)
+        if len(content) > self.MAX_FILE_SIZE_BYTES:
+            raise BadRequestError(
+                "El archivo debe pesar 10 MB o menos",
+                error_code="FILE_TOO_LARGE",
+            )
```

Nota: `BadRequestError("...", error_code="...")` es el patrón que ya
usan estas rutas. Falta importar `BadRequestError` en el controlador
de CSF (hoy no lo importa). Riesgo: bajo; cambia solo el rechazo de
archivos grandes, que hoy no estaba limitado.

---

## Diff 3 — Barrido al arrancar: reencolar jobs atascados

**Por qué:** `ReceiptJobDetailsRepository.find_pending()` existe y
nadie lo llama. Un deploy o un OOM deja jobs en `RECEIVED`/`EXTRACTING`
para siempre y webhooks con `processed_at IS NULL` sin procesar.

**Limitación honesta, léela antes de aprobar:** `receipt_jobs_details`
NO guarda `auto_billing`, `uso_cfdi` ni `regimen`. Un barrido que
reencole solo con `{job_id, user_id}` perdería esos datos: el ticket
se extraería, pero si era `auto_billing=true` ya no se timbraría solo.
Por eso el diff tiene dos partes: (a) migración que guarda esos tres
campos al crear el job, y (b) el barrido que los usa. Sin (a), (b) es
incorrecto para auto-billing. Lo mismo para webhooks: no existe
`find_unprocessed()` en `FacturaGPTWebhookRepository`; hay que añadirlo.

```diff
--- a/alembic/versions/XXXXXXXXXXXX_add_billing_prefs_to_receipt_jobs_details.py
+++ b/alembic/versions/XXXXXXXXXXXX_add_billing_prefs_to_receipt_jobs_details.py
@@ (nueva migración, SQL puro como las 18 existentes)
+"""Guarda auto_billing/uso_cfdi/regimen en receipt_jobs_details."""
+revision = "XXXXXXXXXXXX"
+down_revision = "<última revisión actual>"
+
+def upgrade():
+    op.execute("ALTER TABLE receipt_jobs_details ADD COLUMN auto_billing BOOLEAN NOT NULL DEFAULT FALSE")
+    op.execute("ALTER TABLE receipt_jobs_details ADD COLUMN uso_cfdi VARCHAR(10)")
+    op.execute("ALTER TABLE receipt_jobs_details ADD COLUMN regimen VARCHAR(10)")
+
+def downgrade():
+    op.execute("ALTER TABLE receipt_jobs_details DROP COLUMN regimen")
+    op.execute("ALTER TABLE receipt_jobs_details DROP COLUMN uso_cfdi")
+    op.execute("ALTER TABLE receipt_jobs_details DROP COLUMN auto_billing")
+
--- a/src/bootstraps/app_lifecycle.py
+++ b/src/bootstraps/app_lifecycle.py
@@
 @asynccontextmanager
 async def lifespan(app: FastAPI):
     await _facturagpt_adapter_instance.startup()
     await _expo_push_adapter_instance.startup()
+    # Barrido al arrancar (solo jobs con updated_at > 15 min, para no
+    # reencolar un job que otro worker acaba de tomar en este mismo
+    # arranque). Reencola con los datos guardados por la migración (a).
+    # Los webhooks con processed_at NULL se reencolan igual con
+    # find_unprocessed() (nuevo método en FacturaGPTWebhookRepository).
+    # TODO: este barrido es un parche de MVP; la solución real es una
+    # cola persistente (Redis + worker, Fase 1 §3, Etapa 2).
+    await _requeue_stuck_jobs()
 
     yield
```

Riesgo: medio. Es el diff con más superficie: migración, cambio en
`SubmitReceiptUseCase` (guardar los 3 campos en `create()`), nuevo
método de repositorio y el barrido en `lifespan`. Requiere probarlo
con un job atascado real antes del primer deploy con él. Si no quieres
este riesgo ahora, la alternativa es NO aprobarlo y aceptar
documentado que cada deploy puede dejar tickets en `RECEIVED` que
habrá que re-subir o reencolar a mano con una query.
