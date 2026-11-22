"""Role requirements and the skill-alignment calculation. Pure and deterministic.

Alignment is an ESTIMATE of how the user's recorded skills compare with a generic requirement list. It is not an employer's
evaluation and says nothing about hiring, salary or placement. Verified (assessed) skills count fully; self-reported ones count half.
"""
from typing import Any

from app.learning.proficiency import LEVELS
from app.learning.safety import normalize

RANK = {lvl: i + 1 for i, lvl in enumerate(LEVELS)}
DISCLAIMER = ("Estimated skill alignment: your recorded skills compared with a generic list of requirements for this role. It is not an employer's "
              "evaluation and does not predict hiring, salary or placement.")

# name, aliases (any of these skills in the profile satisfies it), minimum level, weight (1-5)
def _r(name: str, aliases: list[str], level: str = "intermediate", weight: int = 3) -> dict[str, Any]:
    return {"name": name, "aliases": aliases, "level": level, "weight": weight}


DEFAULT_ROLES: dict[str, list[dict[str, Any]]] = {
    "Backend Developer": [
        _r("A backend language", ["python", "java", "node.js", "nodejs", "go", "golang", "c#", "ruby", "php", "kotlin"], "intermediate", 5),
        _r("REST APIs", ["rest", "rest api", "rest apis", "api design", "fastapi", "flask", "django", "express", "spring"], "intermediate", 4),
        _r("Databases and SQL", ["sql", "postgresql", "postgres", "mysql", "databases", "mongodb"], "intermediate", 4),
        _r("Git", ["git", "github"], "beginner", 2), _r("Testing", ["testing", "pytest", "unit testing", "junit"], "intermediate", 3),
        _r("Docker", ["docker", "containers"], "beginner", 2), _r("System design", ["system design", "architecture"], "beginner", 2)],
    "Full Stack Developer": [
        _r("JavaScript or TypeScript", ["javascript", "typescript", "js", "ts"], "intermediate", 5), _r("A frontend framework", ["react", "vue", "angular", "next.js", "svelte"], "intermediate", 4),
        _r("HTML and CSS", ["html", "css", "html/css", "tailwind"], "intermediate", 3), _r("REST APIs", ["rest", "rest api", "rest apis", "api design", "express", "fastapi"], "intermediate", 4),
        _r("Databases and SQL", ["sql", "postgresql", "mysql", "mongodb", "databases"], "beginner", 3), _r("Git", ["git", "github"], "beginner", 2)],
    "AI Engineer": [
        _r("Python", ["python"], "intermediate", 5), _r("Machine learning", ["machine learning", "ml", "scikit-learn", "sklearn"], "intermediate", 5),
        _r("Deep learning", ["deep learning", "pytorch", "tensorflow", "neural networks"], "intermediate", 4), _r("Data handling", ["pandas", "numpy", "data analysis", "data handling"], "intermediate", 3),
        _r("LLMs", ["llm", "llms", "large language models", "openai api", "prompt engineering"], "intermediate", 3), _r("Deployment", ["docker", "mlops", "deployment"], "beginner", 2)],
    "AI Agent Engineer": [
        _r("Python", ["python"], "intermediate", 5), _r("LLM APIs", ["llm", "llms", "openai api", "anthropic api", "llm apis"], "intermediate", 5),
        _r("Agent frameworks", ["langchain", "langgraph", "llamaindex", "agents", "crewai"], "intermediate", 5), _r("RAG and vector search", ["rag", "vector databases", "qdrant", "embeddings", "retrieval"], "intermediate", 4),
        _r("Prompt engineering", ["prompt engineering", "prompting"], "intermediate", 3), _r("Evaluation and testing", ["evaluation", "testing", "evals", "pytest"], "intermediate", 3),
        _r("APIs", ["fastapi", "rest", "rest apis", "api design"], "intermediate", 3)],
    "Data Engineer": [
        _r("SQL", ["sql", "postgresql", "mysql", "bigquery"], "advanced", 5), _r("Python", ["python"], "intermediate", 4), _r("Data pipelines", ["etl", "elt", "data pipelines", "airflow", "dbt"], "intermediate", 5),
        _r("Distributed processing", ["spark", "pyspark", "kafka", "hadoop"], "intermediate", 3), _r("Cloud platforms", ["aws", "gcp", "azure", "cloud"], "beginner", 3),
        _r("Data modeling", ["data modeling", "data modelling", "warehousing", "dimensional modeling"], "intermediate", 3)],
    "Software Engineer": [
        _r("A programming language", ["python", "java", "javascript", "typescript", "c++", "c#", "go", "rust", "kotlin"], "intermediate", 5),
        _r("Data structures and algorithms", ["data structures", "algorithms", "dsa", "data structures and algorithms"], "intermediate", 4),
        _r("Git", ["git", "github"], "beginner", 2), _r("Testing", ["testing", "unit testing", "pytest", "junit"], "intermediate", 3),
        _r("System design", ["system design", "architecture"], "beginner", 3), _r("Databases and SQL", ["sql", "databases", "postgresql", "mysql"], "beginner", 3)],
}


def all_roles(custom: list[dict[str, Any]] | None = None) -> dict[str, list[dict[str, Any]]]:
    roles = {k: list(v) for k, v in DEFAULT_ROLES.items()}
    for c in custom or []:
        roles[c["name"]] = [{"name": r["name"], "aliases": [normalize(a) for a in r.get("aliases", [])] or [normalize(r["name"])],
                             "level": r["level"], "weight": r["weight"]} for r in c["requirements"]]
    return roles


def find_role(name: str, custom: list[dict[str, Any]] | None = None) -> tuple[str, list[dict[str, Any]]] | None:
    wanted = normalize(name)
    roles = all_roles(custom)
    for k, v in roles.items():
        if normalize(k) == wanted:
            return k, v
    matches = [(k, v) for k, v in roles.items() if wanted and wanted in normalize(k)]
    return matches[0] if len(matches) == 1 else None


def _match(req: dict[str, Any], skills: list[dict[str, Any]]) -> tuple[str | None, str, str | None]:
    """Best skill for a requirement: (level, source, skill name). Verified evidence ALWAYS beats a self-report (even a higher one)."""
    names = {normalize(req["name"]), *(normalize(a) for a in req["aliases"])}
    best: tuple[int, str | None, str, str | None] = (0, None, "none", None)
    best_key = (False, 0)
    for s in skills:
        if s["key"] not in names:
            continue
        for level, source in ((s.get("verified_level"), "verified"), (s.get("self_reported_level"), "self_reported")):
            if level and (source == "verified", RANK[level]) > best_key:
                best_key = (source == "verified", RANK[level])
                best = (RANK[level], level, source, s["name"])
    return best[1], best[2], best[3]


def alignment(requirements: list[dict[str, Any]], skills: list[dict[str, Any]]) -> dict[str, Any]:
    rows, total, earned, verified_part = [], 0.0, 0.0, 0.0
    for req in requirements:
        level, source, matched = _match(req, skills)
        need, have = RANK[req["level"]], RANK.get(level or "", 0)
        if have >= need:
            status, credit = ("verified_meets", 1.0) if source == "verified" else ("self_reported_meets", 0.5)
        elif have:
            status = "below_verified" if source == "verified" else "below_self_reported"
            credit = (have / need) * (0.6 if source == "verified" else 0.3)
        else:
            status, credit = "missing", 0.0
        w = req["weight"]
        total += w
        earned += credit * w
        verified_part += (credit * w) if source == "verified" else 0
        rows.append({"requirement": req["name"], "needed_level": req["level"], "your_level": level, "source": source, "matched_skill": matched,
                     "status": status, "weight": w, "steps_to_target": max(0, need - have)})
    pct = round(100 * earned / total, 1) if total else 0.0
    return {"alignment_percent": pct, "verified_percent": round(100 * verified_part / total, 1) if total else 0.0, "requirements": rows,
            "met": sum(1 for r in rows if r["status"] in ("verified_meets", "self_reported_meets")), "total": len(rows), "disclaimer": DISCLAIMER}


def roadmap_steps(result: dict[str, Any]) -> list[dict[str, Any]]:
    """Gaps ordered by importance (weight x distance). Self-reported-only skills get 'verify', real gaps get 'learn'."""
    steps = []
    for r in result["requirements"]:
        if r["status"] == "verified_meets":
            continue
        action = "verify" if r["status"] == "self_reported_meets" else "learn"
        steps.append({"requirement": r["requirement"], "action": action, "from_level": r["your_level"], "to_level": r["needed_level"],
                      "priority": r["weight"] * (1 if action == "verify" else max(1, r["steps_to_target"]) + 1), "weight": r["weight"],
                      "why": ("You list this skill but no assessment has verified it yet." if action == "verify" else
                              f"Needed at {r['needed_level']} level; you are at {r['your_level'] or 'no recorded level'}.")})
    return sorted(steps, key=lambda s: s["priority"], reverse=True)
