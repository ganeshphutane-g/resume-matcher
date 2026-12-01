-- Every table has org_id: each row belongs to exactly one customer company.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS orgs (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name          text NOT NULL,
  api_key_hash  text NOT NULL UNIQUE,
  created_at    timestamptz NOT NULL DEFAULT now()
);

-- One uploaded file. The status column is the import queue:
-- queued -> processing -> ready | duplicate | not_resume | needs_ocr | blocked | failed
CREATE TABLE IF NOT EXISTS resumes (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id            uuid NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  batch             text NOT NULL,
  name_encrypted    bytea NOT NULL,           -- original file name (often contains the person's name)
  file_type         text NOT NULL,            -- pdf | docx
  file_size         int  NOT NULL,
  file_hash         text NOT NULL,            -- fingerprint of the bytes: exact copies
  text_hash         text,                     -- fingerprint of the text: same CV in another format
  status            text NOT NULL DEFAULT 'queued',
  error             text,
  attempts          int  NOT NULL DEFAULT 0,
  next_try_at       timestamptz NOT NULL DEFAULT now(),
  locked_at         timestamptz,
  contact_encrypted bytea,                    -- name, email, phone, links
  email_hash        text,                     -- fingerprint of the email, to find a person for deletion
  text_redacted     text,                     -- the only text the AI ever sees
  profile           jsonb,
  embedding         vector(768),
  total_years       real,
  location          text,
  company_types     text[] NOT NULL DEFAULT '{}',
  tokens_in         int NOT NULL DEFAULT 0,
  tokens_out        int NOT NULL DEFAULT 0,
  created_at        timestamptz NOT NULL DEFAULT clock_timestamp(),
  processed_at      timestamptz
);
CREATE INDEX IF NOT EXISTS resumes_queue ON resumes (status, next_try_at);
CREATE INDEX IF NOT EXISTS resumes_org ON resumes (org_id, status);
CREATE INDEX IF NOT EXISTS resumes_hashes ON resumes (org_id, file_hash);
-- The database itself refuses two ready resumes with the same text (two workers racing on a PDF and a DOCX).
CREATE UNIQUE INDEX IF NOT EXISTS resumes_one_ready_per_text ON resumes (org_id, text_hash) WHERE status = 'ready';

CREATE TABLE IF NOT EXISTS roles (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id            uuid NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  title             text NOT NULL,
  jd_text           text NOT NULL,
  criteria          jsonb NOT NULL,
  criteria_version  int NOT NULL DEFAULT 1,
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS runs (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id         uuid NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  role_id        uuid NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
  criteria       jsonb NOT NULL,              -- copy of the criteria used, so old runs stay explainable
  criteria_hash  text NOT NULL,
  top_x          int NOT NULL,
  top_y          int NOT NULL,
  batch          text,
  in_scope       int NOT NULL DEFAULT 0,
  status         text NOT NULL DEFAULT 'running',
  embed_tokens   int NOT NULL DEFAULT 0,
  created_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  finished_at    timestamptz
);

-- One candidate in one search. The status column is the scoring queue: queued -> processing -> done | failed
CREATE TABLE IF NOT EXISTS results (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id         uuid NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  run_id         uuid NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  resume_id      uuid NOT NULL REFERENCES resumes(id) ON DELETE CASCADE,
  criteria_hash  text NOT NULL,
  similarity     real NOT NULL,
  seq            int NOT NULL DEFAULT 1,        -- position in this search: #1 candidates of every search go first
  is_new         boolean NOT NULL DEFAULT false,
  status         text NOT NULL DEFAULT 'queued',
  error          text,
  attempts       int NOT NULL DEFAULT 0,
  next_try_at    timestamptz NOT NULL DEFAULT now(),
  locked_at      timestamptz,
  evidence       jsonb,                       -- per criterion: score 0-2, quote, reason
  score          real,
  from_cache     boolean NOT NULL DEFAULT false,
  tokens_in      int NOT NULL DEFAULT 0,
  tokens_out     int NOT NULL DEFAULT 0,
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (run_id, resume_id)
);
CREATE INDEX IF NOT EXISTS results_queue ON results (status, next_try_at);
CREATE INDEX IF NOT EXISTS results_cache ON results (org_id, resume_id, criteria_hash);
CREATE INDEX IF NOT EXISTS results_org ON results (org_id, status);

CREATE TABLE IF NOT EXISTS overrides (
  org_id     uuid NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  role_id    uuid NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
  resume_id  uuid NOT NULL REFERENCES resumes(id) ON DELETE CASCADE,
  criterion  text NOT NULL,
  score      int NOT NULL CHECK (score BETWEEN 0 AND 2),
  note       text,
  actor      text,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (role_id, resume_id, criterion)
);

CREATE TABLE IF NOT EXISTS shortlist (
  org_id     uuid NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  role_id    uuid NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
  resume_id  uuid NOT NULL REFERENCES resumes(id) ON DELETE CASCADE,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (role_id, resume_id)
);

CREATE TABLE IF NOT EXISTS share_links (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id      uuid NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  role_id     uuid NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
  run_id      uuid NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  token_hash  text NOT NULL UNIQUE,           -- only a fingerprint of the link is stored
  expires_at  timestamptz NOT NULL,
  revoked     boolean NOT NULL DEFAULT false,
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS audit_log (
  id       bigserial PRIMARY KEY,
  org_id   uuid NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  actor    text NOT NULL,
  action   text NOT NULL,
  target   text,
  details  jsonb NOT NULL DEFAULT '{}',
  at       timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS audit_org ON audit_log (org_id, at DESC);

-- Fingerprints of erased people's emails, so a later re-import does not bring them back.
CREATE TABLE IF NOT EXISTS erased (
  org_id      uuid NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  email_hash  text NOT NULL,
  at          timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (org_id, email_hash)
);

-- AI calls and tokens per org per day: the daily limit and the cost report.
CREATE TABLE IF NOT EXISTS usage (
  org_id      uuid NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  day         date NOT NULL DEFAULT current_date,
  calls       int NOT NULL DEFAULT 0,
  tokens_in   bigint NOT NULL DEFAULT 0,
  tokens_out  bigint NOT NULL DEFAULT 0,
  PRIMARY KEY (org_id, day)
);
