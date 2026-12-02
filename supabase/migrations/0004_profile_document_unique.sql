-- Evita registros duplicados por cédula/documento.
-- Dos personas distintas pueden tener el mismo nombre, pero no la misma cédula.
CREATE UNIQUE INDEX IF NOT EXISTS uq_profiles_document_normalized
    ON public.profiles ((replace(upper(coalesce(document, '')), '-', '')))
    WHERE document IS NOT NULL AND btrim(document) <> '';
