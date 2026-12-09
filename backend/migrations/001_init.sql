-- ClaimPilot PostgreSQL / Supabase Migration 001
-- Creates core tables, indexes, foreign keys, and Row-Level Security (RLS) policies.

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

CREATE TABLE IF NOT EXISTS profiles (
    id TEXT PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL DEFAULT '',
    password_hash TEXT,
    timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS cases (
    id TEXT PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    user_id TEXT NOT NULL,
    title TEXT NOT NULL,
    complaint_type TEXT NOT NULL,
    product TEXT NOT NULL,
    seller TEXT NOT NULL DEFAULT '',
    purchase_date TEXT,
    amount DOUBLE PRECISION,
    description TEXT NOT NULL,
    desired_outcome TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'CASE_CREATED',
    previous_status TEXT,
    paused BOOLEAN NOT NULL DEFAULT FALSE,
    serial_number TEXT,
    readiness INTEGER NOT NULL DEFAULT 0 CHECK (readiness >= 0 AND readiness <= 100),
    plan_version INTEGER NOT NULL DEFAULT 0,
    plan JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_cases_user_id ON cases(user_id);

CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL CHECK (size_bytes > 0),
    sha256 TEXT NOT NULL DEFAULT '',
    doc_type TEXT NOT NULL DEFAULT 'other',
    storage_path TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'uploaded',
    extraction_method TEXT,
    page_count INTEGER,
    extracted_text TEXT,
    pages_json JSONB,
    quality DOUBLE PRECISION,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_documents_case_id ON documents(case_id);

CREATE TABLE IF NOT EXISTS evidence (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    document_id TEXT REFERENCES documents(id) ON DELETE SET NULL,
    field_name TEXT NOT NULL DEFAULT 'general',
    source_filename TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL,
    value TEXT,
    category TEXT NOT NULL,
    origin TEXT NOT NULL DEFAULT 'extracted',
    page INTEGER,
    confidence DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    verification TEXT NOT NULL DEFAULT 'unverified',
    user_note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_evidence_case_id ON evidence(case_id);

CREATE TABLE IF NOT EXISTS policy_clauses (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    document_id TEXT REFERENCES documents(id) ON DELETE SET NULL,
    source_filename TEXT NOT NULL DEFAULT '',
    clause_ref TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL,
    page INTEGER,
    kind TEXT NOT NULL DEFAULT 'coverage',
    relevance TEXT NOT NULL DEFAULT '',
    uncertainty TEXT NOT NULL DEFAULT '',
    supports_claim TEXT NOT NULL DEFAULT 'uncertain',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_policy_clauses_case_id ON policy_clauses(case_id);

CREATE TABLE IF NOT EXISTS case_questions (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    question_key TEXT NOT NULL DEFAULT '',
    question TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    answer TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_case_questions_case_id ON case_questions(case_id);

CREATE TABLE IF NOT EXISTS contradictions (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    topic TEXT NOT NULL,
    description TEXT NOT NULL,
    source_a TEXT NOT NULL,
    value_a TEXT NOT NULL,
    source_b TEXT NOT NULL,
    value_b TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    chosen_value TEXT,
    resolution_note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_contradictions_case_id ON contradictions(case_id);

CREATE TABLE IF NOT EXISTS plan_versions (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    trigger_event TEXT NOT NULL DEFAULT 'initial',
    reason_for_change TEXT NOT NULL DEFAULT '',
    plan_data JSONB NOT NULL,
    diff_summary JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_plan_versions_case_id ON plan_versions(case_id);

CREATE TABLE IF NOT EXISTS agent_runs (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    trigger_event TEXT NOT NULL DEFAULT 'manual_run',
    status TEXT NOT NULL DEFAULT 'queued',
    mode TEXT NOT NULL DEFAULT 'live',
    tool_calls_count INTEGER NOT NULL DEFAULT 0,
    tokens_used INTEGER NOT NULL DEFAULT 0,
    tools_executed JSONB NOT NULL DEFAULT '[]'::jsonb,
    summary TEXT NOT NULL DEFAULT '',
    error TEXT,
    finished_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_agent_runs_case_id ON agent_runs(case_id);

CREATE TABLE IF NOT EXISTS agent_tasks (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    run_id TEXT REFERENCES agent_runs(id) ON DELETE SET NULL,
    tool TEXT NOT NULL,
    permission_tier TEXT NOT NULL DEFAULT 'READ_ONLY',
    rationale TEXT NOT NULL DEFAULT '',
    input_summary JSONB,
    output_summary JSONB,
    status TEXT NOT NULL DEFAULT 'pending',
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_agent_tasks_case_id ON agent_tasks(case_id);

CREATE TABLE IF NOT EXISTS actions (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL DEFAULT '',
    permission_tier TEXT NOT NULL DEFAULT 'PREPARATORY',
    recipient TEXT NOT NULL DEFAULT '',
    channel TEXT NOT NULL DEFAULT 'guided_manual',
    payload_json JSONB,
    payload_hash TEXT,
    idempotency_key TEXT UNIQUE,
    attachment_versions JSONB NOT NULL DEFAULT '[]'::jsonb,
    approval_status TEXT NOT NULL DEFAULT 'draft',
    execution_status TEXT NOT NULL DEFAULT 'not_executed',
    executed_at TIMESTAMPTZ,
    provider_ref TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_actions_case_id ON actions(case_id);

CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    action_id TEXT NOT NULL REFERENCES actions(id) ON DELETE CASCADE,
    payload_hash TEXT NOT NULL,
    attachment_versions JSONB NOT NULL DEFAULT '[]'::jsonb,
    idempotency_key TEXT UNIQUE NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    expires_at TIMESTAMPTZ NOT NULL,
    decided_at TIMESTAMPTZ,
    decision_note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_approvals_case_id ON approvals(case_id);
CREATE INDEX IF NOT EXISTS idx_approvals_user_id ON approvals(user_id);

CREATE TABLE IF NOT EXISTS complaint_submissions (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    action_id TEXT REFERENCES actions(id) ON DELETE SET NULL,
    channel TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'guided_manual',
    recipient TEXT NOT NULL DEFAULT '',
    reference_number TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'submitted',
    notes TEXT NOT NULL DEFAULT '',
    submitted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_submissions_case_id ON complaint_submissions(case_id);

CREATE TABLE IF NOT EXISTS complaint_responses (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    sender TEXT NOT NULL,
    channel TEXT NOT NULL DEFAULT 'email',
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    raw_text TEXT NOT NULL,
    sentiment TEXT NOT NULL DEFAULT 'neutral',
    outcome_detected TEXT NOT NULL DEFAULT 'unclear',
    analysis_json JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_responses_case_id ON complaint_responses(case_id);

CREATE TABLE IF NOT EXISTS followup_jobs (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    title TEXT NOT NULL,
    scheduled_for TIMESTAMPTZ NOT NULL,
    timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
    deadline_kind TEXT NOT NULL DEFAULT 'user_configured_reminder',
    status TEXT NOT NULL DEFAULT 'scheduled',
    retry_count INTEGER NOT NULL DEFAULT 0,
    max_retries INTEGER NOT NULL DEFAULT 3,
    idempotency_key TEXT UNIQUE NOT NULL,
    last_error TEXT,
    next_retry_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_followup_jobs_due ON followup_jobs(status, scheduled_for);

CREATE TABLE IF NOT EXISTS notifications (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    case_id TEXT REFERENCES cases(id) ON DELETE CASCADE,
    kind TEXT NOT NULL DEFAULT 'reminder',
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    read BOOLEAN NOT NULL DEFAULT FALSE,
    data JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_notifications_user_id ON notifications(user_id);

CREATE TABLE IF NOT EXISTS readiness_scores (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    overall INTEGER NOT NULL,
    components JSONB NOT NULL,
    recommendations JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_readiness_case_id ON readiness_scores(case_id);

CREATE TABLE IF NOT EXISTS audit_logs (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    message TEXT NOT NULL,
    data JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_audit_logs_case_id ON audit_logs(case_id);

-- ============================================================
-- ROW-LEVEL SECURITY (RLS) POLICIES FOR SUPABASE
-- ============================================================
ALTER TABLE profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE cases ENABLE ROW LEVEL SECURITY;
ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE evidence ENABLE ROW LEVEL SECURITY;
ALTER TABLE policy_clauses ENABLE ROW LEVEL SECURITY;
ALTER TABLE case_questions ENABLE ROW LEVEL SECURITY;
ALTER TABLE contradictions ENABLE ROW LEVEL SECURITY;
ALTER TABLE plan_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE actions ENABLE ROW LEVEL SECURITY;
ALTER TABLE approvals ENABLE ROW LEVEL SECURITY;
ALTER TABLE complaint_submissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE complaint_responses ENABLE ROW LEVEL SECURITY;
ALTER TABLE followup_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE notifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE readiness_scores ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY;

CREATE POLICY profiles_own ON profiles FOR ALL USING (auth.uid()::text = id);
CREATE POLICY cases_own ON cases FOR ALL USING (auth.uid()::text = user_id);
CREATE POLICY approvals_own ON approvals FOR ALL USING (auth.uid()::text = user_id);
CREATE POLICY followup_jobs_own ON followup_jobs FOR ALL USING (auth.uid()::text = user_id);
CREATE POLICY notifications_own ON notifications FOR ALL USING (auth.uid()::text = user_id);
CREATE POLICY agent_runs_own ON agent_runs FOR ALL USING (auth.uid()::text = user_id);

-- Child tables inherit ownership from cases.user_id
CREATE POLICY documents_own ON documents FOR ALL USING (EXISTS (SELECT 1 FROM cases c WHERE c.id = documents.case_id AND c.user_id = auth.uid()::text));
CREATE POLICY evidence_own ON evidence FOR ALL USING (EXISTS (SELECT 1 FROM cases c WHERE c.id = evidence.case_id AND c.user_id = auth.uid()::text));
CREATE POLICY policy_clauses_own ON policy_clauses FOR ALL USING (EXISTS (SELECT 1 FROM cases c WHERE c.id = policy_clauses.case_id AND c.user_id = auth.uid()::text));
CREATE POLICY case_questions_own ON case_questions FOR ALL USING (EXISTS (SELECT 1 FROM cases c WHERE c.id = case_questions.case_id AND c.user_id = auth.uid()::text));
CREATE POLICY contradictions_own ON contradictions FOR ALL USING (EXISTS (SELECT 1 FROM cases c WHERE c.id = contradictions.case_id AND c.user_id = auth.uid()::text));
CREATE POLICY plan_versions_own ON plan_versions FOR ALL USING (EXISTS (SELECT 1 FROM cases c WHERE c.id = plan_versions.case_id AND c.user_id = auth.uid()::text));
CREATE POLICY agent_tasks_own ON agent_tasks FOR ALL USING (EXISTS (SELECT 1 FROM cases c WHERE c.id = agent_tasks.case_id AND c.user_id = auth.uid()::text));
CREATE POLICY actions_own ON actions FOR ALL USING (EXISTS (SELECT 1 FROM cases c WHERE c.id = actions.case_id AND c.user_id = auth.uid()::text));
CREATE POLICY submissions_own ON complaint_submissions FOR ALL USING (EXISTS (SELECT 1 FROM cases c WHERE c.id = complaint_submissions.case_id AND c.user_id = auth.uid()::text));
CREATE POLICY responses_own ON complaint_responses FOR ALL USING (EXISTS (SELECT 1 FROM cases c WHERE c.id = complaint_responses.case_id AND c.user_id = auth.uid()::text));
CREATE POLICY readiness_own ON readiness_scores FOR ALL USING (EXISTS (SELECT 1 FROM cases c WHERE c.id = readiness_scores.case_id AND c.user_id = auth.uid()::text));
CREATE POLICY audit_logs_own ON audit_logs FOR ALL USING (EXISTS (SELECT 1 FROM cases c WHERE c.id = audit_logs.case_id AND c.user_id = auth.uid()::text));
