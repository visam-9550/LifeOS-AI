"""The Module 4 services in one place, so the container, API and tool layers share one wiring point."""
from dataclasses import dataclass
from typing import Any

from app.services.learning.assessment_service import AssessmentService
from app.services.learning.profile_service import ProfileService


@dataclass
class LearningSuite:
    profile: ProfileService
    assessments: AssessmentService
    # Later phases add their services below (all optional until built).
    roadmaps: Any = None
    lessons: Any = None
    overview: Any = None
    tutor: Any = None
    documents: Any = None
    retriever: Any = None
    store: Any = None
    coding: Any = None
    projects: Any = None
    adaptive: Any = None
    career: Any = None
    interviews: Any = None
