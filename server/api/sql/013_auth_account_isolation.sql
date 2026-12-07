-- 013: after 012. Apply once with the schema migration administrator, never at API startup.
-- Existing UUIDs, private data, DEV/archive users, role/status semantics are preserved.
BEGIN;
SET LOCAL search_path = pg_catalog, public;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';
DO $guard$
BEGIN
  IF to_regclass('question_mapping.qm_server_outbox') IS NULL THEN
    RAISE EXCEPTION 'MISSING_012: apply the server migrations through 012 first';
  END IF;
  IF to_regclass('public.auth_sessions') IS NOT NULL THEN
    RAISE EXCEPTION 'ALREADY_APPLIED: inspect migration state; do not rerun 013';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='study_rpg_owner' AND NOT rolcanlogin AND NOT rolsuper)
     OR NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='study_rpg_app' AND NOT rolsuper
                    AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolbypassrls) THEN
    RAISE EXCEPTION 'UNEXPECTED_DATABASE_ROLES';
  END IF;
END $guard$;

ALTER TABLE public.users
  ADD COLUMN account_type varchar(16) NOT NULL DEFAULT 'LEGACY'
    CHECK(account_type IN ('LEGACY','MEMBER','GUEST')),
  ADD COLUMN signup_completed_at timestamptz,
  ADD COLUMN guest_expires_at timestamptz,
  ADD CONSTRAINT ck_users_guest_expiry CHECK((account_type='GUEST')=(guest_expires_at IS NOT NULL)),
  ADD CONSTRAINT ck_users_member_signup CHECK(account_type<>'MEMBER' OR signup_completed_at IS NOT NULL),
  ADD CONSTRAINT ck_users_guest_role CHECK(account_type<>'GUEST' OR role='LEARNER');
-- Only already-active provider-linked accounts count as previously completed members.
UPDATE public.users u SET account_type='MEMBER',signup_completed_at=u.created_at
WHERE u.status='ACTIVE' AND EXISTS(SELECT 1 FROM public.auth_identities i WHERE i.user_id=u.id);
CREATE INDEX ix_users_guest_expiry ON public.users(guest_expires_at) WHERE account_type='GUEST';

CREATE TABLE public.auth_sessions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  access_token_hash char(64) NOT NULL UNIQUE CHECK(access_token_hash ~ '^[0-9a-f]{64}$'),
  access_expires_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL,
  revoked_at timestamptz,
  revoke_reason varchar(32),
  rotated_at timestamptz,
  UNIQUE(user_id,id),
  CHECK(access_expires_at<=expires_at AND expires_at>created_at),
  CHECK((revoked_at IS NULL)=(revoke_reason IS NULL))
);
CREATE INDEX ix_auth_sessions_user ON public.auth_sessions(user_id,expires_at);
CREATE TABLE public.auth_refresh_tokens (
  token_hash char(64) PRIMARY KEY CHECK(token_hash ~ '^[0-9a-f]{64}$'),
  session_id uuid NOT NULL REFERENCES public.auth_sessions(id) ON DELETE RESTRICT,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  expires_at timestamptz NOT NULL,
  used_at timestamptz
);
CREATE INDEX ix_auth_refresh_session ON public.auth_refresh_tokens(session_id);
CREATE UNIQUE INDEX uq_auth_refresh_current ON public.auth_refresh_tokens(session_id) WHERE used_at IS NULL;

CREATE TABLE public.auth_login_attempts (
  token_hash char(64) PRIMARY KEY CHECK(token_hash ~ '^[0-9a-f]{64}$'),
  provider varchar(24) NOT NULL CHECK(provider IN ('GOOGLE','KAKAO')),
  nonce varchar(128) NOT NULL,
  guest_user_id uuid,
  guest_session_id uuid,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  expires_at timestamptz NOT NULL,
  used_at timestamptz,
  FOREIGN KEY(guest_user_id,guest_session_id) REFERENCES public.auth_sessions(user_id,id),
  CHECK((guest_user_id IS NULL)=(guest_session_id IS NULL))
);
CREATE INDEX ix_auth_attempt_expiry ON public.auth_login_attempts(expires_at);
CREATE TABLE public.auth_registration_tickets (
  token_hash char(64) PRIMARY KEY CHECK(token_hash ~ '^[0-9a-f]{64}$'),
  provider varchar(24) NOT NULL CHECK(provider IN ('GOOGLE','KAKAO')),
  provider_subject varchar(256) NOT NULL CHECK(length(btrim(provider_subject))>0),
  guest_user_id uuid,
  guest_session_id uuid,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  expires_at timestamptz NOT NULL,
  used_at timestamptz,
  FOREIGN KEY(guest_user_id,guest_session_id) REFERENCES public.auth_sessions(user_id,id),
  CHECK((guest_user_id IS NULL)=(guest_session_id IS NULL))
);
CREATE INDEX ix_auth_ticket_expiry ON public.auth_registration_tickets(expires_at);
CREATE TABLE public.auth_usage_counters (
  bucket_key text NOT NULL CHECK(length(bucket_key)<=256),
  window_start timestamptz NOT NULL,
  used bigint NOT NULL CHECK(used>0),
  PRIMARY KEY(bucket_key,window_start)
);
COMMENT ON TABLE public.auth_sessions IS 'Opaque service tokens: SHA-256 digests only, immediate server-side revocation.';
COMMENT ON TABLE public.auth_registration_tickets IS 'One-use verified provider identity; optional exact guest-session binding.';
COMMENT ON COLUMN public.users.account_type IS 'Server-managed account kind. LEGACY data is never assigned to a new login.';
COMMENT ON TABLE public.auth_usage_counters IS 'Atomic UTC hour/day quotas shared by every API/worker process.';

DO $acl$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['auth_sessions','auth_refresh_tokens','auth_login_attempts',
                           'auth_registration_tickets','auth_usage_counters'] LOOP
    EXECUTE format('ALTER TABLE public.%I OWNER TO study_rpg_owner',t);
    EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC,study_rpg_app',t);
    EXECUTE format('GRANT SELECT ON TABLE public.%I TO study_rpg_app',t);
  END LOOP;
END $acl$;
GRANT INSERT(user_id,access_token_hash,access_expires_at,expires_at) ON public.auth_sessions TO study_rpg_app;
GRANT UPDATE(access_token_hash,access_expires_at,revoked_at,revoke_reason,rotated_at) ON public.auth_sessions TO study_rpg_app;
GRANT INSERT(token_hash,session_id,expires_at),UPDATE(used_at) ON public.auth_refresh_tokens TO study_rpg_app;
GRANT INSERT(token_hash,provider,nonce,guest_user_id,guest_session_id,expires_at),UPDATE(used_at)
  ON public.auth_login_attempts TO study_rpg_app;
GRANT INSERT(token_hash,provider,provider_subject,guest_user_id,guest_session_id,expires_at),UPDATE(used_at)
  ON public.auth_registration_tickets TO study_rpg_app;
GRANT INSERT(bucket_key,window_start,used),UPDATE(used) ON public.auth_usage_counters TO study_rpg_app;
-- role and age verification fields deliberately have no runtime write grant.
GRANT INSERT(id,nickname,status,timezone,account_type,signup_completed_at,guest_expires_at),
      UPDATE(nickname,status,timezone,account_type,signup_completed_at,guest_expires_at)
  ON public.users TO study_rpg_app;
GRANT INSERT(user_id,provider,provider_subject,verified_at,last_login_at),UPDATE(last_login_at)
  ON public.auth_identities TO study_rpg_app;
GRANT INSERT(user_id,purpose_code,notice_version,actor_type,status,verification_method,
             verification_reference,consented_at,verified_at) ON public.user_consents TO study_rpg_app;
COMMIT;
