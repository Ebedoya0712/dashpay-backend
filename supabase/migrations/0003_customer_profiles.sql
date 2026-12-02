-- ============================================================================
-- Permite guardar usuarios normales (role = 'customer') en public.profiles
-- con sus datos del formulario (email, document, phone) sin exigir merchant_id.
-- ============================================================================

ALTER TYPE "Role" ADD VALUE IF NOT EXISTS 'customer';

ALTER TABLE public.profiles
    ALTER COLUMN merchant_id DROP NOT NULL,
    ADD COLUMN IF NOT EXISTS email    VARCHAR(255),
    ADD COLUMN IF NOT EXISTS document VARCHAR(30),
    ADD COLUMN IF NOT EXISTS phone    VARCHAR(30);
