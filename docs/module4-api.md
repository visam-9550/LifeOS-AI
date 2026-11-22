# Module 4 API reference (Learning & Career)

All routes are under `/api/v1/learning`, need a logged-in session, and (for writes) the CSRF header. The frontend `apiJson` helper in
`frontend/services/api-client.ts` handles both and supports `FormData`. Errors are `{ "error": { "code", "message", "request_id", "details" } }`.
The authoritative request/response shapes are the Pydantic files named below; mirror them in TypeScript.

Conventions: ids are strings; money is not involved; datetimes are ISO strings; "generated" content carries an `origin`/`note` that the UI must show.
Routes marked **LLM** call the model (can take 10-60 s, can fail with 502/503, are rate limited): show a spinner and a retry.

## Profile and goals (`app/schemas/learning_profile.py`, `app/schemas/learning.py`)
| Method | Path | Notes |
|---|---|---|
| POST | `/profile` | create (409 `learning_profile_exists`) body `ProfileCreateIn` |
| GET | `/profile` | **404 `learning_profile_not_found` when none yet: show a setup state** |
| PATCH | `/profile` | `ProfilePatchIn`: `skills[{name, level?}]`, `remove_skills`, `target_roles`, `experience_level`/`clear_experience_level`, `preferences`, `add_courses`/`remove_courses`, `add_projects`/`remove_projects` |
| POST/GET | `/goals` | `GoalCreateIn` (`topic, level, target_date, hours_per_week, target_role, skills[], priority`) / list |
| PATCH | `/goals/{id}` | `GoalChanges` (also `status`: active/completed/archived, `clear_target_date`) |

`ProfileOut.skills[]` has `self_reported_level` and `verified_level` SEPARATELY (+ `verified`, `evidence_count`, `level_history`). Never present a self-reported
level as verified. `knowledge_gaps[]` = `{skill, topic, score (0-1), evidence}`; `evidence < 2` is a weak signal.

## Assessments (`app/schemas/learning_assessment.py`) **LLM** for create/submit
`POST /assessments` `{skill, level, count 3-12, types[mcq|conceptual|coding|practical], topics?}` -> `AssessmentOut` (questions WITHOUT answers; options are `{key:"A", text}`).
`GET /assessments` (list), `GET /assessments/{id}`, `POST /assessments/{id}/submit` `{answers:[{question_id, response}]}` (MCQ response = letter; once only, 409 after) -> `ResultsOut`,
`GET /assessments/{id}/results`. `ResultsOut.proficiency.verified_level` is often null: show `proficiency.message`. Coding answers are read, never run (`executed:false`).

## Roadmaps and lessons (`app/schemas/learning_roadmap.py`)
| Method | Path | Notes |
|---|---|---|
| POST | `/roadmaps/v2` | **LLM** `{goal (id or words), level?}` -> new VERSION `RoadmapV2Out` (older versions kept). The older `POST /roadmaps` is a legacy flat roadmap: do not use it |
| GET | `/roadmaps?goal=` | list `{id, goal_id, topic, version, status, level, percent}` |
| GET/PATCH | `/roadmaps/{id}` | PATCH `{notes?, archived?, skip_lessons[], unskip_lessons[]}` |
| GET | `/lessons/{lessonId}` | **LLM (first view only)** `lessonId` = `"<roadmapId>:<lessonId>"` exactly as in `phases[].modules[].lessons[].id` -> `LessonContentOut` (14-part lesson; knowledge check WITHOUT answers) |
| POST | `/lessons/{lessonId}/complete` | `{answers?: {"1":"B","2":"A"}}` -> `LessonCompleteOut` (idempotent; scored check results) |
| GET | `/overview` | `OverviewOut`: streak, active days, goals, active roadmaps with percent, assessments, verified/self-reported counts, gaps, hours, recent activity |
| GET | `/recommendations?roadmap=&goal=` | `RecommendationOut` (`action`, `rule`, `reason`, `evidence`, `next_lesson`, `exercise`, `topics`); 404 when there is no active roadmap |

`RoadmapV2Out.gap_analysis[]`: `status` is `met` | `met_self_reported` (claimed, not verified) | `gap`. `schedule.fits_target` can be null. Percentages are computed by the server.

## Tutor and documents (`app/schemas/learning_rag.py`)
`POST /tutor` **LLM** `{message, session_id?, lesson_id?, use_documents=true, document_ids?}` -> `{session_id, turn, mode: explain|hint|solution, answer, citations[{n,title,section,snippet,...}], used_documents}`.
Answers contain `[n]` markers that match `citations[].n` only. `GET /tutor/sessions`, `GET /tutor/sessions/{id}` (messages).
`POST /documents` multipart (`file`, `title?`) text/markdown/code only, <= 2 MB (PDF not supported) -> `DocumentOut` (`status` indexed|failed, `needs_reindex`, `suspicious_chunks`);
`GET /documents`, `GET/DELETE /documents/{id}`, `POST /documents/{id}/reindex`, `POST /documents/search` `{query,k?,document_ids?}` -> retrieval hits with scores.

## Coding mentor and projects (`app/schemas/learning_coding.py`) **LLM**
`POST /code-review` `{code, language?, task?, focus?}` -> `CodeReviewOut` (`scores` 0-5 per category, `findings`, `complexity`, `suggested_tests`, `hints`, `executed` is false unless a sandbox ran it). `GET /code-review`, `GET /code-review/{id}`.
`POST /projects` `{topic, level, goal?}`, `GET /projects`, `GET /projects/{id}`, `PATCH /projects/{id}/milestones/{msId}` `{status: todo|in_progress|done, notes?}`,
`POST /projects/{id}/milestones/{msId}/review` `{submission, code?}` (reviews never change status).

## Career and interviews (`app/schemas/learning_career.py`)
`GET /career/roles`, `PUT /career/roles/custom` `{name, requirements[{name, level, weight 1-5, aliases?}]}`, `DELETE /career/roles/custom/{name}`,
`GET /career/alignment?role=` (estimated; `verified_percent` is the part backed by assessments), `GET /career/roadmap?role=` (steps `learn`/`verify`, history),
`POST /career/roadmap/goals` `{role, skills[]}` (creates learning goals), `POST /career/resume-review` **LLM** `{text, role}`, `POST /career/job-analysis` **LLM** `{text, role?}`.
`POST /interviews` **LLM** `{role, level, kind: technical|behavioral|coding, count}`, `GET /interviews`, `GET /interviews/{id}`, `POST /interviews/{id}/answer` **LLM** `{question_id, answer}`
(one answer per question; may add a follow-up question), `POST /interviews/{id}/finish` (computed summary; reveals the "strong answer" notes).

Always show the `disclaimer`/`note` fields near the result they describe: career numbers are estimates, never hiring predictions.
