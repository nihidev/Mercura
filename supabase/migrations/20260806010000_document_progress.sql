-- Progress detail layer for live SSE status (stage + percentage).
-- Status enum stays pending|processing|completed|error.

ALTER TABLE public.documents
  ADD COLUMN IF NOT EXISTS progress_pct smallint NOT NULL DEFAULT 0
    CHECK (progress_pct >= 0 AND progress_pct <= 100),
  ADD COLUMN IF NOT EXISTS progress_stage text,
  ADD COLUMN IF NOT EXISTS progress_message text,
  ADD COLUMN IF NOT EXISTS progress_meta jsonb;

UPDATE public.documents
SET
  progress_stage = COALESCE(progress_stage, 'queued'),
  progress_message = COALESCE(progress_message, 'Waiting in queue')
WHERE progress_stage IS NULL;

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
    'status', COALESCE(NEW.status::text, OLD.status::text),
    'progress_pct', COALESCE(NEW.progress_pct, OLD.progress_pct, 0),
    'progress_stage', COALESCE(NEW.progress_stage, OLD.progress_stage),
    'progress_message', COALESCE(NEW.progress_message, OLD.progress_message)
  );
  PERFORM pg_notify('document_changes', payload::text);
  RETURN COALESCE(NEW, OLD);
END;
$$;
