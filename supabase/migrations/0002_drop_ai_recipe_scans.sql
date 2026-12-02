-- DashPay: se elimina por completo la funcionalidad de récipes con IA.
-- La tabla podía existir en proyectos donde se aplicó una versión anterior
-- del esquema. La migración es idempotente para poder reejecutarla sin riesgo.
DROP TABLE IF EXISTS public.ai_recipe_scans CASCADE;
