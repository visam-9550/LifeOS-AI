"""Skill assessment engine.

The model drafts questions and, for free-text answers, reports which rubric criteria an answer meets (each backed by a verified
quote). Every SCORE is computed here from fixed rules; proficiency and knowledge gaps come from the pure functions in
app.learning.proficiency. Nothing the model says can raise a score on its own.
"""
import re
from datetime import datetime
from typing import Any

from bson import ObjectId
from langchain_core.messages import HumanMessage, SystemMessage

from app.core.config import Settings
from app.core.errors import (AssessmentSubmittedError, InvalidLLMOutputError, RecordNotFoundError, ToolValidationError)
from app.learning import proficiency as prof
from app.learning.safety import normalize, quote_is_real
from app.prompts.learning_m4 import ASSESSMENT_SYSTEM, ASSESSMENT_USER, GRADE_SYSTEM, GRADE_USER
from app.repositories.owned import OwnedRepository
from app.schemas import learning_assessment as a
from app.schemas.learning_profile import clean, skill_key
from app.services.learning.profile_service import AssessmentRecorder
from app.services.llm_service import LLMProvider
from app.services.refs import is_object_id
from app.utils.time import utcnow

FREE_TEXT = {"conceptual", "coding", "practical"}
NOT_RUN = "This answer is read and graded against a rubric; the code is not run."


def parse_numbered_answers(text: str) -> list[a.AnswerIn]:
    """'1: B; 2: because ...' -> [AnswerIn(q1, 'B'), AnswerIn(q2, 'because ...')]. Question numbers start an answer."""
    parts = re.split(r"(?:^|[;\n])\s*(\d{1,2})\s*[:.)]\s*", text.strip())
    out = []
    for i in range(1, len(parts) - 1, 2):
        out.append(a.AnswerIn(question_id=f"q{int(parts[i])}", response=parts[i + 1].strip()))
    if not out:
        raise ToolValidationError('Give numbered answers, for example "1: B; 2: your explanation".')
    return out


class AssessmentService:
    def __init__(self, settings: Settings, assessments: OwnedRepository, results: OwnedRepository, recorder: AssessmentRecorder,
                 llm: LLMProvider) -> None:
        self._s = settings
        self._assessments = assessments
        self._results = results
        self._recorder = recorder
        self._llm = llm

    # ------------------------------------------------------------------ create
    async def create(self, user_id: ObjectId, data: a.AssessmentCreateIn) -> dict[str, Any]:
        prompt = ASSESSMENT_USER.format(skill=data.skill, level=data.level, count=data.count, types=", ".join(data.types),
                                        topics=data.topics or "general coverage of the skill")
        draft = await self._llm.structured(a.AssessmentDraft, [SystemMessage(content=ASSESSMENT_SYSTEM), HumanMessage(content=prompt)])
        questions = self._validate(draft, data)
        if len(questions) < 3:
            raise ToolValidationError("I could not build a usable assessment this time. Please try again.")
        doc = await self._assessments.insert(user_id, {"skill": clean(data.skill), "skill_key": skill_key(data.skill), "level": data.level,
                                                       "status": "open", "origin": "generated", "questions": questions, "outcome": None})
        assert doc is not None
        return doc

    @staticmethod
    def _validate(draft: a.AssessmentDraft, data: a.AssessmentCreateIn) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for q in draft.questions:
            if q.type not in data.types or not q.text:
                continue
            item: dict[str, Any] = {"type": q.type, "topic": q.topic or "general", "text": q.text, "difficulty": q.difficulty or data.level,
                                    "explanation": q.explanation}
            if q.type == "mcq":
                options = [o for o in q.options if o][:4]
                if len(options) != 4 or q.answer_index is None or not 0 <= q.answer_index < 4:
                    continue
                item.update(options=options, answer_index=q.answer_index)
            else:
                rubric = [{"criterion": r.criterion, "weight": r.weight} for r in q.rubric if r.criterion]
                if len(rubric) < 2:
                    continue
                item.update(rubric=rubric, reference_answer=q.reference_answer)
            out.append(item)
            if len(out) == data.count:
                break
        for n, item in enumerate(out, start=1):
            item["id"] = f"q{n}"
        return out

    # ------------------------------------------------------------------ read
    async def get(self, user_id: ObjectId, ref: str = "latest") -> dict[str, Any]:
        if ref.strip().lower() == "latest":
            doc = await self._assessments.find_one(user_id, newest=True)
        elif is_object_id(ref):
            doc = await self._assessments.get(user_id, ObjectId(ref.strip()))
        else:
            doc = None
        if doc is None:
            raise RecordNotFoundError()
        return doc

    async def list_all(self, user_id: ObjectId, skill: str | None = None) -> list[dict[str, Any]]:
        query = {"skill_key": skill_key(skill)} if skill else None
        return await self._assessments.list(user_id, query, limit=50)

    @staticmethod
    def view(doc: dict[str, Any]) -> a.AssessmentOut:
        """The client view: no answer key, no rubric, no reference answers."""
        qs = []
        for q in doc["questions"]:
            options = [{"key": a.LETTERS[i], "text": t} for i, t in enumerate(q.get("options", []))]
            notice = "Reviewed against a rubric by a model. Code is not run." if q["type"] in ("coding", "practical") else None
            qs.append(a.QuestionView(id=q["id"], type=q["type"], topic=q["topic"], text=q["text"], options=options,
                                     difficulty=q["difficulty"], notice=notice))
        return a.AssessmentOut(id=str(doc["_id"]), skill=doc["skill"], level=doc["level"], status=doc["status"], questions=qs,
                               created_at=doc["created_at"])

    # ------------------------------------------------------------------ submit
    async def submit(self, user_id: ObjectId, ref: str, answers: list[a.AnswerIn]) -> a.ResultsOut:
        doc = await self.get(user_id, ref)
        if doc["status"] != "open":
            raise AssessmentSubmittedError()
        by_id = {q["id"]: q for q in doc["questions"]}
        given: dict[str, str] = {}
        for ans in answers:
            if ans.question_id not in by_id:
                raise ToolValidationError(f"There is no question {ans.question_id} in this assessment.")
            given[ans.question_id] = ans.response.strip()

        graded: list[dict[str, Any]] = []
        free: list[dict[str, Any]] = []
        skipped = 0
        for q in doc["questions"]:
            response = given.get(q["id"], "")
            if not response:
                skipped += 1
                continue
            (free if q["type"] in FREE_TEXT else graded).append({"q": q, "response": response})
        for item in graded:
            graded_item = self._grade_mcq(item["q"], item["response"])
            item.update(graded_item)
        if free:
            for item, g in zip(free, await self._grade_free_text(free), strict=True):
                item.update(g)

        now = utcnow()
        claimed = await self._assessments.set(user_id, doc["_id"], {"status": "submitted", "submitted_at": now}, expect={"status": "open"})
        if not claimed:
            raise AssessmentSubmittedError()  # a concurrent submit won; nothing was stored by this one
        for item in [*graded, *free]:
            q = item["q"]
            await self._results.insert(user_id, {
                "assessment_id": doc["_id"], "skill": doc["skill"], "skill_key": doc["skill_key"], "question_id": q["id"], "type": q["type"],
                "topic": q["topic"], "question": q["text"], "response": item["response"], "correct_answer": item.get("correct_answer"),
                "score": item["score"], "explanation": item["explanation"], "difficulty": q["difficulty"], "method": item["method"],
                "missed_criteria": item.get("missed", []), "executed": False, "created_at": now})
        outcome = await self._update_proficiency(user_id, doc, now)
        scored = [i["score"] for i in [*graded, *free]]
        outcome["score_percent"] = round(100 * sum(scored) / len(scored), 1) if scored else None
        await self._assessments.set(user_id, doc["_id"], {"outcome": outcome})
        return await self.results(user_id, str(doc["_id"]))

    @staticmethod
    def _grade_mcq(q: dict[str, Any], response: str) -> dict[str, Any]:
        letter = response.strip()[:1].upper()
        correct = q["answer_index"]
        right = letter == a.LETTERS[correct]
        answer = f"{a.LETTERS[correct]}. {q['options'][correct]}"
        explanation = ("Correct. " if right else f"Not quite. The correct answer is {answer}. ") + q.get("explanation", "")
        return {"score": 1.0 if right else 0.0, "method": "exact", "correct_answer": answer, "explanation": explanation.strip()}

    async def _grade_free_text(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        block = "\n\n".join(
            f'<answer question_id="{i["q"]["id"]}" type="{i["q"]["type"]}">\nQuestion: {i["q"]["text"]}\n'
            "Criteria (in order):\n" + "\n".join(f"  {n}. {r['criterion']}" for n, r in enumerate(i["q"]["rubric"], 1))
            + f'\nCandidate answer:\n{i["response"]}\n</answer>' for i in items)
        draft = await self._llm.structured(a.GradeDraft, [SystemMessage(content=GRADE_SYSTEM), HumanMessage(content=GRADE_USER.format(items=block))])
        grades = {g.question_id: g for g in draft.grades}
        out = []
        for i in items:
            g = grades.get(i["q"]["id"])
            if g is None:
                raise InvalidLLMOutputError()  # the assessment stays open so the user can submit again
            rubric = i["q"]["rubric"]
            by_text = {normalize(c.criterion): c for c in g.criteria}
            earned, missed = 0, []
            for n, r in enumerate(rubric):
                c = by_text.get(normalize(r["criterion"])) or (g.criteria[n] if len(g.criteria) == len(rubric) else None)
                if c is not None and c.met and quote_is_real(c.evidence_quote, i["response"]):
                    earned += r["weight"]  # credited only when the quoted evidence really is in the user's answer
                else:
                    missed.append(r["criterion"])
            total = sum(r["weight"] for r in rubric)
            note = "" if i["q"]["type"] == "conceptual" else " " + NOT_RUN
            out.append({"score": round(earned / total, 4), "method": "llm_rubric", "correct_answer": None, "missed": missed,
                        "explanation": (g.feedback + note).strip()})
        return out

    async def _update_proficiency(self, user_id: ObjectId, doc: dict[str, Any], now: datetime) -> dict[str, Any]:
        rows = await self._results.list(user_id, {"skill_key": doc["skill_key"]}, sort="created_at", direction=1, limit=500)
        evidence = [prof.Evidence(str(r["assessment_id"]), r["topic"], r["difficulty"], r["score"], r["method"], r["created_at"]) for r in rows]
        est = prof.estimate(evidence, min_results=self._s.assessment_min_results, min_assessments=self._s.assessment_min_assessments,
                            pass_score=self._s.assessment_pass_score)
        gaps = prof.topic_gaps(evidence, gap_score=self._s.knowledge_gap_score)
        previous = await self._recorder.record(user_id, doc["skill"], level=est.level, evidence_count=est.evidence_count, confidence=est.confidence,
                                               gaps=gaps, detail=f"Assessed {doc['skill']}: {est.level or 'no verified level yet'} ({est.reason})")
        return {"level": est.level, "reason": est.reason, "confidence": est.confidence, "evidence_count": est.evidence_count,
                "assessments": est.assessments, "band_scores": est.band_scores, "previous_level": previous, "gaps": gaps}

    # ------------------------------------------------------------------ results
    async def results(self, user_id: ObjectId, ref: str) -> a.ResultsOut:
        doc = await self.get(user_id, ref)
        if doc["status"] != "submitted":
            raise ToolValidationError("This assessment has not been submitted yet.")
        rows = await self._results.list(user_id, {"assessment_id": doc["_id"]}, sort="question_id", direction=1, limit=50)
        rows.sort(key=lambda r: int(r["question_id"][1:]))
        items = [a.ResultItem(question_id=r["question_id"], type=r["type"], topic=r["topic"], difficulty=r["difficulty"], question=r["question"],
                              your_answer=r["response"], correct_answer=r.get("correct_answer"), score=r["score"], method=r["method"],
                              explanation=r["explanation"], missed_criteria=r.get("missed_criteria", []), executed=False) for r in rows]
        answered = len(items)
        pct = round(100 * sum(i.score for i in items) / answered, 1) if answered else 0.0
        o = doc.get("outcome") or {}
        level, reason = o.get("level"), o.get("reason", "not_enough_evidence")
        messages = {
            "not_enough_evidence": "Not enough evidence yet for a verified level: it takes several answers across more than one assessment.",
            "below_threshold": "Your results so far are below the level needed to verify this skill. Review the gaps and try again.",
            "met_threshold": f"Verified level: {level}, based on your recent assessment results.",
        }
        proficiency = a.ProficiencyOut(skill=doc["skill"], verified_level=level, reason=reason, confidence=o.get("confidence", "none"),
                                       evidence_count=o.get("evidence_count", answered), assessments=o.get("assessments", 1),
                                       band_scores=o.get("band_scores", {}), previous_level=o.get("previous_level"),
                                       message=messages.get(reason, ""))
        gaps = [a.GapItem(topic=g["topic"], score=g["score"], evidence=g["evidence"], weak_signal=g["evidence"] < 2) for g in o.get("gaps", [])]
        return a.ResultsOut(assessment_id=str(doc["_id"]), skill=doc["skill"], score_percent=pct, answered=answered,
                            skipped=len(doc["questions"]) - answered, results=items, proficiency=proficiency, gaps=gaps,
                            submitted_at=doc.get("submitted_at") or doc["updated_at"])
