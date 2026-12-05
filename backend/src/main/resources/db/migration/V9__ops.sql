-- M9 production operations schema: cost accounting + budget + audit log.
-- Repeatable execution: every statement is guarded with IF NOT EXISTS.
-- No seed data is inserted by this migration.
-- Hierarchy: cost_records / budgets / audit_logs are standalone ledgers
-- (project_id / entity_id 为弱引用，不建外键：project 可能先于台账被清理，台账须可独立留存)。
-- cost_records.kind 取值见 OpsService.KIND_*（ESTIMATED / ACTUAL / RETRY / FAILED）；
-- 库内为 TEXT，不建枚举类型，不加 CHECK（便于后续追加 kind 而不做 DDL）。
-- 金额一律以「分」为整数存储（amount_cents / limit_cents），不存浮点，避免对账误差。
-- 本迁移不含任何密钥、口令或账单凭据；不接真实账单。

CREATE TABLE IF NOT EXISTS cost_records (
    id            UUID        NOT NULL DEFAULT gen_random_uuid(),
    project_id    UUID,
    kind          TEXT        NOT NULL,
    amount_cents  INT         NOT NULL,
    currency      TEXT        NOT NULL DEFAULT 'CNY',
    task_ref      TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT cost_records_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS cost_records_project_id_idx ON cost_records (project_id);
CREATE INDEX IF NOT EXISTS cost_records_kind_idx ON cost_records (kind);
CREATE INDEX IF NOT EXISTS cost_records_project_kind_idx ON cost_records (project_id, kind);

CREATE TABLE IF NOT EXISTS budgets (
    id           UUID        NOT NULL DEFAULT gen_random_uuid(),
    project_id   UUID,
    limit_cents  INT         NOT NULL,
    currency     TEXT        NOT NULL DEFAULT 'CNY',
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT budgets_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS budgets_project_id_idx ON budgets (project_id);

CREATE TABLE IF NOT EXISTS audit_logs (
    id           UUID        NOT NULL DEFAULT gen_random_uuid(),
    entity_type  TEXT        NOT NULL,
    entity_id    UUID,
    action       TEXT        NOT NULL,
    detail       JSONB,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT audit_logs_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS audit_logs_entity_type_idx ON audit_logs (entity_type);
CREATE INDEX IF NOT EXISTS audit_logs_entity_id_idx ON audit_logs (entity_id);
