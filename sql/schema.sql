-- ============================================================
-- DashPay — Schema SQL para Supabase
-- Ejecutar en: Supabase Dashboard > SQL Editor > New Query
-- ============================================================

-- ── Extensions ──────────────────────────────────────
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ── ENUM Types ──────────────────────────────────────

-- Estados posibles de una transacción
CREATE TYPE transaction_status AS ENUM (
    'PENDING',         -- Orden creada, esperando pago
    'PAID',            -- Banco confirmó el pago
    'REFUNDED',        -- Pago reembolsado
    'VERIFIED_EXIT'    -- Guardia verificó QR de salida
);

-- Roles de usuario
CREATE TYPE user_role AS ENUM (
    'customer',        -- Cliente que compra
    'cashier',         -- Cajero (futuro)
    'guard',           -- Guardia/verificador de salida
    'admin'            -- Administrador
);

-- ── Profiles (Usuarios) ─────────────────────────────

CREATE TABLE profiles (
    id          UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    auth_id     UUID UNIQUE,                          -- FK a auth.users de Supabase (opcional)
    full_name   VARCHAR(150) NOT NULL,
    email       VARCHAR(255) UNIQUE NOT NULL,
    phone       VARCHAR(20),
    role        user_role NOT NULL DEFAULT 'customer',
    avatar_url  TEXT,
    is_active   BOOLEAN NOT NULL DEFAULT true,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_profiles_email ON profiles(email);
CREATE INDEX idx_profiles_role  ON profiles(role);

-- ── Stores (Comercios) ──────────────────────────────

CREATE TABLE stores (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name            VARCHAR(200) NOT NULL,
    rif             VARCHAR(20) UNIQUE NOT NULL,       -- RIF del comercio (J-12345678-9)
    address         TEXT,
    phone           VARCHAR(20),
    owner_id        UUID REFERENCES profiles(id) ON DELETE SET NULL,
    is_active       BOOLEAN NOT NULL DEFAULT true,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_stores_rif ON stores(rif);

-- ── Products (Productos) ────────────────────────────

CREATE TABLE products (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    store_id        UUID NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    barcode         VARCHAR(50) NOT NULL,
    sku             VARCHAR(50),
    name            VARCHAR(250) NOT NULL,
    description     TEXT,
    image_url       TEXT,
    price           NUMERIC(12, 2) NOT NULL CHECK (price >= 0),
    category        VARCHAR(100) NOT NULL DEFAULT 'General',
    stock_quantity  INTEGER NOT NULL DEFAULT 0 CHECK (stock_quantity >= 0),
    is_active       BOOLEAN NOT NULL DEFAULT true,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- Un código de barras debe ser único dentro de cada tienda
    CONSTRAINT uq_product_barcode_store UNIQUE (store_id, barcode)
);

CREATE INDEX idx_products_barcode  ON products(barcode);
CREATE INDEX idx_products_store    ON products(store_id);
CREATE INDEX idx_products_category ON products(category);

-- ── Transactions (Transacciones de Pago) ────────────

CREATE TABLE transactions (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    transaction_code    VARCHAR(20) UNIQUE NOT NULL,       -- Código corto legible (TXN-XXXXXXXX)
    customer_id         UUID NOT NULL REFERENCES profiles(id) ON DELETE RESTRICT,
    store_id            UUID NOT NULL REFERENCES stores(id) ON DELETE RESTRICT,
    status              transaction_status NOT NULL DEFAULT 'PENDING',

    -- Montos
    subtotal            NUMERIC(12, 2) NOT NULL CHECK (subtotal >= 0),
    tax_rate            NUMERIC(5, 4) NOT NULL DEFAULT 0.1600,    -- 16% IVA
    tax_amount          NUMERIC(12, 2) NOT NULL CHECK (tax_amount >= 0),
    total               NUMERIC(12, 2) NOT NULL CHECK (total >= 0),
    currency            VARCHAR(3) NOT NULL DEFAULT 'USD',

    -- Items del carrito (JSONB para flexibilidad)
    items               JSONB NOT NULL DEFAULT '[]'::jsonb,
    item_count          INTEGER NOT NULL DEFAULT 0,

    -- Datos bancarios
    authorization_code  VARCHAR(50),                       -- Código del banco al aprobar
    payment_method      VARCHAR(50) DEFAULT 'bancaribe',
    bank_reference      VARCHAR(100),                      -- Referencia del webhook bancario

    -- QR de salida
    qr_token            TEXT,                              -- JWT firmado para el QR
    qr_generated_at     TIMESTAMPTZ,

    -- Verificación de salida
    verified_by         UUID REFERENCES profiles(id),      -- Guardia que verificó
    verified_at         TIMESTAMPTZ,

    -- Timestamps
    paid_at             TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_transactions_customer ON transactions(customer_id);
CREATE INDEX idx_transactions_store    ON transactions(store_id);
CREATE INDEX idx_transactions_status   ON transactions(status);
CREATE INDEX idx_transactions_code     ON transactions(transaction_code);
CREATE INDEX idx_transactions_created  ON transactions(created_at DESC);

-- ── Trigger: auto-update updated_at ─────────────────

CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_profiles_updated_at
    BEFORE UPDATE ON profiles
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER trg_stores_updated_at
    BEFORE UPDATE ON stores
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER trg_products_updated_at
    BEFORE UPDATE ON products
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER trg_transactions_updated_at
    BEFORE UPDATE ON transactions
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- ── Row Level Security (RLS) ────────────────────────

ALTER TABLE profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE stores ENABLE ROW LEVEL SECURITY;
ALTER TABLE products ENABLE ROW LEVEL SECURITY;
ALTER TABLE transactions ENABLE ROW LEVEL SECURITY;

-- Policies permisivas para el service_role (backend)
-- El backend usa service_role key, así que tiene acceso total.
-- Para el cliente Flutter con anon key, define políticas más restrictivas.

CREATE POLICY "Service role full access on profiles"
    ON profiles FOR ALL
    USING (true) WITH CHECK (true);

CREATE POLICY "Service role full access on stores"
    ON stores FOR ALL
    USING (true) WITH CHECK (true);

CREATE POLICY "Service role full access on products"
    ON products FOR ALL
    USING (true) WITH CHECK (true);

CREATE POLICY "Service role full access on transactions"
    ON transactions FOR ALL
    USING (true) WITH CHECK (true);

-- Política para que Flutter (anon key) pueda leer productos
CREATE POLICY "Anyone can read active products"
    ON products FOR SELECT
    USING (is_active = true);

-- ── Seed Data (Demo) ────────────────────────────────

-- Perfil demo
INSERT INTO profiles (id, full_name, email, phone, role) VALUES
    ('a0000000-0000-0000-0000-000000000001', 'Cliente Demo', 'cliente@dashpay.com', '+58412-1234567', 'customer'),
    ('a0000000-0000-0000-0000-000000000002', 'Guardia Demo', 'guardia@dashpay.com', '+58412-7654321', 'guard');

-- Tienda demo
INSERT INTO stores (id, name, rif, address, owner_id) VALUES
    ('b0000000-0000-0000-0000-000000000001', 'DashPay Store Central', 'J-12345678-9', 'Av. Principal, Caracas', 'a0000000-0000-0000-0000-000000000001');

-- Productos demo
INSERT INTO products (store_id, barcode, sku, name, description, price, category, stock_quantity) VALUES
    ('b0000000-0000-0000-0000-000000000001', '7501000111011', 'SKU-001', 'Coca-Cola 600ml',       'Bebida gaseosa 600ml',             1.50,  'Bebidas',      120),
    ('b0000000-0000-0000-0000-000000000001', '7501000112018', 'SKU-002', 'Pepsi 500ml',            'Bebida gaseosa 500ml',             1.25,  'Bebidas',      95),
    ('b0000000-0000-0000-0000-000000000001', '7622300489434', 'SKU-003', 'Oreo Original 432g',     'Galletas de chocolate rellenas',   3.99,  'Snacks',       60),
    ('b0000000-0000-0000-0000-000000000001', '7501006580017', 'SKU-004', 'Doritos Nacho 150g',     'Tortilla chips sabor nacho',       2.75,  'Snacks',       45),
    ('b0000000-0000-0000-0000-000000000001', '7891000100103', 'SKU-005', 'Nescafé Clásico 200g',   'Café instantáneo',                 8.50,  'Despensa',     30),
    ('b0000000-0000-0000-0000-000000000001', '7501005102117', 'SKU-006', 'Harina PAN 1kg',         'Harina de maíz precocida',         2.20,  'Despensa',     200),
    ('b0000000-0000-0000-0000-000000000001', '7591014010013', 'SKU-007', 'Arroz Mary 1kg',         'Arroz blanco tipo 1',              1.80,  'Despensa',     150),
    ('b0000000-0000-0000-0000-000000000001', '7702011195074', 'SKU-008', 'Jabón Palmolive 120g',   'Jabón de tocador',                 1.10,  'Higiene',      80),
    ('b0000000-0000-0000-0000-000000000001', '7501001164003', 'SKU-009', 'Papel Higiénico Scott',  'Papel higiénico doble hoja x4',    4.50,  'Higiene',      65),
    ('b0000000-0000-0000-0000-000000000001', '7591011002004', 'SKU-010', 'Leche Completa 1L',      'Leche entera pasteurizada',        1.95,  'Lácteos',      110);
