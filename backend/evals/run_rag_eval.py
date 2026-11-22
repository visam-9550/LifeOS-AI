"""Retrieval quality on the golden dataset (evals/rag_golden.json).

    python -m evals.run_rag_eval                 # offline hash embedder (lexical only): checks the pipeline, not semantic quality
    python -m evals.run_rag_eval --embedder openai   # real embeddings via your configured key: measures semantic retrieval

It ingests the golden documents into an in-memory Qdrant, runs every question, and prints precision@k, recall@k, hit rate and MRR, plus
whether unanswerable questions correctly return nothing. Exit code 1 if a target is missed. Nothing is written to your databases.
"""
import argparse
import asyncio
import json
import tempfile
from pathlib import Path

from bson import ObjectId

from app.core.config import get_settings
from app.learning.rag import evaluation as ev
from app.learning.rag.embeddings import build_embedder
from app.learning.rag.retriever import Retriever
from app.learning.rag.vector_store import QdrantStore
from app.repositories.owned import OwnedRepository
from app.services.learning.document_service import DocumentService
from app.storage import LocalFileStore
from tests.fakes.fake_mongo import FakeDatabase

TARGETS = {"recall_at_k": 0.9, "hit_rate": 0.9, "mrr": 0.8}


async def main(embedder_name: str, k: int) -> int:
    golden = json.loads((Path(__file__).parent / "rag_golden.json").read_text(encoding="utf-8"))
    base = get_settings() if embedder_name == "openai" else get_settings().model_copy()
    settings = base.model_copy(update={"embedding_provider": embedder_name, "qdrant_path": ":memory:", "qdrant_url": None})
    embedder, store, db = build_embedder(settings), QdrantStore(settings), FakeDatabase()
    docs, chunks = OwnedRepository(db.learning_documents), OwnedRepository(db.learning_chunks)
    with tempfile.TemporaryDirectory() as tmp:
        service = DocumentService(settings, docs, chunks, LocalFileStore(tmp), embedder, store)
        retriever = Retriever(settings, embedder, store, docs, chunks)
        user = ObjectId()
        for d in golden["documents"]:
            doc = await service.upload(user, f"{d['id']}.md", d["text"].encode(), d["title"])
            assert doc["status"] == "indexed", doc
        scores = []
        for q in golden["questions"]:
            hits = (await retriever.retrieve(user, q["q"], k=k)).hits
            scores.append(ev.score_question(q["q"], [h.text for h in hits], q["evidence"]))
        false_hits = [q for q in golden["unanswerable"] if (await retriever.retrieve(user, q, k=k)).hits]
    await store.close()
    report = ev.summarize(scores)
    print(f"embedder={embedder.model_version}  k={k}  questions={len(scores)}")
    print(f"precision@{k}={report.precision_at_k}  recall@{k}={report.recall_at_k}  hit_rate={report.hit_rate}  mrr={report.mrr}")
    print(f"unanswerable questions that wrongly returned context: {len(false_hits)} of {len(golden['unanswerable'])}")
    for s in report.questions:
        flag = "ok " if s.first_relevant_rank else "MISS"
        print(f"  {flag} rank={s.first_relevant_rank}  {s.question}")
    failed = [name for name, target in TARGETS.items() if getattr(report, name) < target] + (["unanswerable"] if false_hits else [])
    print("PASS" if not failed else f"BELOW TARGET: {', '.join(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--embedder", choices=["hash", "openai"], default="hash")
    parser.add_argument("-k", type=int, default=3)
    args = parser.parse_args()
    raise SystemExit(asyncio.run(main(args.embedder, args.k)))
