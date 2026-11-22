"""Learning profile business logic.

Rules: nothing is invented (every entry comes from the user); self-reported levels and assessment-verified levels are kept apart
and this service can never set a verified level; every change is recorded in a capped history; writes are compare-and-set on a
version so two concurrent edits cannot silently overwrite each other.
"""
from typing import Any
from uuid import uuid4

from bson import ObjectId

from app.core.errors import ProfileConflictError, ProfileExistsError, ProfileNotFoundError, ToolValidationError
from app.models.learning import LearningProfile
from app.repositories.learning_repository import LearningProfileRepository
from app.schemas import learning_profile as s
from app.utils.time import utcnow

RETRIES = 4


def _entry(kind: str, detail: str) -> dict[str, Any]:
    return {"at": utcnow(), "kind": kind, "detail": detail}


def _merge_prefs(current: dict[str, Any], incoming: s.PreferencesIn) -> dict[str, Any]:
    merged = dict(current)
    for field in incoming.model_fields_set:
        value = getattr(incoming, field)
        if value is None or value == []:
            merged.pop(field, None)
        else:
            merged[field] = value
    return merged


def _find(items: list[dict[str, Any]], ref: str, title_field: str, noun: str) -> dict[str, Any]:
    ref_l = s.clean(ref).lower()
    exact = [i for i in items if i.get("id") == ref.strip() or i[title_field].lower() == ref_l]
    found = exact or [i for i in items if ref_l in i[title_field].lower()]
    if not found:
        raise ToolValidationError(f"I could not find a {noun} matching '{ref}'.")
    if len(found) > 1:
        raise ToolValidationError(f"More than one {noun} matches '{ref}': " + ", ".join(i[title_field] for i in found[:5]) + ". Be more specific.")
    return found[0]


def apply_patch(profile: LearningProfile, patch: s.ProfilePatchIn) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Pure function: the fields to store and the history entries they produce. Raises ToolValidationError on bad input."""
    now = utcnow()
    changes: dict[str, Any] = {}
    log: list[dict[str, Any]] = []

    if patch.clear_experience_level and patch.experience_level is not None:
        raise ToolValidationError("Set or clear the experience level, not both.")
    if patch.clear_experience_level and profile.experience_level is not None:
        changes["experience_level"] = None
        log.append(_entry("experience_cleared", "Experience level removed"))
    elif patch.experience_level and patch.experience_level != profile.experience_level:
        changes["experience_level"] = patch.experience_level
        log.append(_entry("experience_changed", f"Experience level: {patch.experience_level}"))

    if patch.target_roles is not None:
        roles = list(dict.fromkeys(s.clean(r) for r in patch.target_roles))
        if roles != profile.target_roles:
            changes["target_roles"] = roles
            log.append(_entry("roles_changed", "Target roles: " + (", ".join(roles) or "none")))

    if patch.preferences is not None:
        merged = _merge_prefs(profile.preferences, patch.preferences)
        if merged != profile.preferences:
            changes["preferences"] = merged
            log.append(_entry("preferences_changed", "Preferences updated"))

    skills = [dict(x) for x in profile.skills]
    by_key = {x["key"]: x for x in skills}
    skills_changed = False
    for item in patch.skills:
        key = s.skill_key(item.name)
        existing = by_key.get(key)
        if existing is None:
            row = {"key": key, "name": s.clean(item.name), "self_reported_level": item.level, "verified_level": None, "evidence_count": 0,
                   "last_assessed_at": None, "added_at": now, "updated_at": now}
            skills.append(row)
            by_key[key] = row
            log.append(_entry("skill_added", row["name"] + (f" ({item.level}, self-reported)" if item.level else "")))
            skills_changed = True
        elif item.level and item.level != existing.get("self_reported_level"):
            existing["self_reported_level"], existing["updated_at"] = item.level, now
            log.append(_entry("skill_updated", f"{existing['name']}: {item.level} (self-reported)"))
            skills_changed = True
    for name in patch.remove_skills:
        key = s.skill_key(name)
        if key not in by_key:
            raise ToolValidationError(f"'{name}' is not in your skills.")
        removed = by_key.pop(key)
        skills = [x for x in skills if x["key"] != key]
        log.append(_entry("skill_removed", f"{removed['name']} removed (assessment history is kept)"))
        skills_changed = True
    if skills_changed:
        if len(skills) > s.MAX_SKILLS:
            raise ToolValidationError(f"A profile can hold up to {s.MAX_SKILLS} skills.")
        changes["skills"] = skills

    courses = list(profile.courses)
    for c in patch.add_courses:
        if any(x["title"].lower() == s.clean(c.title).lower() for x in courses):
            continue  # the same course twice is not a new fact
        courses.append({"id": uuid4().hex, "title": s.clean(c.title), "completed_on": c.completed_on, "added_at": now})
        log.append(_entry("course_added", s.clean(c.title)))
    for ref in patch.remove_courses:
        gone = _find(courses, ref, "title", "course")
        courses = [x for x in courses if x["id"] != gone["id"]]
        log.append(_entry("course_removed", gone["title"]))
    if courses != profile.courses:
        if len(courses) > s.MAX_COURSES:
            raise ToolValidationError(f"A profile can hold up to {s.MAX_COURSES} courses.")
        changes["courses"] = courses

    projects = list(profile.projects)
    for p in patch.add_projects:
        if any(x["name"].lower() == s.clean(p.name).lower() for x in projects):
            continue
        projects.append({"id": uuid4().hex, "name": s.clean(p.name), "description": p.description, "technologies": p.technologies,
                         "added_at": now})
        log.append(_entry("project_added", s.clean(p.name)))
    for ref in patch.remove_projects:
        gone = _find(projects, ref, "name", "project")
        projects = [x for x in projects if x["id"] != gone["id"]]
        log.append(_entry("project_removed", gone["name"]))
    if projects != profile.projects:
        if len(projects) > s.MAX_PROJECTS:
            raise ToolValidationError(f"A profile can hold up to {s.MAX_PROJECTS} projects.")
        changes["projects"] = projects

    if log:
        changes["history"] = [*profile.history, *log][-s.MAX_HISTORY:]
    return changes, log


def _as_patch(data: s.ProfileCreateIn) -> s.ProfilePatchIn:
    return s.ProfilePatchIn(experience_level=data.experience_level, target_roles=data.target_roles or None, preferences=data.preferences,
                            skills=data.skills, add_courses=data.courses, add_projects=data.projects)


class ProfileService:
    def __init__(self, profiles: LearningProfileRepository) -> None:
        self._profiles = profiles

    async def get(self, user_id: ObjectId) -> LearningProfile:
        profile = await self._profiles.get(user_id)
        if profile is None:
            raise ProfileNotFoundError()
        return profile

    async def maybe_get(self, user_id: ObjectId) -> LearningProfile | None:
        return await self._profiles.get(user_id)

    async def create(self, user_id: ObjectId, data: s.ProfileCreateIn) -> LearningProfile:
        """Exactly one profile per user. Contents go through the same rules as an update, validated BEFORE anything is stored."""
        blank = LearningProfile(_id=ObjectId(), user_id=user_id, created_at=utcnow(), updated_at=utcnow())
        changes, _ = apply_patch(blank, _as_patch(data)) if data.model_fields_set else ({}, [])
        history = [_entry("profile_created", "Profile created"), *changes.pop("history", [])]
        created = await self._profiles.create(user_id, {**changes, "history": history})
        if created is None:
            raise ProfileExistsError()
        return created

    async def update(self, user_id: ObjectId, patch: s.ProfilePatchIn) -> LearningProfile:
        for _ in range(RETRIES):
            profile = await self.get(user_id)
            changes, _ = apply_patch(profile, patch)
            if not changes:
                return profile
            saved = await self._profiles.save(profile, changes)
            if saved is not None:
                return saved
        raise ProfileConflictError()

    async def upsert(self, user_id: ObjectId, patch: s.ProfilePatchIn) -> tuple[LearningProfile, bool]:
        """Chat convenience: create the profile on the first write. Returns (profile, created)."""
        if await self._profiles.get(user_id) is None:
            if patch.remove_skills or patch.remove_courses or patch.remove_projects or patch.clear_experience_level:
                raise ProfileNotFoundError()  # nothing exists to remove from
            try:
                data = s.ProfileCreateIn(experience_level=patch.experience_level, target_roles=patch.target_roles or [],
                                         preferences=patch.preferences, skills=patch.skills, courses=patch.add_courses,
                                         projects=patch.add_projects)
                return await self.create(user_id, data), True
            except ProfileExistsError:
                pass  # lost a race with another request: continue as a normal update
        return await self.update(user_id, patch), False


class AssessmentRecorder:
    """Writes assessment outcomes into the profile. Only this path can set `verified_level`; it never touches self-reported data."""

    def __init__(self, profiles: LearningProfileRepository) -> None:
        self._profiles = profiles

    async def record(self, user_id: ObjectId, skill_name: str, *, level: str | None, evidence_count: int, confidence: str,
                     gaps: list[dict[str, Any]], detail: str) -> str | None:
        """Returns the previous verified level. Creates the profile if the user has none yet."""
        key = s.skill_key(skill_name)
        for _ in range(RETRIES):
            profile = await self._profiles.get(user_id)
            if profile is None:
                profile = await self._profiles.create(user_id, {"history": [_entry("profile_created", "Profile created by an assessment")]}) \
                    or await self._profiles.get(user_id)
                if profile is None:
                    continue
            now = utcnow()
            skills = [dict(x) for x in profile.skills]
            row = next((x for x in skills if x["key"] == key), None)
            if row is None:
                row = {"key": key, "name": s.clean(skill_name), "self_reported_level": None, "verified_level": None, "evidence_count": 0,
                       "last_assessed_at": None, "added_at": now, "updated_at": now}
                skills.append(row)
            previous = row.get("verified_level")
            row.update(verified_level=level, evidence_count=evidence_count, last_assessed_at=now, updated_at=now)
            if previous != level:
                row["level_history"] = [*row.get("level_history", []), {"at": now, "level": level, "evidence_count": evidence_count,
                                                                       "confidence": confidence}][-50:]
            other_gaps = [g for g in profile.knowledge_gaps if g.get("skill_key") != key]
            new_gaps = [{"skill": s.clean(skill_name), "skill_key": key, "updated_at": now, **g} for g in gaps]
            history = [*profile.history, _entry("assessment", detail)][-s.MAX_HISTORY:]
            saved = await self._profiles.save(profile, {"skills": skills, "knowledge_gaps": [*other_gaps, *new_gaps], "history": history})
            if saved is not None:
                return previous
        raise ProfileConflictError()
