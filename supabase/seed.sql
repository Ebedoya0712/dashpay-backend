-- ============================================================================
-- DashPay / datos de demostración
-- Ejecutar DESPUÉS de supabase/migrations/0001_init.sql.
-- Idempotente: se puede repetir sin duplicar registros.
-- El perfil owner solo se crea si existe en auth.users el usuario demo
-- owner@dashpay.demo (crearlo antes desde Supabase Auth > Add user).
-- ============================================================================

-- 1. Comercio demo -----------------------------------------------------------
INSERT INTO public.merchants (
    id, business_name, rif, address, bdv_account_number, settings, is_active
) VALUES (
    '11111111-1111-4111-8111-111111111111',
    'Mercado Central DashPay',
    'J-12345678-9',
    'Av. Principal 123, Caracas',
    '01020000000000001234',
    '{"currency":"VES","accept_usdt":true,"auto_settle":false,"ai_enabled":true}'::jsonb,
    TRUE
) ON CONFLICT (id) DO NOTHING;

-- 2. Perfil del dueño (si el usuario Auth existe) ----------------------------
INSERT INTO public.profiles (id, merchant_id, full_name, role, pin_hash, assigned_gate, is_active)
SELECT u.id,
       '11111111-1111-4111-8111-111111111111',
       'Ana Dueño',
       'owner',
       NULL,
       NULL,
       TRUE
FROM auth.users u
WHERE u.email = 'owner@dashpay.demo'
ON CONFLICT (id) DO NOTHING;

-- 3. Perfil guardia (si el usuario Auth existe) ------------------------------
INSERT INTO public.profiles (id, merchant_id, full_name, role, pin_hash, assigned_gate, is_active)
SELECT u.id,
       '11111111-1111-4111-8111-111111111111',
       'Carlos Guardia',
       'guard',
       NULL,
       'SALIDA-1',
       TRUE
FROM auth.users u
WHERE u.email = 'guard@dashpay.demo'
ON CONFLICT (id) DO NOTHING;

-- 4. Tasa BCV de ejemplo -----------------------------------------------------
INSERT INTO public.exchange_rates (id, usd_to_ves, source, fetched_at)
VALUES (
    '22222222-2222-4222-8222-222222222222',
    36.5000,
    'seed_bcv_manual',
    now()
) ON CONFLICT (id) DO NOTHING;

-- 5. Productos ---------------------------------------------------------------
INSERT INTO public.products (
    id, merchant_id, name, sku, barcode, category, price_usd,
    stock_quantity, min_stock_alert, requires_prescription, is_active
) VALUES
    ('33333333-3333-4333-8333-333333333331', '11111111-1111-4111-8111-111111111111',
     'Arroz 1 kg', 'ARROZ-1KG', '779000000001', 'Alimentos', 1.20, 80, 10, FALSE, TRUE),
    ('33333333-3333-4333-8333-333333333332', '11111111-1111-4111-8111-111111111111',
     'Aceite de oliva 500 ml', 'ACEITE-500', '779000000002', 'Alimentos', 6.50, 25, 5, FALSE, TRUE),
    ('33333333-3333-4333-8333-333333333333', '11111111-1111-4111-8111-111111111111',
     'Agua mineral 600 ml', 'AGUA-600', '779000000003', 'Bebidas', 0.80, 120, 20, FALSE, TRUE),
    ('33333333-3333-4333-8333-333333333334', '11111111-1111-4111-8111-111111111111',
     'Paracetamol 500 mg', 'PARA-500', '779000000004', 'Farmacia', 2.10, 15, 5, TRUE, TRUE)
ON CONFLICT (id) DO NOTHING;

-- 6. Cierre demo -------------------------------------------------------------
INSERT INTO public.cash_closures (
    id, merchant_id, closed_by_id, total_usd, total_ves, bdv_reference,
    settlement_status, opened_at, closed_at
)
VALUES (
    '44444444-4444-4444-8444-444444444444',
    '11111111-1111-4111-8111-111111111111',
    (SELECT p.id FROM public.profiles p
      WHERE p.merchant_id = '11111111-1111-4111-8111-111111111111' AND p.role = 'owner'
      LIMIT 1),
    0, 0, NULL,
    'pending',
    now() - interval '30 minutes',
    NULL
)
ON CONFLICT (id) DO NOTHING;

-- 7. Venta demo pagada -------------------------------------------------------
INSERT INTO public.sales (
    id, merchant_id, owner_id, closure_id, channel, payment_method, bank_reference,
    subtotal_usd, total_usd, total_ves, bcv_rate_used, status, created_at
)
VALUES (
    '55555555-5555-4555-8555-555555555555',
    '11111111-1111-4111-8111-111111111111',
    (SELECT p.id FROM public.profiles p
      WHERE p.merchant_id = '11111111-1111-4111-8111-111111111111' AND p.role = 'owner'
      LIMIT 1),
    NULL,
    'merchant_assisted',
    'pago_movil_bdv',
    'BDV-SEED-0001',
    3.20, 3.20, 116.80, 36.5000, 'paid',
    now() - interval '10 minutes'
)
ON CONFLICT (id) DO NOTHING;

-- 8. Items de la venta demo --------------------------------------------------
INSERT INTO public.sale_items (
    id, sale_id, product_id, product_name_snapshot, quantity, unit_price_usd, subtotal_usd
) VALUES
    ('66666666-6666-4666-8666-666666666661', '55555555-5555-4555-8555-555555555555',
     '33333333-3333-4333-8333-333333333331', 'Arroz 1 kg', 1, 1.20, 1.20),
    ('66666666-6666-4666-8666-666666666662', '55555555-5555-4555-8555-555555555555',
     '33333333-3333-4333-8333-333333333333', 'Agua mineral 600 ml', 2, 0.80, 1.60)
ON CONFLICT (id) DO NOTHING;

-- 9. Ticket demo -------------------------------------------------------------
-- Se siembra en estado 'voided' a propósito: los tickets reales los emite el
-- servicio QR con HMAC using QR_HMAC_SECRET_KEY. No se puede firmar un seed
-- con una clave que aún no se conoce en el entorno de despliegue.
INSERT INTO public.tickets (
    id, sale_id, merchant_id, ticket_code, qr_signature, status,
    fulfillment_type, fulfillment_status, created_at
) VALUES (
    '77777777-7777-4777-8777-777777777777',
    '55555555-5555-4555-8555-555555555555',
    '11111111-1111-4111-8111-111111111111',
    '#DP-8492',
    'seed-placeholder-signature',
    'voided',
    'self_scan',
    'not_required',
    now() - interval '10 minutes'
) ON CONFLICT (id) DO NOTHING;

