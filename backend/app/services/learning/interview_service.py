"""Mock interviews: generated questions, evidence-based answer evaluation, follow-ups and a computed session summary.

The model writes questions and scores dimensions 0-5 with a quote from the answer for each. The backend clamps scores, checks every
quote against the candidate's actual words, drops strengths it cannot tie to the answer, and computes all totals itself.
"""
from typing import Any

from bson import ObjectId
from langchain_core.messages import HumanMessage, SystemMessage

from app.core.errors import (InvalidLLMOutputError, LearningConflictError, RecordNotFoundError, SensitiveDataError, ToolValidationError)
from app.learning import roles as R
from app.learning.safety import quote_is_real
from app.prompts.learning_m4 import INTERVIEW_EVAL_SYSTEM, INTERVIEW_SYSTEM
from app.repositories.owned import OwnedRepository
from app.schemas import learning_career as k
from app.services.llm_service import LLMProvider
from app.services.refs import is_object_id
from app.utils.sensitive import sensitive_reason
from app.utils.time import utcnow

MAX_FOLLOW_UPS = 2


def evaluate_scores(draft: k.AnswerEvalDraft, answer: str) -> tuple[list[k.DimensionOut], float]:
    seen: set[str] = set()
    dims = []
    for d in draft.scores:
        if d.dimension in k.DIMENSIONS and d.dimension not in seen and d.score is not None:
            seen.add(d.dimension)
            ok = quote_is_real(d.evidence_quote, answer)
            dims.append(k.DimensionOut(dimension=d.dimension, score=d.score, reason=d.reason, evidence_quote=d.evidence_quote if ok else "", quote_verified=ok))
    if not dims:
        raise InvalidLLMOutputError()
    return dims, round(100 * sum(d.score for d in dims) / (5 * len(dims)), 1)


class InterviewService:
    def __init__(self, sessions: OwnedRepository, careers: Any, llm: LLMProvider) -> None:
        self._sessions = sessions
        self._careers = careers  # CareerService (role lookup, including the user's custom roles)
        self._llm = llm

    async def create(self, user_id: ObjectId, data: k.InterviewCreateIn) -> dict[str, Any]:
        name, reqs = await self._careers.resolve_role(user_id, data.role)
        needs = "; ".join(r["name"] for r in reqs)
        prompt = f"Role: {name}\nLevel: {data.level}\nType: {data.kind}\nNumber of questions: {data.count}\nRole skills: {needs}"
        draft = await self._llm.structured(k.InterviewDraft, [SystemMessage(content=INTERVIEW_SYSTEM), HumanMessage(content=prompt)])
        questions = [{"id": f"q{n}", "text": q.text, "topic": q.topic, "strong_answer_covers": q.strong_answer_covers[:5], "follow_up_of": None}
                     for n, q in enumerate([q for q in draft.questions if q.text][:data.count], start=1)]
        if len(questions) < 3:
            raise ToolValidationError("I could not prepare enough interview questions. Please try again.")
        doc = await self._sessions.insert(user_id, {"role": name, "level": data.level, "kind": data.kind, "status": "in_progress", "questions": questions,
                                                    "answers": [], "follow_ups_used": 0, "summary": None, "origin": "generated"})
        assert doc is not None
        return doc

    async def get(self, user_id: ObjectId, ref: str) -> dict[str, Any]:
        doc = await self._sessions.get(user_id, ObjectId(ref)) if is_object_id(ref) else None
        if doc is None:
            raise RecordNotFoundError()
        return doc

    @staticmethod
    def view(d: dict[str, Any]) -> k.InterviewOut:
        # The "strong answer" notes stay on the server until the session is finished: they would give the answers away.
        show_hints = d["status"] == "completed"
        questions = [{"id": q["id"], "text": q["text"], "topic": q["topic"], "follow_up_of": q.get("follow_up_of"),
                      **({"strong_answer_covers": q["strong_answer_covers"]} if show_hints else {})} for q in d["questions"]]
        return k.InterviewOut(id=str(d["_id"]), role=d["role"], level=d["level"], kind=d["kind"], status=d["status"], questions=questions,
                              answers=d["answers"], summary=d.get("summary"), created_at=d["created_at"])

    async def list_all(self, user_id: ObjectId) -> list[dict[str, Any]]:
        return [{"id": str(d["_id"]), "role": d["role"], "level": d["level"], "kind": d["kind"], "status": d["status"], "answered": len(d["answers"]),
                 "overall_percent": (d.get("summary") or {}).get("overall_percent"), "created_at": d["created_at"]} for d in await self._sessions.list(user_id, limit=50)]

    async def answer(self, user_id: ObjectId, ref: str, data: k.InterviewAnswerIn) -> k.AnswerEvalOut:
        doc = await self.get(user_id, ref)
        if doc["status"] != "in_progress":
            raise ToolValidationError("This interview is already finished.")
        question = next((q for q in doc["questions"] if q["id"] == data.question_id), None)
        if question is None:
            raise RecordNotFoundError()
        if any(a["question_id"] == data.question_id for a in doc["answers"]):
            raise LearningConflictError("You already answered that question.")
        reason = sensitive_reason(data.answer)
        if reason:
            raise SensitiveDataError(f"Your answer contains what looks like a {reason}. Remove it and try again.")
        prompt = (f"Role: {doc['role']} ({doc['level']}, {doc['kind']} interview)\nQuestion: {question['text']}\nA strong answer covers: "
                  + "; ".join(question["strong_answer_covers"]) + f"\n<answer>\n{data.answer}\n</answer>")
        draft = await self._llm.structured(k.AnswerEvalDraft, [SystemMessage(content=INTERVIEW_EVAL_SYSTEM), HumanMessage(content=prompt)])
        dims, overall = evaluate_scores(draft, data.answer)
        strengths = [{"point": s.point, "quote": s.quote} for s in draft.strengths if s.point and quote_is_real(s.quote, data.answer)][:5]  # must be real
        improvements = [{"point": s.point, "quote": s.quote if quote_is_real(s.quote, data.answer) else ""} for s in draft.improvements if s.point][:5]

        questions = list(doc["questions"])
        follow = None
        if draft.follow_up and question.get("follow_up_of") is None and doc.get("follow_ups_used", 0) < MAX_FOLLOW_UPS:
            follow = {"id": f"q{len(questions) + 1}", "text": draft.follow_up, "topic": question["topic"], "strong_answer_covers": [], "follow_up_of": question["id"]}
            questions.append(follow)
        entry = {"question_id": question["id"], "answer": data.answer, "dimensions": [d.model_dump() for d in dims], "overall_percent": overall,
                 "strengths": strengths, "improvements": improvements, "at": utcnow()}
        saved = await self._sessions.set(user_id, doc["_id"], {"answers": [*doc["answers"], entry], "questions": questions,
                                                               "follow_ups_used": doc.get("follow_ups_used", 0) + (1 if follow else 0)},
                                         expect={"status": "in_progress", "follow_ups_used": doc.get("follow_ups_used", 0)})
        if not saved:
            raise LearningConflictError("The interview changed at the same time. Send that answer again.")
        return k.AnswerEvalOut(question_id=question["id"], dimensions=dims, overall_percent=overall, strengths=strengths, improvements=improvements,
                               follow_up={"id": follow["id"], "text": follow["text"]} if follow else None)

    async def finish(self, user_id: ObjectId, ref: str) -> k.InterviewOut:
        doc = await self.get(user_id, ref)
        if doc["status"] == "completed":
            return self.view(doc)
        if not doc["answers"]:
            raise ToolValidationError("Answer at least one question before finishing.")
        totals: dict[str, list[int]] = {}
        for a in doc["answers"]:
            for d in a["dimensions"]:
                totals.setdefault(d["dimension"], []).append(d["score"])
        per_dim = {name: round(sum(v) / len(v), 2) for name, v in totals.items()}
        overall = round(sum(a["overall_percent"] for a in doc["answers"]) / len(doc["answers"]), 1)
        weakest = min(per_dim, key=per_dim.get) if per_dim else None
        summary = {"overall_percent": overall, "dimension_averages": per_dim, "weakest_dimension": weakest, "answered": len(doc["answers"]),
                   "questions": len(doc["questions"]), "unanswered": len(doc["questions"]) - len(doc["answers"]),
                   "note": "Practice feedback computed from your answers. It is not an employer's assessment and predicts nothing about hiring."}
        if not await self._sessions.set(user_id, doc["_id"], {"status": "completed", "summary": summary, "finished_at": utcnow()}, expect={"status": "in_progress"}):
            return self.view(await self.get(user_id, ref))
        return self.view(await self.get(user_id, ref))
