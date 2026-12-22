# electricity-rag

Independent Retrieval-Augmented Generation (RAG) service for the **Smart Electricity Distribution, Demand Forecasting and Consumer Service Assistant** (TCS AI & Digital Generative AI Hackathon).

## Project Structure

```text
electricity-rag/
├── app/
│   ├── main.py                  # FastAPI entrypoint
│   ├── config.py                # Env-driven settings
│   ├── service.py               # Shared RAG orchestration service
│   ├── ingestion/
│   │   ├── document_loader.py   # Discovery, PDF/DOCX/TXT/MD extraction & CLI
│   │   ├── text_cleaner.py      # Unicode/Telugu-safe cleaner & injection scanner
│   │   ├── chunker.py           # Section-aware chunking with metadata
│   │   └── embedding_service.py # sentence_transformers / openai / local_tfidf
│   ├── retrieval/
│   │   ├── vector_search.py     # pgvector cosine search, CRUD & memory fallback
│   │   ├── retriever.py         # Retrieval, reranking & conflict detection
│   │   └── generator.py         # Context builder, grounding prompt & OpenAI LLM
│   ├── database/
│   │   ├── connection.py        # SQLAlchemy engine & pgvector init
│   │   └── models.py            # Isolated `rag.documents` & `rag.document_chunks`
│   ├── routes/
│   │   ├── ingest_routes.py     # Upload, ingest, list & delete endpoints
│   │   ├── query_routes.py      # Retrieve & grounded query endpoints
│   │   └── health.py            # Health endpoint
│   ├── schemas/
│   │   ├── query.py             # Request/response/ingestion/health schemas
│   │   └── citation.py          # Citation, chunk & document info schemas
│   └── guards/
│       └── document_approval.py # Approved vs demo tier & outdated-doc guards
├── documents/
│   ├── approved/                # Official utility-approved documents
│   └── demo/                    # Clearly labelled synthetic_demo documents
├── migrations/
│   └── 001_init_pgvector.sql    # Idempotent pgvector schema migration
├── tests/
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── .env.example
└── README.md
```

## Public API Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/rag/health` | Storage backend, embedding provider, OpenAI flag & corpus stats |
| `POST` | `/api/rag/documents/upload` | Upload & ingest PDF, DOCX, TXT, or Markdown (`tier`: `approved` or `demo`) |
| `POST` | `/api/rag/documents/ingest` | Scan `documents/approved/` and `documents/demo/` and ingest changes |
| `GET` | `/api/rag/documents` | List ingested documents with metadata & chunk counts |
| `DELETE` | `/api/rag/documents/{document_id}` | Delete a document and its chunks (optional `?delete_file=true`) |
| `POST` | `/api/rag/retrieve` | Retrieve relevant chunks & citations without calling OpenAI |
| `POST` | `/api/rag/query` | Full RAG query (`response_mode`: `"answer"` or `"retrieve"`) |

## Quick Start

```powershell
cd electricity-rag

# Local Swagger testing (memory + local_tfidf pre-configured in .env)
python -m app.main
# Open http://localhost:8001/docs
```

### Production PostgreSQL + `pgvector`

```powershell
docker compose up -d
# Update .env:
#   RAG_STORAGE_BACKEND=pgvector
#   EMBEDDING_PROVIDER=sentence_transformers  (or openai)
#   RAG_SIMILARITY_THRESHOLD=0.78
python -m app.ingestion.document_loader
python -m app.main
```

## Running Tests

```powershell
cd electricity-rag
python -m pytest tests/test_ingestion_pipeline.py tests/test_retrieval_and_generation.py tests/test_api_endpoint.py -v
```
