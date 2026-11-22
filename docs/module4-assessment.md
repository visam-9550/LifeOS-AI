# Module 4: AI Learning & Career Mentor: assessment and plan

Written before implementation, after reading Modules 1-3. Status: see "Progress" at the end.

## 1. What already exists (extend, do not rebuild)

| Area | Exists today | Module 4 action |
|---|---|---|
| Framework | Agent/tool registries, validated plans, permission categories, confirmation, idempotent executions, audit log, `screen` hook | Reuse unchanged. New actions are new `ToolSpec`s on the existing LEARNING intent. |
| Learning agent (Module 2) | `LearningGoal` (topic, level, hours/week, target date, one flat `roadmap` of 3-12 milestones), `LearningEvent` progress rows (`lesson_completed`, `hours_logged`, `quiz_*`), 9 tools (`CREATE_LEARNING_GOAL`, `GENERATE_ROADMAP`, `CREATE_STUDY_PLAN`, `UPDATE_LEARNING_PROGRESS`, `COMPLETE_LESSON`, `CREATE_QUIZ`, `EVALUATE_QUIZ`, `GET_LEARNING_PROGRESS`, `LIST_LEARNING_GOALS`), REST `/learning/goals`, `/roadmaps`, `/progress` | Keep working unchanged (compatible). New, richer records live beside them; old goals stay readable. |
| Core rule already in place | Generated content never counts as progress; only user events do | Keep and extend: generated lessons/quizzes never raise proficiency by themselves. |
| Quiz grading | Answer-index MCQ, deterministic | Becomes one evaluator among several (see 4). |
| LLM | `LLMProvider` (structured/complete/stream), typed errors, tolerant structured output | Reuse. **No embedding abstraction exists**: add one. |
| Files | Statement pipeline: validated uploads, private `LocalFileStore`, extract/review/import state machine | Reuse the store and upload validation for learning documents. |
| Frontend | Next 16 app, `useAsync`, finance UI kit (`SectionCard`, `Meter`, `EmptyState`, charts with table view, dialogs) | Reuse for the Learning workspace. Nothing learning-related exists in the UI today. |
| Tracing | LangSmith is **env-driven and off by default** (Module 3 Phase 9); there is no custom span code | Module 4 adds named runs/metadata only if enabled; needs your key to verify. |

## 2. Gaps against the Module 4 brief

| # | Gap | Phase |
|---|---|---|
| G1 | No learning profile (skills, self-reported vs verified, role targets, preferences, history) | 1 |
| G2 | Goals are minimal: no priority, target role, skills, status history | 1 |
| G3 | No assessment engine (levels, question types, scoring, per-skill evidence, explanations, history) | 2 |
| G4 | Roadmaps are a flat list: no phases/modules/lessons/prerequisites/exercises/versions | 3 |
| G5 | No lesson content (deep, practical), no completion criteria, no per-lesson progress | 4 |
| G6 | No tutor with session memory | 5 |
| G7 | **No Qdrant, no embeddings, no RAG, no documents** | 6 |
| G8 | No coding mentor, no execution environment, no projects | 7 |
| G9 | No adaptive engine (what to do next) | 8 |
| G10 | No career profile/role requirements/resume/interview | 9 |
| G11 | No frontend workspace | 10 |
| G12 | No golden dataset, retrieval/groundedness/citation metrics, injection tests | 6, 11 |

## 3. Architecture (adapted to this repository)

The repository is layered per module, not per agent, so Module 4 follows the same shape rather than the suggested `agents/learning/` tree (which would duplicate the registry and supervisor that already exist):

```
models/ schemas/ repositories/   learning_* collections (ownership on every query)
services/learning/               profile, assessment, roadmap, lesson, progress, adaptive, tutor, coding, project, career, interview
learning/rag/                    ingestion, chunking, embeddings, vector_store, retriever, reranker, citations, evaluation
tools/learning/                  more ToolSpecs on the existing LEARNING agent (small, single-purpose; no mega-agent)
api/v1/learning*.py              REST (existing /learning routes unchanged)
```

Rule kept from earlier modules: **the LLM drafts, the backend decides.** Scores, proficiency, completion, recommendations and citations are computed by deterministic code; the LLM only writes content and explanations, and its output is schema-validated.

## 4. Data model (MongoDB = source of truth)

All documents carry `user_id` and are queried with it. Additive; existing collections untouched.

| Collection | Purpose / key points |
|---|---|
| `learning_profiles` | one per user: experience level, target roles, preferences, optional learning style (only if stated), `skills[]` each `{name, self_reported_level, verified_level, evidence_count, last_assessed_at, history[]}` |
| `learning_goals` (existing) | extended with target role, skills, priority (defaults, additive) |
| `skill_assessments` | assessment definition: skill, level, question set (with `origin: generated`), status |
| `skill_assessment_results` | per answer: question, response, correct answer (where applicable), score, explanation, difficulty, evaluation method (`exact`, `tests`, `llm_rubric`), timestamp |
| `learning_roadmaps` | versioned (`version`, `supersedes`), phases > modules > lessons references, skill gap snapshot, completion criteria |
| `learning_modules`, `learning_lessons` | content with the 14-part lesson structure, `origin: generated`, content hash |
| `learning_progress` (existing) | extended event kinds (lesson started/completed, assessment, exercise, project milestone) |
| `learning_exercises`, `learning_projects` | exercises and project plans + milestones |
| `coding_submissions` | code, language, review, execution result **only if a real executor ran** |
| `interview_sessions` | role, level, turns, per-answer evaluation, history |
| `career_profiles` | target role(s), requirement alignment snapshots, resume review records |
| `learning_documents` | upload metadata, hash, status, embedding model version, chunk count, provenance |
| `learning_chunks` | chunk text + provenance (document, page/section, offsets, hash); the vector lives in Qdrant keyed by chunk id |

## 5. Proficiency and adaptivity (explicit rules, no LLM scores)

- Self-reported level and **verified** level are stored separately; the UI and career analysis show both.
- Verified level is computed from assessment evidence by a documented formula: per-skill weighted score over recent results, weighted by difficulty and evaluation method (tests/exact > rubric), with a **minimum-evidence rule** (one quiz never yields "advanced"; below the threshold the level is shown as "not enough evidence").
- Next-activity rules (advance / repeat / practice / revise / assign exercise / reassess prerequisite) are a small configurable table of thresholds in settings, with tests for every branch.
- LLM free-text grading (conceptual answers, interviews) uses a rubric whose criteria are matched and **weighted by backend code**; it is labelled `llm_rubric` and carries less weight. Feedback must quote the user's own answer.

## 6. RAG design (Qdrant)

```
upload > validate (type/size/signature) > extract > clean > chunk (configurable) > metadata > embed > Qdrant
question > query transform > vector search (+ lexical score) > rerank > context validation > LLM > verified citations
```

- **Isolation:** every Qdrant query gets a `user_id` filter added by the repository layer, never from the model; a test proves another user's chunks are unreachable even with a hostile query.
- **Citations:** the model may only cite chunk ids it was given; the backend drops any citation not in the retrieved set and says "not found in your documents" instead of inventing one.
- **Prompt injection:** chunk text is delimited as untrusted data, instructions inside it are ignored, no tools are callable from retrieved content, and a test corpus of malicious documents checks this.
- **Versioning:** each collection/payload records the embedding model and chunking config; re-index rebuilds from MongoDB chunks. Deleting a document deletes its chunks and vectors.
- **Quality:** golden dataset (questions, expected chunks), retrieval precision/recall@k, groundedness and citation-correctness checks; a deterministic fake embedder makes these runnable offline in CI.
- **Hybrid:** vector search plus a lexical overlap rerank in Python (no extra dependency).

## 7. Code execution (safety first)

User code is **never** run inside the API process. `CodeExecutor` is a protocol; the default is "no executor". Without one, reviews are static analysis and generated test cases are explicitly labelled **not executed**, and nothing claims the code passed. A real executor (separate container or hosted judge) can be plugged in later without changing callers.

## 8. Phases

| Phase | Deliverable |
|---|---|
| 1 | Profile (skills, self-reported vs verified), goals extension, REST + tools, tests |
| 2 | Assessment engine: question types, deterministic scoring, history, gap detection, proficiency formula |
| 3 | Versioned roadmaps with phases/modules/lessons/prerequisites, gap analysis from profile |
| 4 | Lesson content generation (14-part structure), progress, completion criteria |
| 5 | Tutor with session memory, hints-before-solutions |
| 6 | RAG: Qdrant, embeddings, ingestion, retrieval, citations, golden dataset |
| 7 | Coding mentor, projects, executor protocol |
| 8 | Adaptive engine |
| 9 | Career + interview mentor |
| 10 | Frontend workspace (14 sections, real data only) |
| 11 | Security review, evaluation suite, observability, docs |

## 9. Decisions needed (defaults in bold)

| Question | Default |
|---|---|
| Qdrant: embedded local mode for dev/tests (no server) with a server URL setting for production, or require a running Qdrant server now | **Embedded local mode + `QDRANT_URL` for production** |
| Embeddings: OpenAI `text-embedding-3-small` through your existing key behind an `EmbeddingProvider`, with a deterministic fake for tests | **OpenAI via existing key** |
| Code execution: no executor now (static review, tests labelled not run) | **No executor now** |
| New dependency: `qdrant-client` (needed for Qdrant) | **Add it** |
| LangSmith: still needs your key/project to verify traces | **Leave off; names/metadata ready** |

## Progress

| Phase | Status |
|---|---|
| Assessment and plan | done |
| 1 Profile and goals | done |
| 2 Assessment engine | done |
| 3 Roadmaps (versioned) | done |
| 4 Lessons and progress | done |
| 5 AI tutor | done |
| 6 RAG and Qdrant | done |
| 7 Coding mentor and projects | done |
| 8 Adaptive engine | done |
| 9 Career and interviews | done |
| 10 Frontend workspace | built by two parallel agents; see the guide |
| 11 Security, evaluation, docs | done (`docs/module4-guide.md`, `docs/module4-api.md`) |

### Phase 1 notes
- `learning_profiles` (one per user, unique index, optimistic `version` compare-and-set). Self-reported level and `verified_level` are separate fields; `verified_level` has no input path (extra fields are ignored) and survives self-edits.
- REST: `POST/GET/PATCH /learning/profile`, `PATCH /learning/goals/{id}`. Chat tools: `GET_LEARNING_PROFILE`, `UPDATE_LEARNING_PROFILE` (flat text, e.g. `Python: intermediate; SQL`, because the planner only drafts flat fields), `UPDATE_LEARNING_GOAL`.
- Goals gained `target_role`, `skills`, `priority` (additive; older goals still load).
- Secrets are refused; every change is recorded in a capped history.
- Decisions taken: Qdrant embedded + `QDRANT_URL`, OpenAI embeddings via existing key, no code executor, `qdrant-client` to be added in Phase 6.
