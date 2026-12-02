-- ============================================================================
-- DashPay / migracion inicial (PostgreSQL 15+ / Supabase)
-- Esquema equivalente a prisma/schema.prisma y a app/models/.
-- Ejecutar en el SQL Editor de Supabase o con `supabase db push`.
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- ---------------------------------------------------------------------------
-- Tipos enum (los nombres coinciden con los Enum de SQLAlchemy y Prisma)
-- ---------------------------------------------------------------------------
DO $$ BEGIN
    CREATE TYPE "Role" AS ENUM ('owner', 'guard');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE "SettlementStatus" AS ENUM ('pending', 'settled', 'discrepancy');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE "SaleChannel" AS ENUM ('self_checkout_qr', 'merchant_assisted');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE "PaymentMethod" AS ENUM ('pago_movil_bdv', 'transfer_bdv', 'cash_usd', 'usdt');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE "SaleStatus" AS ENUM ('pending', 'paid', 'cancelled');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE "TicketStatus" AS ENUM ('active', 'redeemed', 'voided');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE "FulfillmentType" AS ENUM ('self_scan');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE "FulfillmentStatus" AS ENUM ('not_required', 'preparing', 'ready', 'delivered');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE "ScanResult" AS ENUM ('valid_approved', 'already_redeemed', 'invalid_signature', 'not_found');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- ---------------------------------------------------------------------------
-- 1. merchants
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.merchants (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    business_name       VARCHAR(150) NOT NULL,
    rif                 VARCHAR(20) NOT NULL UNIQUE,
    address             TEXT,
    bdv_account_number  CHAR(20) NOT NULL CHECK (bdv_account_number ~ '^[0-9]{20}$'),
    settings            JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- 2. profiles (id vinculado a auth.users)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.profiles (
    id             UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    merchant_id    UUID NOT NULL REFERENCES public.merchants(id) ON DELETE CASCADE,
    full_name      VARCHAR(120) NOT NULL,
    role           "Role" NOT NULL,
    pin_hash       TEXT,
    assigned_gate  VARCHAR(50),
    is_active      BOOLEAN NOT NULL DEFAULT TRUE,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_profiles_merchant ON public.profiles (merchant_id);

-- ---------------------------------------------------------------------------
-- 3. exchange_rates
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.exchange_rates (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    usd_to_ves  NUMERIC(14, 4) NOT NULL CHECK (usd_to_ves > 0),
    source      VARCHAR(80) NOT NULL,
    fetched_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_exchange_rates_fetched_at ON public.exchange_rates (fetched_at DESC);

-- ---------------------------------------------------------------------------
-- 4. products
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.products (
    id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    merchant_id           UUID NOT NULL REFERENCES public.merchants(id) ON DELETE CASCADE,
    name                  VARCHAR(180) NOT NULL,
    sku                   VARCHAR(80) NOT NULL,
    barcode               VARCHAR(64),
    category              VARCHAR(80),
    price_usd             NUMERIC(12, 2) NOT NULL CHECK (price_usd >= 0),
    stock_quantity        INTEGER NOT NULL DEFAULT 0 CHECK (stock_quantity >= 0),
    min_stock_alert       INTEGER NOT NULL DEFAULT 5 CHECK (min_stock_alert >= 0),
    requires_prescription BOOLEAN NOT NULL DEFAULT FALSE,
    is_active             BOOLEAN NOT NULL DEFAULT TRUE,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_products_merchant_sku UNIQUE (merchant_id, sku)
);
CREATE INDEX IF NOT EXISTS idx_products_merchant_active ON public.products (merchant_id, is_active);
CREATE INDEX IF NOT EXISTS idx_products_merchant_barcode ON public.products (merchant_id, barcode);

-- ---------------------------------------------------------------------------
-- 5. cash_closures
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.cash_closures (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    merchant_id       UUID NOT NULL REFERENCES public.merchants(id) ON DELETE CASCADE,
    closed_by_id      UUID REFERENCES public.profiles(id) ON DELETE SET NULL,
    total_usd         NUMERIC(14, 2) NOT NULL DEFAULT 0,
    total_ves         NUMERIC(14, 2) NOT NULL DEFAULT 0,
    bdv_reference     VARCHAR(60),
    settlement_status "SettlementStatus" NOT NULL DEFAULT 'pending',
    opened_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    closed_at         TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_closures_merchant_opened ON public.cash_closures (merchant_id, opened_at DESC);

-- ---------------------------------------------------------------------------
-- 6. sales
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.sales (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    merchant_id    UUID NOT NULL REFERENCES public.merchants(id) ON DELETE CASCADE,
    owner_id       UUID REFERENCES public.profiles(id) ON DELETE SET NULL,
    closure_id     UUID REFERENCES public.cash_closures(id) ON DELETE SET NULL,
    channel        "SaleChannel" NOT NULL,
    payment_method "PaymentMethod" NOT NULL,
    bank_reference VARCHAR(80),
    subtotal_usd   NUMERIC(14, 2) NOT NULL,
    total_usd      NUMERIC(14, 2) NOT NULL,
    total_ves      NUMERIC(14, 2) NOT NULL,
    bcv_rate_used  NUMERIC(14, 4) NOT NULL,
    status         "SaleStatus" NOT NULL DEFAULT 'pending',
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_sales_merchant_created ON public.sales (merchant_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_sales_merchant_status ON public.sales (merchant_id, status);
CREATE INDEX IF NOT EXISTS idx_sales_closure ON public.sales (closure_id);

-- ---------------------------------------------------------------------------
-- 7. sale_items
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.sale_items (
    id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    sale_id               UUID NOT NULL REFERENCES public.sales(id) ON DELETE CASCADE,
    product_id            UUID NOT NULL REFERENCES public.products(id) ON DELETE RESTRICT,
    product_name_snapshot VARCHAR(180) NOT NULL,
    quantity              INTEGER NOT NULL CHECK (quantity > 0),
    unit_price_usd        NUMERIC(12, 2) NOT NULL,
    subtotal_usd          NUMERIC(14, 2) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sale_items_sale ON public.sale_items (sale_id);

-- ---------------------------------------------------------------------------
-- 8. tickets
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.tickets (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    sale_id              UUID NOT NULL UNIQUE REFERENCES public.sales(id) ON DELETE CASCADE,
    merchant_id          UUID NOT NULL REFERENCES public.merchants(id) ON DELETE CASCADE,
    ticket_code          VARCHAR(16) NOT NULL UNIQUE,
    qr_signature         VARCHAR(128) NOT NULL,
    status               "TicketStatus" NOT NULL DEFAULT 'active',
    fulfillment_type     "FulfillmentType" NOT NULL DEFAULT 'self_scan',
    fulfillment_status   "FulfillmentStatus" NOT NULL DEFAULT 'not_required',
    redeemed_at          TIMESTAMPTZ,
    redeemed_by_guard_id UUID REFERENCES public.profiles(id) ON DELETE SET NULL,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_tickets_merchant_status ON public.tickets (merchant_id, status);

-- ---------------------------------------------------------------------------
-- 9. security_scan_logs
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.security_scan_logs (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    merchant_id UUID NOT NULL REFERENCES public.merchants(id) ON DELETE CASCADE,
    guard_id    UUID REFERENCES public.profiles(id) ON DELETE SET NULL,
    ticket_id   UUID REFERENCES public.tickets(id) ON DELETE SET NULL,
    raw_input   TEXT NOT NULL,
    scan_result "ScanResult" NOT NULL,
    scanned_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_scan_logs_merchant_scanned ON public.security_scan_logs (merchant_id, scanned_at DESC);

-- ---------------------------------------------------------------------------
-- updated_at automático (merchants y products)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.app_set_updated_at() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_merchants_updated_at ON public.merchants;
CREATE TRIGGER trg_merchants_updated_at BEFORE UPDATE ON public.merchants
    FOR EACH ROW EXECUTE FUNCTION public.app_set_updated_at();

DROP TRIGGER IF EXISTS trg_products_updated_at ON public.products;
CREATE TRIGGER trg_products_updated_at BEFORE UPDATE ON public.products
    FOR EACH ROW EXECUTE FUNCTION public.app_set_updated_at();

-- ---------------------------------------------------------------------------
-- Helpers para RLS (SECURITY DEFINER evita recursión sobre profiles)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.app_merchant_id() RETURNS UUID
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT merchant_id FROM public.profiles
    WHERE id = auth.uid() AND is_active
    LIMIT 1;
$$;

CREATE OR REPLACE FUNCTION public.app_is_owner() RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.profiles
        WHERE id = auth.uid() AND role = 'owner' AND is_active
    );
$$;

REVOKE ALL ON FUNCTION public.app_merchant_id() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.app_is_owner() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.app_merchant_id() TO authenticated;
GRANT EXECUTE ON FUNCTION public.app_is_owner() TO authenticated;

-- ---------------------------------------------------------------------------
-- Row Level Security
-- ---------------------------------------------------------------------------
ALTER TABLE public.merchants          ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.profiles           ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.exchange_rates     ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.products           ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cash_closures      ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.sales              ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.sale_items         ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tickets            ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.security_scan_logs ENABLE ROW LEVEL SECURITY;

-- merchants
DROP POLICY IF EXISTS "merchants_select_own" ON public.merchants;
CREATE POLICY "merchants_select_own" ON public.merchants FOR SELECT TO authenticated
    USING (id = public.app_merchant_id());
DROP POLICY IF EXISTS "merchants_update_owner" ON public.merchants;
CREATE POLICY "merchants_update_owner" ON public.merchants FOR UPDATE TO authenticated
    USING (id = public.app_merchant_id() AND public.app_is_owner())
    WITH CHECK (id = public.app_merchant_id() AND public.app_is_owner());

-- profiles
DROP POLICY IF EXISTS "profiles_select_scope" ON public.profiles;
CREATE POLICY "profiles_select_scope" ON public.profiles FOR SELECT TO authenticated
    USING (id = auth.uid() OR merchant_id = public.app_merchant_id());
DROP POLICY IF EXISTS "profiles_update_scope" ON public.profiles;
CREATE POLICY "profiles_update_scope" ON public.profiles FOR UPDATE TO authenticated
    USING (id = auth.uid() OR merchant_id = public.app_merchant_id())
    WITH CHECK (id = auth.uid() OR merchant_id = public.app_merchant_id());

-- exchange_rates (solo lectura para clientes autenticados)
DROP POLICY IF EXISTS "exchange_rates_read" ON public.exchange_rates;
CREATE POLICY "exchange_rates_read" ON public.exchange_rates FOR SELECT TO authenticated
    USING (true);

-- products
DROP POLICY IF EXISTS "products_all_scope" ON public.products;
CREATE POLICY "products_all_scope" ON public.products FOR ALL TO authenticated
    USING (merchant_id = public.app_merchant_id())
    WITH CHECK (merchant_id = public.app_merchant_id());

-- cash_closures
DROP POLICY IF EXISTS "closures_all_scope" ON public.cash_closures;
CREATE POLICY "closures_all_scope" ON public.cash_closures FOR ALL TO authenticated
    USING (merchant_id = public.app_merchant_id())
    WITH CHECK (merchant_id = public.app_merchant_id());

-- sales
DROP POLICY IF EXISTS "sales_select_scope" ON public.sales;
CREATE POLICY "sales_select_scope" ON public.sales FOR SELECT TO authenticated
    USING (merchant_id = public.app_merchant_id());
DROP POLICY IF EXISTS "sales_insert_scope" ON public.sales;
CREATE POLICY "sales_insert_scope" ON public.sales FOR INSERT TO authenticated
    WITH CHECK (merchant_id = public.app_merchant_id());
DROP POLICY IF EXISTS "sales_update_scope" ON public.sales;
CREATE POLICY "sales_update_scope" ON public.sales FOR UPDATE TO authenticated
    USING (merchant_id = public.app_merchant_id())
    WITH CHECK (merchant_id = public.app_merchant_id());

-- sale_items (el alcance se hereda de la venta padre)
DROP POLICY IF EXISTS "sale_items_all_scope" ON public.sale_items;
CREATE POLICY "sale_items_all_scope" ON public.sale_items FOR ALL TO authenticated
    USING (EXISTS (
        SELECT 1 FROM public.sales s
        WHERE s.id = sale_items.sale_id AND s.merchant_id = public.app_merchant_id()
    ))
    WITH CHECK (EXISTS (
        SELECT 1 FROM public.sales s
        WHERE s.id = sale_items.sale_id AND s.merchant_id = public.app_merchant_id()
    ));

-- tickets
DROP POLICY IF EXISTS "tickets_all_scope" ON public.tickets;
CREATE POLICY "tickets_all_scope" ON public.tickets FOR ALL TO authenticated
    USING (merchant_id = public.app_merchant_id())
    WITH CHECK (merchant_id = public.app_merchant_id());

-- security_scan_logs
DROP POLICY IF EXISTS "scan_logs_scope" ON public.security_scan_logs;
CREATE POLICY "scan_logs_scope" ON public.security_scan_logs FOR ALL TO authenticated
    USING (merchant_id = public.app_merchant_id())
    WITH CHECK (merchant_id = public.app_merchant_id());

-- Permisos base de esquema (RLS sigue siendo la barrera real)
GRANT USAGE ON SCHEMA public TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO authenticated;
