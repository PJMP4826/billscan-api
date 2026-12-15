# BillScan API — Guía de despliegue (VPS + Docker Compose + GHCR)

Dominio: **faustomendoza.tech**. Email ACME: **faustojaviermendozaperez.tareas@gmail.com**.
Rama con estos archivos: `chore/prod-deploy` (aún sin mergear a `main`).
Imagen: `ghcr.io/pjmp4826/billscan-api:latest` y `ghcr.io/pjmp4826/billscan-api:sha-<sha>`.

**Dónde se ejecuta cada comando** se indica al inicio de cada bloque:
`[laptop]`, `[VPS]` o `[GitHub web]`. No mezclarlos: el `.env` real solo
existe en el VPS, los secrets solo en GitHub, y en la laptop nunca hay secretos.

**Lo que NO se validó en el entorno del agente:** no había Docker
(`docker: command not found`), ni `hadolint`/`shellcheck`. Los YAML se
validaron con Python (`yaml.safe_load`), el `backup_db.sh` con `bash -n`,
y las versiones de imágenes/actions con Docker Hub / GitHub. El primer
build real es el de GitHub Actions (§5): si falla por una dependencia
pesada (`llama-index`, `weasyprint`, `nltk`), el error saldrá ahí, no aquí.

---

## 0. Prerrequisitos

- [ ] Repo `PJMP4826/billscan-api` con la rama `chore/prod-deploy` lista para mergear.
- [ ] Dominio `faustomendoza.tech` con registro DNS **A** apuntando a la IPv4 del VPS.
  Verificar en `[laptop]`:
  ```bash
  dig +short faustomendoza.tech
  # Salida esperada: la IPv4 del VPS, solo esa. Si sale otra IP o nada,
  # no seguir: Caddy no podrá emitir el certificado.
  ```
- [ ] Paquete GHCR `ghcr.io/pjmp4826/billscan-api` en privado. Se crea solo
  con el primer push de la imagen (§5); antes de eso no existe y el
  `docker pull` fallará, lo cual es esperado.
- [ ] VPS Interserver 1 slice: 1 vCPU, 2 GB RAM, 40 GB disco, Ubuntu 26.04,
  con acceso root inicial por SSH (para el §1) y su IPv4 a mano.
- [ ] Cuentas/keys a mano (no en chat, no en el repo): Clerk `sk_live_`,
  FacturaGPT producción (`TEST_MODE=false`), Google Gemini, R2 (archivos
  y backup, bucket aparte), `ENCRYPTION_KEY` (Fernet).

---

## 1. Preparar el VPS

**Dónde: `[VPS]` como root la primera vez.** Después de crear el usuario,
todo lo demás se hace como ese usuario, nunca como root.

### 1.1 Usuario no root con llave SSH

```bash
# En tu laptop: si no tienes llave ed25519, créala (sin passphrase o con ella,
# pero no la compartas nunca por chat).
ssh-keygen -t ed25519 -C "billscan-deploy" -f ~/.ssh/billscan-deploy
cat ~/.ssh/billscan-deploy.pub
# Salida esperada: una línea ssh-ed25519 AAAA... billscan-deploy
```

```bash
# En el VPS como root:
adduser deploy
usermod -aG sudo deploy
mkdir -p /home/deploy/.ssh
# Pega aquí la línea .pub de arriba (una sola línea):
nano /home/deploy/.ssh/authorized_keys
chmod 700 /home/deploy/.ssh && chmod 600 /home/deploy/.ssh/authorized_keys
chown -R deploy:deploy /home/deploy/.ssh
# Añadir deploy al grupo docker se hace en 1.3, después de instalar Docker.
```

**Verificar ANTES de tocar nada de root/contraseñas:** en `[laptop]`, en
otra terminal, sin cerrar la sesión de root:
```bash
ssh -i ~/.ssh/billscan-deploy deploy@<IP-del-VPS> "whoami; id"
# Salida esperada: deploy ... (sudo) ... Si esto falla, NO sigas al 1.2.
```

### 1.2 Deshabilitar root y contraseña (solo después de verificar 1.1)

```bash
# En el VPS como root:
sed -i 's/^PermitRootLogin.*/PermitRootLogin no/' /etc/ssh/sshd_config
sed -i 's/^#\?PasswordAuthentication.*/PasswordAuthentication no/' /etc/ssh/sshd_config
sshd -t && systemctl reload ssh
# Salida esperada: sin errores de sshd -t. Si sshd -t falla, no recargues:
# revisa el archivo, porque un sshd_config roto te deja fuera.
# Comprobar desde la laptop que root ya no entra:
ssh root@<IP-del-VPS> "echo hola"
# Salida esperada: Permission denied (publickey). Eso es lo correcto.
```

### 1.3 Docker Engine, ufw, swap y actualizaciones

```bash
# En el VPS como deploy (con sudo):
sudo apt-get update && sudo apt-get install -y ca-certificates curl ufw awscli
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update && sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker deploy
# Cerrar sesión y volver a entrar para que el grupo docker aplique:
exit
ssh -i ~/.ssh/billscan-deploy deploy@<IP-del-VPS> "docker --version; docker compose version"
# Salida esperada: Docker version 2x.x.x, Docker Compose version v2.x.x
```

```bash
# ufw: solo SSH, 80 y 443. ADVERTENCIA: Docker se salta ufw en los puertos
# publicados (iptables). Por eso este proyecto solo publica 80/443 en Caddy:
# si un día publicas 5432 en el compose, ufw NO te protege. La protección
# real de Postgres es no publicarlo (deploy/docker-compose.yml ya lo hace).
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw --force enable
sudo ufw status
# Salida esperada: Status: active, con 22, 80 y 443 en ALLOW.
```

```bash
# Swap: solo si el VPS es KVM (Interserver 1 slice suele serlo; en
# OpenVZ/LXC fallará con "swapon failed: Operation not permitted" y
# entonces se omite este paso, no es bloqueante).
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
echo 'vm.swappiness=10' | sudo tee -a /etc/sysctl.conf
free -h
# Salida esperada: Swap: 2.0G. Si swapon falla por el tipo de virtualización,
# borra /swapfile y sigue sin swap (con 2 GB, vigila el §11).
```

```bash
# Actualizaciones de seguridad automáticas:
sudo apt-get install -y unattended-upgrades
sudo dpkg-reconfigure -plow unattended-upgrades
# Salida esperada: pregunta si activar; responder Yes.
```

---

## 2. Login a GHCR en el VPS (token solo `read:packages`)

**Dónde: `[GitHub web]` para crear el token, `[VPS]` para usarlo.**

1. GitHub → Settings → Developer settings → Personal access tokens →
   **Tokens (classic)** → Generate new token (classic).
2. Scope: marcar **solo** `read:packages`. Nada más. Sin `repo`, sin `write`.
3. Copiar el token (solo se muestra una vez).

```bash
# En el VPS como deploy:
echo "<TOKEN>" | docker login ghcr.io -u <tu-usuario-de-github> --password-stdin
# Salida esperada: Login Succeeded
docker logout ghcr.io  # NO hacer esto; es solo para saber que el comando existe.
# Verificar que el login quedó guardado:
cat ~/.docker/config.json | grep -c ghcr.io
# Salida esperada: 1
```
Nota: el primer `docker pull ghcr.io/pjmp4826/billscan-api:latest` fallará
con `not found` hasta que exista la primera imagen (§5). Eso es esperado.

---

## 3. Subir `deploy/` a /opt/billscan y crear el `.env`

**Dónde: `[laptop]` para el scp, `[VPS]` para crear el `.env`.**

```bash
# En la laptop, desde la raíz del repo, rama chore/prod-deploy:
scp -r deploy/. deploy@<IP-del-VPS>:/opt/billscan/ 2>&1 || \
  ssh deploy@<IP-del-VPS> "sudo mkdir -p /opt/billscan && sudo chown deploy:deploy /opt/billscan" && \
  scp -r deploy/. deploy@<IP-del-VPS>:/opt/billscan/
scp scripts/backup_db.sh deploy@<IP-del-VPS>:/opt/billscan/backup_db.sh
ssh deploy@<IP-del-VPS> "ls -la /opt/billscan/ && chmod +x /opt/billscan/backup_db.sh"
# Salida esperada: docker-compose.yml, Caddyfile, .env.example, DEPLOY.md,
# PROPOSED-CHANGES.md, backup_db.sh. NO debe haber ningún .env todavía.
```

```bash
# En el VPS como deploy:
cd /opt/billscan
cp .env.example .env
nano .env
# Rellenar TODAS las variables. Valores ya decididos:
#   DOMAIN=faustomendoza.tech
#   ACME_EMAIL=faustojaviermendozaperez.tareas@gmail.com
#   DB_HOST=postgres (no host.internal.docker)
#   CLERK_SECRET_KEY=sk_live_... (live = producción)
#   FACTURAGPT_TEST_MODE=false
#   R2_BACKUP_BUCKET_NAME=<bucket aparte del de archivos>
# POSTGRES_USER/PASSWORD/DB deben coincidir con DB_USER/PASSWORD/NAME.
chmod 600 .env
ls -l .env
# Salida esperada: -rw------- 1 deploy deploy ... .env
grep -c '^[^#[:space:]][^=]*=$' .env || true
# Si ese grep da > 0, hay variables vacías: rellenarlas antes de seguir.
```

---

## 4. Configurar los secrets de GitHub

**Dónde: `[GitHub web]`** → repo → Settings → Secrets and variables →
Actions → New repository secret. Uno por uno:

| Secret | Valor |
|---|---|
| `DEPLOY_HOST` | IP del VPS, o `faustomendoza.tech` una vez el DNS apunte allí |
| `DEPLOY_USER` | `deploy` |
| `DEPLOY_SSH_KEY` | Contenido **completo** de `~/.ssh/billscan-deploy` (la privada, con `-----BEGIN OPENSSH PRIVATE KEY-----`) |
| `DEPLOY_PATH` | `/opt/billscan` |
| `DEPLOY_SSH_KNOWN_HOSTS` | Opcional, recomendado. Obtenerlo en `[laptop]`: `ssh-keyscan -H <IP-del-VPS>` y pegar la salida. Si se deja vacío, el workflow hace `ssh-keyscan` en cada run (TOFU). |

Verificar: la lista de secrets debe mostrar los 5 nombres (el último puede
faltar si se acepta TOFU). Los valores nunca se muestran después de guardarlos.

---

## 5. Primer despliegue manual (validar antes de activar el CI)

**Por qué manual primero:** si algo falla (build, migraciones, Caddy), se
ve en directo y no se dispara un deploy automático encima.

**Primero, que exista la imagen.** La imagen solo se construye con push
a `main`. Así que antes de esto hay que mergear `chore/prod-deploy` a
`main` (PR) y ver en `[GitHub web]` → Actions → Deploy que el job
`build-push` termina en verde. Anotar el SHA del commit mergeado.

```bash
# En el VPS como deploy:
cd /opt/billscan
export IMAGE_TAG=sha-<sha-del-commit-mergeado>
docker compose pull
# Salida esperada: Pulling app ... Pulled, Pulling migrate ... Pulled,
# Pulling postgres ... Pulled, Pulling caddy ... Pulled.
# Si da 401 Unauthorized: el login de GHCR del §2 expiró o el token no
# tiene read:packages (ver §12).
docker compose up -d --wait --remove-orphans
# Salida esperada: ... healthy ... running. --wait falla si algún
# healthcheck no llega a healthy: en ese caso NO seguir, ver §12.
docker compose ps
# Salida esperada: caddy healthy/running, app healthy/running,
# postgres healthy/running, migrate exited (0).
docker compose logs migrate --tail 50
# Salida esperada: líneas de alembic, sin Traceback. Si hay error de
# migración, la app no arranca (es lo diseñado): ver §6.
docker compose logs app --tail 50
# Salida esperada: Uvicorn running on http://0.0.0.0:8000, sin Traceback.
```

---

## 6. Migraciones de base de datos

Las migraciones **no** las corre la app: las corre el servicio `migrate`
(`alembic upgrade head`) en cada `up`, y la app espera a que termine con
éxito (`depends_on: service_completed_successfully`).

```bash
# En el VPS como deploy:
docker compose logs migrate --tail 100
docker compose exec postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT version FROM alembic_version;"
# Salida esperada: una fila con la última revisión (la 18ª migración).
# Si no sabes el usuario/BD, sácalos del .env: grep POSTGRES_ .env
docker compose exec postgres psql -U billscan -d billscan -c '\dt'
# Salida esperada: lista de tablas (receipt_jobs_details, receipts, ...).
# Para aplicar una migración nueva en el futuro: basta con desplegar
# (el CI hace pull + up y migrate corre solo). No correr alembic a mano
# en el VPS salvo para diagnosticar.
```

---

## 7. Pruebas de humo

```bash
# En la laptop:
curl -fsS https://faustomendoza.tech/
# Salida esperada: {"status":200,"message":"Funcionando"}
curl -s -o /dev/null -w '%{http_code}\n' https://faustomendoza.tech/docs
# 200 hoy (docs abiertas: hallazgo de Fase 1, pendiente de Diff 1 / decisión).
# Comprobar certificado:
curl -v https://faustomendoza.tech/ 2>&1 | grep -i "issuer\|SSL certificate"
# Salida esperada: issuer: C=US, O=Let's Encrypt. Si es autofirmado o
# falla el TLS, ver §12 (certificado).
```

```bash
# Puertos 5432 y 5678 cerrados desde fuera:
# En la laptop:
nc -zv faustomendoza.tech 5432; echo "exit: $?"
nc -zv faustomendoza.tech 5678; echo "exit: $?"
# Salida esperada: Connection refused / timed out, exit distinto de 0.
# Si conecta, algo publica esos puertos: parar y revisar el compose.
# En el VPS (para confirmar qué escucha realmente):
sudo ss -tlnp | grep -E ':(80|443|5432|5678|8000)\b'
# Salida esperada: solo 80 y 443 en 0.0.0.0 (Caddy). 5432/8000 no deben
# aparecer en escucha pública; 8000 solo existe dentro de la red Docker.
```

---

## 8. Primer backup, subida a R2 y restauración de prueba

```bash
# En el VPS como deploy:
# 1) Regla de ciclo de vida en R2 (una vez, en [Cloudflare web]):
#    R2 -> bucket de backups -> Settings -> Object lifecycle:
#    Delete objects older than 30 days. Sin esto, R2 crece sin límite.
# 2) Backup:
cd /opt/billscan && ./backup_db.sh backup
# Salida esperada: pg_dump ... dump OK ... subida OK ... backup completado.
ls -lh backups/
aws s3 ls "s3://<R2_BACKUP_BUCKET_NAME>/backups/" --endpoint-url "https://<R2_ACCOUNT_ID>.r2.cloudflarestorage.com"
# Salida esperada: el mismo archivo .sql.gz en local y en R2.
# 3) Restauración de prueba en base temporal (no toca producción):
./backup_db.sh restore backups/billscan-<fecha>.sql.gz billscan_restore_test
docker compose exec postgres psql -U billscan -d billscan_restore_test -c '\dt'
# Salida esperada: mismas tablas que en §6. Si \dt sale vacío, la
# restauración falló: no dar por bueno el backup.
docker compose exec postgres psql -U billscan -d postgres -c 'DROP DATABASE billscan_restore_test;'
# 4) Cron nocturno (crontab del usuario deploy, no de root):
crontab -e
# Añadir esta línea (3 AM UTC):
# 0 3 * * * /opt/billscan/backup_db.sh backup >> /opt/billscan/backups/backup.log 2>&1
crontab -l
# Salida esperada: la línea de arriba. El backup NO incluye los archivos
# de R2 (tickets/CFDI): solo la BD.
```

---

## 9. Activar el pipeline y deploy de prueba con un cambio mínimo

El pipeline se activa solo: ya está en `.github/workflows/deploy.yml` y
dispara con cada push a `main`. Para probarlo sin tocar lógica:

```bash
# En la laptop, en main:
# Cambio mínimo: una línea en deploy/DEPLOY.md o un comentario.
# Ejemplo: añadir la fecha del primer deploy en este archivo.
git commit -am "docs: anotar fecha del primer despliegue" && git push origin main
```
Verificar en `[GitHub web]` → Actions → Deploy: `build-push` verde,
`deploy` verde, con el log mostrando `Smoke OK: https://faustomendoza.tech/`.
Verificar en `[VPS]`:
```bash
docker compose ps
docker compose exec app python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/').status)"
# Salida esperada: 200
```

---

## 10. Rollback: volver a una imagen anterior por tag SHA

```bash
# En el VPS como deploy:
cd /opt/billscan
# Ver qué SHA se desplegó antes (git log en la laptop, o Actions -> Deploy):
git -C ~/billscan-api log --oneline -5  # en la laptop, si tienes el repo
# O en GitHub web: Packages -> billscan-api -> tags (latest y sha-...).
export IMAGE_TAG=sha-<sha-anterior-bueno>
docker compose pull
docker compose up -d --wait --remove-orphans
docker compose ps
curl -fsS https://faustomendoza.tech/
# Salida esperada: 200 y la versión anterior en funcionamiento.
# Si el rollback es por una migración mala, OJO: `alembic downgrade`
# NO se hace solo. Hay que valorar si la migración anterior es
# reversible (ver el archivo de migración: downgrade()).
# Para fijar el rollback como despliegue "oficial", hacer revert del
# commit en main y dejar que el CI despliegue el sha del revert.
```

---

## 11. Monitoreo mínimo y qué mirar en los logs

- **Monitor externo de /:** UptimeRobot / Better Stack (plan gratis):
  monitor HTTPS a `https://faustomendoza.tech/` cada 5 min, alerta por
  email si no responde 200. Sin esto, un VPS caído se descubre por un usuario.
  (Cuando se apruebe el Diff 1, cambiar el monitor a `/health/ready`.)
- **Errores de aplicación:** hoy no hay Sentry ni captura de errores en
  el código. Lo mínimo es revisar logs a diario la primera semana:
  ```bash
  # En el VPS:
  docker compose logs -f app
  docker compose logs app --since 1h | grep -i "ERROR\|Traceback\|Fallo" | tail -50
  docker compose ps
  docker stats --no-stream
  # Salida esperada: app < 700 MB, postgres < 450 MB. Si app está cerca
  # de 700 MB de forma sostenida, es OOM en camino (ver §12).
  ```
- **Disco:** `df -h /` y `docker system df`. Si `/` pasa del 80%, revisar
  `docker image prune -f` y los logs (rotación 10m x3 por contenedor).
- **Jobs atascados:** no hay monitor automático. Consulta manual:
  ```sql
  SELECT id, status, created_at, updated_at FROM receipt_jobs_details
  WHERE status IN ('RECEIVED','EXTRACTING') AND updated_at < now() - interval '15 minutes';
  ```
  Si devuelve filas de forma recurrente, es el Diff 3 pendiente.

---

## 12. Problemas comunes

| Problema | Causa probable | Solución |
|---|---|---|
| `app` OOM-killed (`docker compose ps` lo muestra reiniciando, `dmesg` / `docker inspect` con `OOMKilled: true`) | Lote de uploads grande, o pico de Gemini + R2 en 700 MB | Bajar el lote en el cliente; aprobar Diff 2 (10 MB/archivo); si es sostenido, bajar Postgres a 384 MB y subir app a 768 MB (no quitar los límites) |
| Certificado no se emite (`Caddy: acme ... timeout` / `curl: SSL connect error`) | DNS A no apunta al VPS, o 80/443 bloqueados por ufw / Interserver | Verificar §0 (`dig`), `ufw status`, y `docker compose logs caddy`. Caddy reintenta solo; no tocar el Caddyfile |
| `401 Unauthorized` en `docker compose pull` | Token GHCR sin `read:packages`, o login expirado | Repetir §2 con un token nuevo con solo `read:packages` |
| Healthcheck de app falla / `up --wait` timeout | Arranque lento en 1 vCPU (imports), o la app no levanta por `.env` incompleto | `docker compose logs app`: si es `KeyError`/variable requerida, completar `.env`; si es lentitud, esperar: el start-period es 60s |
| `migrate` falla y la app no arranca | Migración incompatible con datos existentes, o Postgres no estaba sano | `docker compose logs migrate`; no forzar con `alembic stamp`; revisar la migración y, si hace falta, rollback (§10) |
| Caddy 502 Bad Gateway | App caída o no sana | `docker compose ps`, `docker compose logs app`, `curl` interno a `app:8000` desde Caddy: `docker compose exec caddy wget -qO- http://app:8000/` |
| Jobs atascados tras un reinicio (`RECEIVED`/`EXTRACTING` viejos) | Cola en memoria: es el diseño actual, no un bug nuevo | Re-subir el ticket, o aprobar Diff 3 (barrido). No hay reconciliación automática hoy |
| `docker compose up` dice `port is already allocated` | Otro proceso en 80/443 (nginx/apache en el VPS) | `sudo ss -tlnp \| grep -E ':80|:443'` y parar el otro servicio |
| Backup falla con `aws: command not found` | AWS CLI no instalado o no en PATH de cron | Instalar con `sudo apt-get install -y awscli` (§1); el script ya fija PATH |
| `scp` del workflow falla con `Permission denied (publickey)` | `DEPLOY_SSH_KEY` mal pegada (falta BEGIN/END) o usuario sin llave | Revisar el secret en GitHub (reescribirlo completo) y `~/.ssh/authorized_keys` en el VPS |
