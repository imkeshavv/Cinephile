# Cinephile OS — REST API Reference

Interactive OpenAPI/Swagger documentation is served automatically at `http://127.0.0.1:8000/docs` and ReDoc at `http://127.0.0.1:8000/redoc`.

## Endpoint Groups

| Module | Method & Path | Purpose |
|---|---|---|
| System | `GET /health` | Health check |
| Dashboard | `GET /api/dashboard` | Personalized KPIs, watching/added lists, Cinema DNA summary, recommendations, recent agent actions |
| Library | `GET /api/library/titles` | Paginated search, filter (media_type, status, genre, year, favorite, watchlist), and sort |
| Library | `POST /api/library/titles` | Create canonical movie/series/anime with duplicate detection |
| Library | `GET /api/library/titles/{id}` | Full detail view + runtime analysis + franchise links + rewatch summary |
| Library | `PATCH /api/library/titles/{id}` | Edit title metadata (records manual override lock so external refreshes never overwrite) |
| Library | `DELETE /api/library/titles/{id}` | Delete canonical title |
| Library | `PUT /api/library/titles/{id}/rating` | Set rating (0–10), public review, and private notes |
| Library | `GET/POST /api/library/lists` | Custom lists CRUD (`POST /api/library/lists/{id}/items`) |
| TV Series | `POST /api/series/episodes/{id}/toggle` | Mark episode watched/unwatched, repeat episode, or add note |
| TV Series | `POST /api/series/{id}/seasons/{num}/mark-watched` | Mark entire season watched in one viewing session |
| History | `GET /api/history` | Activity timeline with date/year/title filters |
| History | `POST /api/history/sessions` | Record full, partial, multi-episode, or confirmed rewatch session |
| History | `PATCH /api/history/sessions/{id}` | Edit existing session (never increments rewatch count) |
| History | `POST /api/history/natural` | Natural-language viewing parser ("I watched Inception yesterday") |
| History | `GET /api/history/rewatches` | Most rewatched titles |
| Imports | `POST /api/imports/one-command` | Multi-source TMDB + OMDb + Wikidata import with conflict reconciliation |
| Imports | `POST /api/imports/bulk/preview` | Upload CSV, XLSX, or JSON for duplicate/ambiguity preview |
| Imports | `POST /api/imports/bulk/commit` | Commit previewed bulk import without overwriting existing history |
| Intelligence | `GET /api/intelligence/dna` | Dynamic Cinema DNA profile (watched titles only) |
| Intelligence | `GET /api/intelligence/dna/director?name=` | Explain affinity for a director from real watched history |
| Intelligence | `GET /api/intelligence/recommendations` | 7-category recommendation engine |
| Intelligence | `GET /api/intelligence/franchises` | Franchise & shared-universe tracker (release/chronological/franchise order) |
| Intelligence | `POST /api/intelligence/relationships` | Link sequel, prequel, spin-off, remake, reboot, adaptation, or universe |
| Intelligence | `GET /api/intelligence/runtime/{id}` | Official vs actual runtime & remaining series runtime |
| Intelligence | `GET /api/intelligence/analytics` | Full analytics (trends, genres, directors, decades, streaks, calendar) |
| PDF Reports | `POST /api/reports/generate` | Generate A4/Letter PDF report (watched-only filter, cover page, page numbers) |
| PDF Reports | `GET /api/reports` | List stored PDF export metadata |
| PDF Reports | `GET /api/reports/{id}/download` | Protected PDF file download |
| AI Agent | `GET /api/agent/status` | Initialize agent context & report readiness |
| AI Agent | `POST /api/agent/chat` | Send text/voice command to project-scoped AI agent |
| AI Agent | `POST /api/agent/confirm` | Approve or reject pending destructive action token |
| AI Agent | `GET /api/agent/actions` | Agent activity audit log |
| AI Agent | `GET/POST /api/agent/memory` | Project-scoped agent memory |
| Settings | `GET /api/settings/providers` | Check env configuration status for TMDB, OMDb, Wikidata, AI, Redis |
| Settings | `POST /api/settings/backup` | Create JSON snapshot backup |
| Settings | `POST /api/settings/explicit-refresh` | Explicit-only metadata / new-season check (zero silent monitoring) |
