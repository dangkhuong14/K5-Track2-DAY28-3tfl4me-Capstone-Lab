CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA crm;
CREATE SCHEMA erp;
CREATE SCHEMA serving;
CREATE TABLE crm.accounts (
    id text PRIMARY KEY,
    display_name text NOT NULL,
    region text NOT NULL,
    segment text NOT NULL CHECK (segment IN ('sme', 'mid', 'enterprise')),
    status text NOT NULL CHECK (status IN ('active', 'paused', 'pending')),
    credit_vnd bigint NOT NULL CHECK (credit_vnd >= 0),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE erp.orders (
    id text PRIMARY KEY,
    account_id text NOT NULL REFERENCES crm.accounts(id),
    amount_vnd bigint NOT NULL CHECK (amount_vnd >= 0),
    status text NOT NULL CHECK (status IN ('draft', 'confirmed', 'paid')),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE erp.credit_requests (
    id text PRIMARY KEY,
    account_id text NOT NULL REFERENCES crm.accounts(id),
    requested_vnd bigint NOT NULL CHECK (requested_vnd > 0),
    reason text NOT NULL,
    status text NOT NULL CHECK (status IN ('submitted', 'approved', 'rejected')),
    idempotency_key text NOT NULL UNIQUE,
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE serving.account_features (
    account_id text PRIMARY KEY,
    credit_vnd bigint NOT NULL,
    confirmed_orders bigint NOT NULL,
    confirmed_total_vnd bigint NOT NULL,
    open_requests bigint NOT NULL,
    gold_version bigint NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE crm.accounts REPLICA IDENTITY FULL;
ALTER TABLE erp.orders REPLICA IDENTITY FULL;
ALTER TABLE erp.credit_requests REPLICA IDENTITY FULL;
CREATE PUBLICATION day28_publication FOR TABLE crm.accounts, erp.orders, erp.credit_requests;
GRANT USAGE ON SCHEMA crm, erp TO cdc;
GRANT SELECT ON ALL TABLES IN SCHEMA crm, erp TO cdc;
GRANT USAGE ON SCHEMA serving TO ingest;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA serving TO ingest;
ALTER DEFAULT PRIVILEGES IN SCHEMA serving GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO ingest;
GRANT USAGE ON SCHEMA crm, erp, serving TO agent_app;
GRANT SELECT ON ALL TABLES IN SCHEMA crm, erp, serving TO agent_app;
GRANT INSERT ON erp.credit_requests TO agent_app;
