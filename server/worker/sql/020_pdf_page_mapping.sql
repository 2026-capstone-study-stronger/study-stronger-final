-- Additive. Run once as migration administrator, on the approved test DB only.
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';

CREATE TABLE public.pdf_mapping_jobs (
    owner_id uuid NOT NULL,
    file_id uuid NOT NULL,
    sha256 char(64) NOT NULL CHECK (sha256 ~ '^[a-f0-9]{64}$'),
    algorithm_version text NOT NULL,
    status text NOT NULL DEFAULT 'QUEUED' CHECK (status IN ('QUEUED','RUNNING','READY','FAILED')),
    lease_token uuid,
    lease_until timestamptz,
    attempts integer NOT NULL DEFAULT 0,
    result jsonb,
    error_code text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (owner_id, file_id, sha256, algorithm_version),
    FOREIGN KEY (owner_id, file_id) REFERENCES public.file_assets(owner_id, id) ON DELETE CASCADE,
    CHECK ((status='RUNNING')=(lease_token IS NOT NULL) AND (status='RUNNING')=(lease_until IS NOT NULL)),
    CHECK ((status='READY')=(result IS NOT NULL)),
    CHECK ((status='FAILED')=(error_code IS NOT NULL))
);
CREATE INDEX ix_pdf_mapping_queue ON public.pdf_mapping_jobs(algorithm_version, created_at)
    WHERE status IN ('QUEUED','RUNNING');

-- Anchors belong to the immutable asset, not to any one version of the analyzer.
CREATE TABLE public.pdf_mapping_anchors (
    owner_id uuid NOT NULL,
    file_id uuid NOT NULL,
    pdf_page integer NOT NULL CHECK (pdf_page >= 1),
    book_pages integer[] NOT NULL CHECK (cardinality(book_pages) <= 2 AND
        0 < ALL(book_pages) AND 10000 > ALL(book_pages) AND array_position(book_pages,NULL) IS NULL),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (owner_id, file_id, pdf_page),
    FOREIGN KEY (owner_id, file_id) REFERENCES public.file_assets(owner_id, id) ON DELETE CASCADE
);
ALTER TABLE public.pdf_mapping_jobs OWNER TO study_rpg_owner;
ALTER TABLE public.pdf_mapping_anchors OWNER TO study_rpg_owner;
GRANT SELECT, INSERT, UPDATE(status, lease_token, lease_until, attempts, result, error_code, updated_at)
    ON public.pdf_mapping_jobs TO study_rpg_app;
GRANT SELECT, INSERT, DELETE, UPDATE(book_pages, updated_at)
    ON public.pdf_mapping_anchors TO study_rpg_app;
COMMIT;
