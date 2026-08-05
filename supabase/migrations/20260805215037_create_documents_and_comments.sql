-- documents + comments + notify trigger for SSE

CREATE TYPE public.document_status AS ENUM (
  'pending',
  'processing',
  'completed',
  'error'
);

CREATE TABLE public.documents (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  original_filename text NOT NULL,
  storage_bucket text NOT NULL DEFAULT 'spec-pdfs',
  storage_path text NOT NULL,
  status public.document_status NOT NULL DEFAULT 'pending',
  project_id text,
  project_name text,
  error_message text,
  raw_gemini_output jsonb,
  gemini_file_uri text,
  processing_started_at timestamptz,
  processing_completed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX documents_status_idx ON public.documents (status);
CREATE INDEX documents_created_at_idx ON public.documents (created_at DESC);

CREATE TABLE public.comments (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  document_id uuid NOT NULL REFERENCES public.documents (id) ON DELETE CASCADE,
  body text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX comments_document_id_idx ON public.comments (document_id);

CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  NEW.updated_at = now();
  RETURN NEW;
END;
$$;

CREATE TRIGGER documents_set_updated_at
BEFORE UPDATE ON public.documents
FOR EACH ROW
EXECUTE FUNCTION public.set_updated_at();

CREATE OR REPLACE FUNCTION public.notify_document_change()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
  payload json;
BEGIN
  payload := json_build_object(
    'id', COALESCE(NEW.id, OLD.id),
    'op', TG_OP,
    'status', COALESCE(NEW.status::text, OLD.status::text)
  );
  PERFORM pg_notify('document_changes', payload::text);
  RETURN COALESCE(NEW, OLD);
END;
$$;

CREATE TRIGGER documents_notify_change
AFTER INSERT OR UPDATE OR DELETE ON public.documents
FOR EACH ROW
EXECUTE FUNCTION public.notify_document_change();

ALTER TABLE public.documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.comments ENABLE ROW LEVEL SECURITY;

-- Deny-all for anon/authenticated; API/worker use direct DB URL (bypasses RLS) or service_role.
CREATE POLICY documents_deny_all ON public.documents
  AS RESTRICTIVE FOR ALL TO anon, authenticated
  USING (false) WITH CHECK (false);

CREATE POLICY comments_deny_all ON public.comments
  AS RESTRICTIVE FOR ALL TO anon, authenticated
  USING (false) WITH CHECK (false);
