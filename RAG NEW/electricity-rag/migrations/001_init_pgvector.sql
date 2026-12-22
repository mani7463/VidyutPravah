-- Idempotent PostgreSQL + pgvector migration for electricity-rag
-- Creates isolated `rag` schema so operational tables are untouched.

CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS rag;

CREATE TABLE IF NOT EXISTS rag.documents (
    document_id VARCHAR(64) PRIMARY KEY,
    document_name VARCHAR(255) NOT NULL,
    relative_path VARCHAR(512) NOT NULL UNIQUE,
    file_hash VARCHAR(64) NOT NULL,
    category VARCHAR(64) NOT NULL,
    file_type VARCHAR(16) NOT NULL,
    version VARCHAR(32) NOT NULL DEFAULT '1.0',
    effective_date VARCHAR(32),
    verification_status VARCHAR(32) NOT NULL DEFAULT 'synthetic_demo',
    draft_status VARCHAR(32) NOT NULL DEFAULT 'unspecified',
    asset_types JSON NOT NULL DEFAULT '[]'::json,
    page_count INTEGER NOT NULL DEFAULT 0,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    extra_metadata JSON NOT NULL DEFAULT '{}'::json,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_rag_documents_name ON rag.documents (document_name);
CREATE INDEX IF NOT EXISTS ix_rag_documents_hash ON rag.documents (file_hash);
CREATE INDEX IF NOT EXISTS ix_rag_documents_category ON rag.documents (category);
CREATE INDEX IF NOT EXISTS ix_rag_documents_status ON rag.documents (verification_status);
CREATE INDEX IF NOT EXISTS ix_rag_documents_category_active ON rag.documents (category, is_active);

CREATE TABLE IF NOT EXISTS rag.document_chunks (
    chunk_id VARCHAR(96) PRIMARY KEY,
    document_id VARCHAR(64) NOT NULL REFERENCES rag.documents (document_id) ON DELETE CASCADE,
    document_name VARCHAR(255) NOT NULL,
    category VARCHAR(64) NOT NULL,
    section VARCHAR(255) NOT NULL DEFAULT 'General',
    page_number INTEGER,
    chunk_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    token_estimate INTEGER NOT NULL DEFAULT 0,
    version VARCHAR(32) NOT NULL DEFAULT '1.0',
    effective_date VARCHAR(32),
    verification_status VARCHAR(32) NOT NULL DEFAULT 'synthetic_demo',
    draft_status VARCHAR(32) NOT NULL DEFAULT 'unspecified',
    rule_type VARCHAR(48) NOT NULL DEFAULT 'unspecified',
    asset_types JSON NOT NULL DEFAULT '[]'::json,
    embedding VECTOR(384) NOT NULL,
    extra_metadata JSON NOT NULL DEFAULT '{}'::json,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_rag_chunks_document_id ON rag.document_chunks (document_id);
CREATE INDEX IF NOT EXISTS ix_rag_chunks_category ON rag.document_chunks (category);
CREATE INDEX IF NOT EXISTS ix_rag_chunks_status ON rag.document_chunks (verification_status);
CREATE INDEX IF NOT EXISTS ix_rag_chunks_rule_type ON rag.document_chunks (rule_type);
CREATE INDEX IF NOT EXISTS ix_rag_chunks_cat_status ON rag.document_chunks (category, verification_status);
CREATE INDEX IF NOT EXISTS ix_rag_chunks_doc_page ON rag.document_chunks (document_id, page_number);

-- HNSW cosine similarity index (requires pgvector >= 0.5)
CREATE INDEX IF NOT EXISTS ix_rag_chunks_embedding_hnsw
    ON rag.document_chunks
    USING hnsw (embedding vector_cosine_ops);
