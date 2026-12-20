# SAP HANA Cloud as the vector store

The policy copilot and the exception explainer retrieve policy sections by meaning. By default the embeddings live in PostgreSQL with pgvector, next to the rest of the app's data. Set one variable and they live in **SAP HANA Cloud's vector engine** instead:

```bash
VECTOR_BACKEND=hana
```

Nothing above the store changes. Retrieval, the decline threshold, citations and the explainer behave the same. That is the point of this phase: in an SAP landscape, a client may want AI data to stay on SAP's own platform (BTP) instead of a separate database. That choice becomes configuration, not a rewrite.

## How it works

| | pgvector | SAP HANA Cloud |
|---|---|---|
| Column type | `vector(768)` | `REAL_VECTOR(768)` |
| Similarity | `1 - (embedding <=> q)` | `COSINE_SIMILARITY(EMBEDDING, TO_REAL_VECTOR(?))` |
| Computed in | the database | the database |
| Driver | psycopg 3 via SQLAlchemy | `hdbcli`, SAP's official Python driver |
| Table | `policy_chunks` (Alembic migration) | `P2P_POLICY_CHUNKS`, a column table, created on first use |

`backend/app/ai/vector_store.py` holds both: a three-method `VectorStore` interface (`replace`, `search`, `by_ids`) and its two implementations. Every statement sent to HANA is parameterized. The only interpolated values are an integer `TOP n`, a validated schema name, and a fixed table name.

## Evidence it behaves the same

`backend/tests/test_vector_store.py` indexes the 24 policy sections into both stores with identical embeddings. For each test question it checks that HANA returns the same scores in the same order as pgvector; sections may swap only where scores tie exactly. Without a HANA instance, the HANA store's real SQL runs on SQLite through a shim. The shim translates the three HANA-only constructs used (`CREATE COLUMN TABLE`, `SELECT TOP n`, `CURRENT_SCHEMA`) and supplies `TO_REAL_VECTOR` and `COSINE_SIMILARITY`. When `HANA_HOST` is set, an extra test runs against a real instance.

## Connect a real instance

1. **Get HANA Cloud.** Create an SAP BTP trial account (or use the HANA Cloud free tier). In SAP HANA Cloud Central, create an *SAP HANA Cloud, SAP HANA database* instance. Under *Connections*, allow your IP address (or all IP addresses, for a short demo). Trial instances stop every night; start yours from HANA Cloud Central before use.
2. **Create a user for the app** in the SQL console (as DBADMIN):
   ```sql
   CREATE USER P2P_COPILOT PASSWORD "<a strong password>" NO FORCE_FIRST_PASSWORD_CHANGE;
   -- the user's own schema, P2P_COPILOT, is created with it and is where the table goes
   ```
3. **Configure** `.env` (never commit it):
   ```bash
   VECTOR_BACKEND=hana
   HANA_HOST=<instance-id>.hana.<region>.hanacloud.ondemand.com
   HANA_PORT=443
   HANA_USER=P2P_COPILOT
   HANA_PASSWORD=<the password>
   ```
4. **Index and test:**
   ```bash
   cd backend && uv sync --extra hana
   make index-policy-hana                                  # embeds with Granite, stores in HANA
   HANA_HOST=... HANA_USER=... HANA_PASSWORD=... uv run pytest tests/test_vector_store.py
   ```
   Then start the API with the same variables and ask the copilot a policy question. The AI governance page shows the call as usual.

On AWS, add the HANA variables to the task definition: `VECTOR_BACKEND` as plain environment, and the password as a Secrets Manager entry, in the same way as `WATSONX_API_KEY` (`infra/terraform/api.tf`).

## What stays in PostgreSQL, and why

The transactional data (purchase orders, goods receipts, invoices, exceptions, the audit log) stays in PostgreSQL. In a real deployment that data already lives in S/4HANA, and the copilot reads it through the OData APIs (see `app/sap/`). It would not be copied into a second HANA database. The vector store is the one piece the copilot adds, so it is the piece worth placing on SAP's platform.
