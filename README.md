# ⚡ DashPay Backend — FastAPI & Supabase

Este es el backend del MVP **DashPay** para el concurso **Shark Bank**. Provee una API REST modular y escalable construida con **FastAPI**, interconectada con **Supabase** como base de datos y motor de persistencia en tiempo real.

---

## 🛠️ Arquitectura del Sistema

El backend está diseñado siguiendo principios de **arquitectura limpia y modular por capas**:
1. **Rutas (Routes)**: Controladores HTTP que definen los endpoints, gestionan las peticiones y aplican validación automatizada usando Pydantic.
2. **Servicios (Services)**: Lógica de negocio core (cálculo de IVA, orquestación del flujo de pagos, transiciones de estado, generación de firmas criptográficas).
3. **Esquemas (Schemas)**: Modelos de datos Pydantic para validación y serialización de datos tipados de entrada/salida.
4. **Base de Datos & Seguridad (Database & Security)**: Integración con el SDK de Supabase (usando `service_role` para bypass de RLS del backend) y utilidades criptográficas para tokens de salida firmados con JWT (HMAC-SHA256).

---

## 🚀 Instalación y Ejecución Rápida

### Requisitos previos
- **Python 3.10+** instalado.

### 1. Clonar y configurar entorno
Crea tu entorno virtual de Python y activa:

```bash
# Crear entorno virtual
python -m venv venv

# Activar en Windows (PowerShell)
.\venv\Scripts\Activate.ps1

# Activar en Linux/macOS
source venv/bin/activate
```

Instala todas las dependencias listadas en `requirements.txt`:

```bash
pip install -r requirements.txt
```

### 2. Configurar variables de entorno
Crea o edita tu archivo `.env` basado en el archivo `.env.example`:

```ini
SUPABASE_URL=https://tu-proyecto.supabase.co
SUPABASE_SERVICE_KEY=tu-service-role-key-aqui
QR_SECRET_KEY=tu-firma-secreta-para-qr
BANCARIBE_WEBHOOK_SECRET=bancaribe-webhook-secret-key
```

> [!IMPORTANT]
> Debes usar el **Service Role Key** de Supabase en `SUPABASE_SERVICE_KEY` para permitir que el backend eluda las políticas de RLS e inserte/actualice registros libremente.

### 3. Ejecutar la Base de Datos
1. Ve al panel de Supabase.
2. Abre la sección de **SQL Editor**.
3. Pega e inicializa el script completo ubicado en `sql/schema.sql`. Este script creará las tablas `profiles`, `stores`, `products` y `transactions`, definirá los enums, registrará los triggers automáticos de `updated_at`, habilitará RLS y sembrará datos demo de prueba.

### 4. Iniciar el Servidor FastAPI
Ejecuta uvicorn para levantar la API en desarrollo con recarga automática:

```bash
uvicorn main:app --reload --port 8000
```

- **Documentación Interactiva (Swagger UI)**: http://127.0.0.1:8000/docs
- **Documentación Alternativa (ReDoc)**: http://127.0.0.1:8000/redoc
- **Verificación de Salud**: http://127.0.0.1:8000/health

---

## 🔄 Flujo Completo de Operación del MVP

### 1. Intención de Pago (Checkout)
Cuando el cliente en la app móvil de Flutter escanea los productos y hace clic en **"Pagar con Bancaribe"**, la app hace un `POST` al backend.

- **Endpoint**: `POST /api/v1/payments/checkout`
- **Request Body**:
  ```json
  {
    "customer_id": "a0000000-0000-0000-0000-000000000001",
    "store_id": "b0000000-0000-0000-0000-000000000001",
    "items": [
      {
        "product_id": "c0000000-0000-0000-0000-000000000001",
        "name": "Coca-Cola 600ml",
        "barcode": "7501000111011",
        "price": 1.50,
        "quantity": 2
      }
    ]
  }
  ```
- **Acción**: Crea la transacción en Supabase con estado `PENDING`, calcula el total final sumándole el **16% de IVA**, y retorna el `transaction_id` y `transaction_code`.

### 2. Conciliación Bancaria (Webhook de Bancaribe)
Simula el momento en el que el banco procesa la transferencia/pago móvil y le notifica al comercio que los fondos fueron transferidos con éxito.

- **Endpoint**: `POST /api/v1/payments/bancaribe-webhook`
- **Request Body**:
  ```json
  {
    "transaction_code": "TXN-XXXXXX",
    "bank_reference": "REF-987654321",
    "authorization_code": "AUTH-123456",
    "amount": 3.48,
    "status": "approved",
    "webhook_secret": "bancaribe-webhook-secret-key"
  }
  ```
- **Acción**:
  1. Valida que el secret del webhook sea correcto.
  2. Valida que el monto concuerde con el total esperado.
  3. Cambia el estado de la transacción en Supabase a `PAID`.
  4. Genera un **Token JWT único firmado criptográficamente** que expira en 24 horas y contiene el hash seguro del recibo.
  5. Retorna el token al frontend Flutter para que renderice el **QR de Salida**.

### 3. Verificación de Salida (Guardia/Portero)
En la puerta de la tienda, el guardia de seguridad escanea el código QR del cliente mediante una interfaz especial y envía la información al backend.

- **Endpoint**: `GET /api/v1/payments/verify-qr/{transaction_id}`
- **Query Params**: `qr_token` (opcional, valida criptográficamente que no esté adulterado ni vencido), `guard_id` (opcional, rastrea qué guardia validó la salida).
- **Acción**:
  1. Si se provee `qr_token`, desencripta y valida el JWT usando `QR_SECRET_KEY`.
  2. Consulta a Supabase para verificar que el estado de la transacción sea `PAID`.
  3. Actualiza el estado a `VERIFIED_EXIT`, registrando `verified_at` y el `verified_by`.
  4. Cierra el ciclo de compra de manera segura previniendo la doble salida con una misma orden.
