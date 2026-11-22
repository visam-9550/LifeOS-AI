"""Retrieval and answer-quality metrics for the golden dataset. Pure functions: no I/O, no model calls.

  * precision@k    share of the returned chunks that contain the expected evidence
  * recall@k       share of the expected evidence phrases found among the returned chunks
  * citation       every cited number must belong to a retrieved excerpt, and for answerable questions at least one must be relevant
  * groundedness   share of answer sentences that carry a valid citation (a proxy: it measures citing, not truth)
"""
import re
from dataclasses import dataclass, field

from app.learning.safety import normalize


@dataclass
class QuestionScore:
    question: str
    precision: float
    recall: float
    first_relevant_rank: int | None
    returned: int


@dataclass
class RetrievalReport:
    precision_at_k: float
    recall_at_k: float
    hit_rate: float
    mrr: float
    questions: list[QuestionScore] = field(default_factory=list)


def chunk_has_evidence(chunk_text: str, evidence: list[str]) -> bool:
    text = normalize(chunk_text)
    return any(normalize(e) in text for e in evidence)


def score_question(question: str, chunk_texts: list[str], evidence: list[str]) -> QuestionScore:
    relevant = [chunk_has_evidence(t, evidence) for t in chunk_texts]
    found = {e for e in evidence if any(normalize(e) in normalize(t) for t in chunk_texts)}
    rank = next((i + 1 for i, ok in enumerate(relevant) if ok), None)
    return QuestionScore(question=question, precision=(sum(relevant) / len(relevant)) if relevant else 0.0,
                         recall=len(found) / len(evidence) if evidence else 1.0, first_relevant_rank=rank, returned=len(chunk_texts))


def summarize(scores: list[QuestionScore]) -> RetrievalReport:
    n = len(scores) or 1
    return RetrievalReport(precision_at_k=round(sum(s.precision for s in scores) / n, 4), recall_at_k=round(sum(s.recall for s in scores) / n, 4),
                           hit_rate=round(sum(1 for s in scores if s.first_relevant_rank) / n, 4),
                           mrr=round(sum(1 / s.first_relevant_rank for s in scores if s.first_relevant_rank) / n, 4), questions=scores)


def citation_correct(cited: list[int], retrieved_ns: list[int], relevant_ns: list[int], *, answerable: bool) -> bool:
    if any(n not in retrieved_ns for n in cited):
        return False  # a citation that was never offered to the model
    return bool(set(cited) & set(relevant_ns)) if answerable and cited else True


def groundedness(answer: str) -> float:
    """Fraction of sentences that end with or contain a [n] citation."""
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", answer.strip()) if len(s.split()) >= 4]
    if not sentences:
        return 0.0
    return round(sum(1 for s in sentences if re.search(r"\[\d{1,2}\]", s)) / len(sentences), 4)
