# Module 4: AI Learning & Career Mentor: guide

What was built, the rules that keep it honest, how to run and evaluate it, and what it does not do. API shapes: `docs/module4-api.md`.
Design and decisions: `docs/module4-assessment.md`.

## Principles (enforced in code, covered by tests)
1. **The model drafts, the backend decides.** Scores, proficiency, completion, recommendations, alignment and citations are computed by deterministic code.
   The model writes questions, lessons, plans and explanations; its output is schema-validated and tolerated (not trusted) via `app/schemas/lenient.py`.
2. **Self-reported is never verified.** `self_reported_level` (typed by the user) and `verified_level` (set only by assessments, through `AssessmentRecorder`) are separate fields.
   There is no API input that sets a verified level.
3. **One quiz is not mastery.** A verified level needs at least 6 graded answers from at least 2 assessments (`assessment_min_results`, `assessment_min_assessments`),
   uses the highest difficulty band with a weighted mean at or above `assessment_pass_score`, and otherwise says "not enough evidence" or "below threshold" (never "beginner").
4. **Evidence must be real.** Every model claim of evidence (rubric criteria, resume strengths, interview quotes, project-review quotes) must quote text that is actually in the
   user's submission; unverifiable claims earn no credit or are dropped.
5. **Code is never run here.** `CodeExecutor` is a plug-in point; with none configured every response says `executed: false` and suggested tests are labelled as not run.
6. **Everything is owner-scoped.** All Module 4 records use `OwnedRepository` (adds `user_id` to every query); Qdrant searches and deletes add the `user_id` condition themselves.
7. **Untrusted text stays data.** Uploaded documents, resumes, code and answers go into the prompt inside tagged blocks; passages that look like instructions are excluded from RAG context.

## What exists
| Area | Where |
|---|---|
| Profile, skills, goals | `services/learning/profile_service.py`, `/profile`, `/goals` |
| Assessment engine | `services/learning/assessment_service.py`, `learning/proficiency.py` |
| Versioned roadmaps, gap analysis, schedule | `services/learning/roadmap_service.py` |
| Lessons (14-part), completion, overview | `services/learning/lesson_service.py` |
| Tutor with session memory and hint policy | `services/learning/tutor_service.py` |
| RAG: chunking, embeddings, Qdrant, retrieval, citations | `learning/rag/*`, `services/learning/document_service.py` |
| Coding mentor and projects | `services/learning/coding_service.py` |
| Adaptive engine (rules R0-R7) | `learning/adaptive.py`, `services/learning/adaptive_service.py` |
| Career mentor and interviews | `learning/roles.py`, `services/learning/career_service.py`, `interview_service.py` |
| Chat actions on the LEARNING agent | `tools/learning/m4.py` (9 new actions + profile/goal actions) |
| Frontend | `frontend/components/learning/*` at `/learning` |

Existing Module 1/2 pieces are reused (auth, conversations, planner, agent and tool registries, permissions, execution, LLM provider, file store). The older flat
learning goals, `POST /learning/roadmaps` and quiz tools still work unchanged.

## Settings (all in `app/core/config.py`)
Thresholds: `assessment_min_results`, `assessment_min_assessments`, `assessment_pass_score`, `knowledge_gap_score`, `adaptive_advance_score` / `adaptive_practice_score` / `adaptive_repeat_score`.
RAG: `rag_storage_dir`, `rag_max_upload_bytes`, `rag_max_documents_per_user`, `rag_chunk_chars`, `rag_chunk_overlap`, `rag_top_k`, `rag_min_score`.
Vectors: `embedding_provider` (`auto` | `openai` | `hash`), `embedding_model`, `qdrant_url` (production server) or `qdrant_path` (embedded local storage; `:memory:` in tests), `qdrant_collection_prefix`.

## Running it
- **Dev without a server:** leave `QDRANT_URL` empty; vectors are stored in `data/qdrant`. With no OpenAI key the offline `hash` embedder is used and a warning is logged:
  it matches words, not meaning, so semantic search quality needs real embeddings.
- **Production:** run a Qdrant server and set `QDRANT_URL`; use `EMBEDDING_PROVIDER=openai` (or `auto` with a key). Each collection is named after the embedding model and
  dimensions, so changing the model never mixes vectors: documents indexed with another model show `needs_reindex` and are skipped by search until `POST /documents/{id}/reindex`.
- **Tracing:** off by default (see `docs/module3-security.md`). LLM structured calls now carry run names (`structured:<Schema>`) and the `lifeos` tag when tracing is enabled.

## Evaluation
- `python -m evals.run_rag_eval` (offline) or `--embedder openai` (real embeddings): precision@k, recall@k, hit rate and MRR on `evals/rag_golden.json`, and whether unanswerable
  questions correctly return nothing. With the offline hash embedder: precision 0.9, recall 0.9, hit rate 0.9, MRR 0.9 over 10 questions (one miss: it matches words, not meaning).
- Unit tests cover: scoring and proficiency rules, every adaptive rule branch, alignment arithmetic, citation verification, quote verification, chunking, injection detection.
- Not automated: tutor answer quality and roadmap content quality depend on the live model. Groundedness is measured only as a citing proxy (`learning/rag/evaluation.py`).

## Security review summary
Covered by `tests/api/test_learning_security.py` and per-feature tests: every learning route needs login; writes need the CSRF token; unknown/malformed ids give 404/422 never 500;
other users' records are unreachable (including at the vector layer); oversized inputs are rejected; secrets in code, answers, resumes and chat are refused before storage;
documents with hidden instructions are flagged and never reach the model; invented citations are removed; text that tries to give orders cannot change a protected field.

## Known limits (stated plainly)
- Documents: text, Markdown and source code only; **no PDF/Office extraction** (would need a parser dependency). 2 MB limit, 50 documents per user.
- Embedded Qdrant is single-process; use a Qdrant server for several workers.
- No code execution: coding evaluation is by reading plus rubric. Plug a sandbox into `CodingService(executor=...)` to get real test results.
- Role requirement lists are generic starting points (editable via custom roles); alignment is an estimate, not an employer evaluation.
- LLM-graded free-text answers count for less (weight 0.6) than exact results by design.
- Streaks use UTC days.
- Tutor answers are returned whole (not streamed).
- The real-MongoDB integration tests remain skipped here; the in-process fake database does not prove unique-index races on a real server.
- Playwright end-to-end tests were not updated or run for the new pages.
