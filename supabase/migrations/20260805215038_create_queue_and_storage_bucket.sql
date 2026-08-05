-- pgmq queue + private storage bucket for PDFs

CREATE EXTENSION IF NOT EXISTS pgmq;

DO $$
BEGIN
  PERFORM pgmq.create('document_processing');
EXCEPTION
  WHEN duplicate_table THEN
    NULL;
  WHEN OTHERS THEN
    -- Queue may already exist under a different error; ignore benign races.
    IF SQLERRM ILIKE '%already exists%' OR SQLERRM ILIKE '%duplicate%' THEN
      NULL;
    ELSE
      RAISE;
    END IF;
END $$;

INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
  'spec-pdfs',
  'spec-pdfs',
  false,
  104857600,
  ARRAY['application/pdf']::text[]
)
ON CONFLICT (id) DO UPDATE
SET
  public = EXCLUDED.public,
  file_size_limit = EXCLUDED.file_size_limit,
  allowed_mime_types = EXCLUDED.allowed_mime_types;

-- Private bucket with no permissive policies for anon/authenticated.
-- API/worker access Storage via S3-compatible credentials (service role path).
