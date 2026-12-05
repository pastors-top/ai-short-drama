CREATE TABLE platform_accounts (
    id uuid PRIMARY KEY,
    username varchar(64) NOT NULL UNIQUE,
    display_name varchar(80) NOT NULL,
    password_hash text NOT NULL,
    role varchar(16) NOT NULL CHECK (role IN ('ADMIN','MEMBER')),
    enabled boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    last_login_at timestamptz
);
CREATE TABLE platform_sessions (
    digest varchar(64) PRIMARY KEY,
    account_id uuid NOT NULL REFERENCES platform_accounts(id),
    csrf_token varchar(64) NOT NULL,
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX platform_sessions_account ON platform_sessions(account_id);
CREATE TABLE platform_api_tokens (
    id uuid PRIMARY KEY,
    account_id uuid NOT NULL REFERENCES platform_accounts(id),
    name varchar(80) NOT NULL,
    prefix varchar(20) NOT NULL,
    digest varchar(64) NOT NULL UNIQUE,
    scope varchar(8) NOT NULL CHECK (scope IN ('READ','WRITE')),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    last_used_at timestamptz,
    revoked_at timestamptz
);
CREATE INDEX platform_api_tokens_account ON platform_api_tokens(account_id);
