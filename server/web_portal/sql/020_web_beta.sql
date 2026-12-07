-- Invite-only accounts for the test web application. Apply as the schema administrator.
BEGIN;
SET LOCAL search_path = pg_catalog, public;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';

CREATE TABLE public.web_beta_credentials (
  username text PRIMARY KEY CHECK (username ~ '^[a-z0-9][a-z0-9_-]{2,31}$'),
  user_id uuid NOT NULL UNIQUE REFERENCES public.users(id) ON DELETE RESTRICT,
  password_hash text NOT NULL CHECK (password_hash LIKE '$argon2id$%'),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE public.web_beta_invites (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code_hash text NOT NULL UNIQUE CHECK (code_hash ~ '^[0-9a-f]{64}$'),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  expires_at timestamptz NOT NULL CHECK (expires_at > created_at),
  redeemed_at timestamptz,
  redeemed_by uuid UNIQUE REFERENCES public.web_beta_credentials(user_id) ON DELETE RESTRICT
    DEFERRABLE INITIALLY DEFERRED,
  revoked_at timestamptz,
  CHECK ((redeemed_by IS NULL) = (redeemed_at IS NULL)),
  CHECK (redeemed_at IS NULL OR revoked_at IS NULL)
);

ALTER TABLE public.web_beta_credentials OWNER TO study_rpg_owner;
ALTER TABLE public.web_beta_invites OWNER TO study_rpg_owner;
REVOKE ALL ON public.web_beta_credentials, public.web_beta_invites FROM PUBLIC, study_rpg_app;
GRANT SELECT ON public.web_beta_credentials, public.web_beta_invites TO study_rpg_app;
GRANT INSERT (username, user_id, password_hash), UPDATE (password_hash)
  ON public.web_beta_credentials TO study_rpg_app;
GRANT UPDATE (redeemed_at, redeemed_by) ON public.web_beta_invites TO study_rpg_app;
COMMIT;
