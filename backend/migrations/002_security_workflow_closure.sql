-- Apply once to PostgreSQL before deploying the matching application version.
ALTER TABLE documents
    ADD COLUMN IF NOT EXISTS scan_status TEXT NOT NULL DEFAULT 'pending',
    ADD COLUMN IF NOT EXISTS scan_started_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS scan_completed_at TIMESTAMPTZ;

UPDATE documents
SET status = 'scan_pending'
WHERE scan_status = 'pending';

CREATE INDEX IF NOT EXISTS idx_documents_scan_status ON documents(scan_status);

ALTER TABLE actions
    ADD COLUMN IF NOT EXISTS subject TEXT NOT NULL DEFAULT '';

ALTER TABLE approvals
    ADD COLUMN IF NOT EXISTS payload_json JSONB NOT NULL DEFAULT '{}'::jsonb;

UPDATE approvals
SET status = 'invalidated',
    decision_note = 'Invalidated during exact-payload integrity migration'
WHERE status IN ('pending', 'approved');

ALTER TABLE followup_jobs
    ADD COLUMN IF NOT EXISTS claimed_at TIMESTAMPTZ;
