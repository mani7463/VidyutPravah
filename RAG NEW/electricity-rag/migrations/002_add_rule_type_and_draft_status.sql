-- Migration 002: Add draft_status and rule_type columns for [R]/[P] traceability.
-- Safe to run repeatedly on existing PostgreSQL + pgvector installations.

ALTER TABLE rag.documents
    ADD COLUMN IF NOT EXISTS draft_status VARCHAR(32) NOT NULL DEFAULT 'unspecified';

CREATE INDEX IF NOT EXISTS ix_rag_documents_draft_status
    ON rag.documents (draft_status);

ALTER TABLE rag.document_chunks
    ADD COLUMN IF NOT EXISTS draft_status VARCHAR(32) NOT NULL DEFAULT 'unspecified';

ALTER TABLE rag.document_chunks
    ADD COLUMN IF NOT EXISTS rule_type VARCHAR(48) NOT NULL DEFAULT 'unspecified';

CREATE INDEX IF NOT EXISTS ix_rag_chunks_rule_type
    ON rag.document_chunks (rule_type);
