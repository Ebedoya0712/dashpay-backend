# DashPay Backend

Backend **mobile-first** de DashPay (Scan & Go): autopago sin colas, tickets QR firmados con
**HMAC-SHA256**, tasa oficial **BCV/BDV** USD→VES y cierres de caja con referencia BDV.

Stack: **Python 3.12+ · FastAPI · Pydantic v2 · SQLAlchemy 2.0 (asyncpg)** sobre
**Supabase PostgreSQL**, con **Prisma** y SQL de Supabase como fuentes del modelo de datos.

---

## 1. Estructura

```text
prisma/schema.prisma           Modelo canónico (10 tablas + enums), sin URLs
prisma.config.ts               Conexión del CLI/Migrate (DIRECT_URL)
prisma/client.ts               PrismaClient 7 con driver adapter (DATABASE_URL)
supabase/migrations/           DDL, constraints, índices, triggers, RLS y helpers
supabase/seed.sql              Datos demo idempotentes
app/core/                      Config, JWT Supabase, roles, HMAC y PIN hash
app/db/                        Engine asyncpg, sesión y Base declarativa
app/models/                    10 modelos SQLAlchemy 2.0 mapeados al mismo esquema
app/schemas/                   Request/response Pydantic v2 por módulo
app/services/                  BCV, checkout, QR security e IA
app/api/v1/endpoints/          auth, merchants, products, sales, tickets, closures
```

---

## 2. Puesta en marcha

### 2.1 Variables de entorno

```bash
cp .env.example .env
# Edita DATABASE_URL, DIRECT_URL, SUPABASE_JWT_SECRET y QR_HMAC_SECRET_KEY.
```

- `DATABASE_URL`: **Transaction pooler (puerto 6543)**. La API la convierte a
  `postgresql+asyncpg://` y abre la conexión con `statement_cache_size=0` (obligatorio con PgBouncer
  en modo transaction).
- `DIRECT_URL`: **Session pooler (puerto 5432)**. La usan migraciones, seeders y Prisma.
- `QR_HMAC_SECRET_KEY`: **cámbiala en producción**; rotarla invalida todos los tickets activos.
- `BCV_RATE_API_URL`: endpoint JSON; se aceptan formatos como `{"usd_to_ves": 36.5}`,
  `{"data":{"rate":36.5}}` o una lista de objetos con esas claves.

### 2.2 Prisma 7 (validar / generar cliente)

Prisma 7 ya **no acepta `url`/`directUrl` dentro de `schema.prisma`**. Las conexiones viven en
`prisma.config.ts` y el cliente se crea con un *driver adapter*:

- `prisma.config.ts` → usa `DIRECT_URL` (Session pooler, 5432) para CLI/Migrate.
- `prisma/client.ts` → crea `new PrismaClient({ adapter })` con `DATABASE_URL` (Transaction pooler, 6543).
- `prisma/schema.prisma` → solo define el `provider` y el modelo de datos.

```bash
npm install
npm run prisma:validate
npm run prisma:format:check
npm run prisma:generate
# Opcional, si prefieres gestionar migraciones con Prisma:
npm run prisma:migrate -- --name init
```

### 2.3 Supabase: migración y seed

Opción A — SQL Editor de Supabase:

1. Pega y ejecuta `supabase/migrations/0001_init.sql`.
2. Crea en **Authentication → Users** los usuarios `owner@dashpay.demo` y `guard@dashpay.demo`.
3. Ejecuta `supabase/seed.sql` (idempotente). El seed crea los perfiles solo si esos usuarios existen.
4. Copia el `access_token` de cualquiera de esos usuarios para probar endpoints protegidos.

Opción B — CLI:

```bash
supabase link --project-ref <tu-ref>
supabase db push
supabase db execute --file supabase/seed.sql
```

Opción C — script repetible del repo (recomendado): usa `DIRECT_URL`, aplica migración + seed y
verifica los conteos. Se puede ejecutar las veces que quiera sin duplicar registros:

```bash
pip install -r requirements.txt
python scripts/apply_supabase.py
# Solo verificar sin escribir:
python scripts/apply_supabase.py --verify-only
```

El seed crea los perfiles demo solo si ya existen en `auth.users`; si no hay usuarios, termina
correctamente con `profiles = 0`. La funcionalidad de IA está pausada y su fila demo se elimina en
cada ejecución.

### 2.4 API

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

- Swagger: `http://127.0.0.1:8000/docs`
- Healthcheck: `http://127.0.0.1:8000/health`
- Base API: `http://127.0.0.1:8000/api/v1`

Docker:

```bash
docker build -t dashpay-backend .
docker run --env-file .env -p 8000:8000 dashpay-backend
```

---

## 3. Flujo de negocio

1. **Alta**: un usuario Supabase sin perfil llama a `POST /api/v1/merchants` y queda como `owner`.
2. **Catálogo**: `POST /api/v1/products` (o `seed.sql`).
3. **Checkout**: `POST /api/v1/sales/checkout` (público con `merchant_id`, o autenticado).
   - Bloquea las filas de productos, valida stock, descuenta inventario de forma condicional.
   - Obtiene la tasa BCV (caché TTL configurable) y calcula `subtotal_usd`, `total_ves`.
   - Crea la venta en `pending`, sus ítems y un ticket `#DP-XXXX` con firma HMAC.
   - Devuelve el `payload` exacto que el móvil debe renderizar como QR.
4. **Pago**: `POST /api/v1/sales/{id}/pay` con referencia BDV/Pago Móvil/USDT.
5. **Salida**: el guardia envía el contenido del QR a `POST /api/v1/tickets/scan`.
   - Se verifica la firma sobre `ticket_code|sale_id|merchant_id`.
   - Un `UPDATE ... WHERE status = 'active'` garantiza que un segundo intento devuelva
     `already_redeemed`. Toda tentativa se escribe en `security_scan_logs`.
6. **Cierre**: `POST /api/v1/closures` → `POST /api/v1/closures/{id}/close`, que suma las ventas
   `paid` sin cierre, las asocia al cierre y guarda el total USD/VES y la referencia BDV.

### Ejemplo de payload QR

```json
{"c":"#DP-8492","i":"9b2d...","m":"6e1f...","s":"A1b2C3...","t":"DP"}
```

### Roles

| Rol     | Permisos principales |
|---------|----------------------|
| `owner` | Config del comercio, productos, ventas, cierres, equipo, stock |
| `guard` | Lectura de ventas/tickets y escaneo de salida; sin cambios de configuración |

El JWT de Supabase se valida por firma HS256, audiencia `authenticated` y expiración.
El **rol autoritativo** es `profiles.role` en la base de datos, no el claim del token.
Las políticas RLS base limitan el acceso por `merchant_id` mediante
`public.app_merchant_id()` (SECURITY DEFINER) para evitar recursión.

---

## 4. Notas de consistencia del esquema

- Los nombres de enum en PostgreSQL (`"Role"`, `"SaleStatus"`, `"ScanResult"`, …) coinciden
  con `prisma/schema.prisma` y con `app/models/enums.py`.
- Los tipos numéricos son `NUMERIC(14,2)` para totales y `NUMERIC(14,4)` para la tasa;
  todo cálculo usa `Decimal` con `ROUND_HALF_UP`.
- `settings` y `extracted_items` son `JSONB`; `bdv_account_number` exige exactamente 20 dígitos.
- `tickets.sale_id` y `tickets.ticket_code` son únicos, y `redeemed_at` solo se escribe
  mediante transición atómica a `redeemed`.
- El backend **no ejecuta `CREATE TABLE`**: el esquema lo gestionan Prisma/SQL de Supabase.
  `init_db()` solo verifica conectividad al arrancar.
