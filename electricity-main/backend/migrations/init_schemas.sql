-- VidyutPravah (PS-03) Shared PostgreSQL / Supabase Schema Initialization
-- Mounted automatically by local docker-compose into /docker-entrypoint-initdb.d/
-- Also safe to run once as database administrator on Supabase SQL Editor.

CREATE SCHEMA IF NOT EXISTS raw;   -- Owner: Main (immutable CSV staging & provenance)
CREATE SCHEMA IF NOT EXISTS core;  -- Owner: Main (canonical operational data)
CREATE SCHEMA IF NOT EXISTS ai;    -- Owner: Agent service (agent_runs, predictions, risks)
CREATE SCHEMA IF NOT EXISTS rag;   -- Owner: RAG service (documents, chunks, embeddings)
CREATE SCHEMA IF NOT EXISTS demo;  -- Owner: Main (isolated F-12 scenario & 25 test fixtures)

-- Enable pgvector if available (used by electricity-rag when running on PostgreSQL)
CREATE EXTENSION IF NOT EXISTS vector;

-- ---------------------------------------------------------------------------
-- Least-privilege service role template (UNCOMMENT and set strong passwords
-- in Supabase / production; never share admin password or service-role key).
-- ---------------------------------------------------------------------------
-- CREATE ROLE vidyut_main_rw  LOGIN PASSWORD '<strong-secret-main>';
-- CREATE ROLE vidyut_agent_rw LOGIN PASSWORD '<strong-secret-agent>';
-- CREATE ROLE vidyut_rag_rw   LOGIN PASSWORD '<strong-secret-rag>';
--
-- GRANT USAGE, CREATE ON SCHEMA raw, core, demo TO vidyut_main_rw;
-- GRANT USAGE, CREATE ON SCHEMA ai TO vidyut_agent_rw;
-- GRANT USAGE, CREATE ON SCHEMA rag TO vidyut_rag_rw;
--
-- Agents read core data via Main internal REST APIs — NOT direct SQL grants.
-- RAG keeps document store private behind RAG REST API.
