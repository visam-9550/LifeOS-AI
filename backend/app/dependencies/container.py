"""Composition root: builds every repository/service once and exposes them via FastAPI dependencies."""
from dataclasses import dataclass

from app.agents.supervisor.intent_classifier import IntentClassifier
from app.agents.supervisor.response_generator import ResponseGenerator
from app.core.config import Settings
from app.core.database import Database
from app.graphs.assistant_graph import build_assistant_graph
from app.graphs.nodes import AssistantNodes
from app.middleware.rate_limit import RateLimiter
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.message_repository import MessageRepository
from app.repositories.session_repository import SessionRepository
from app.repositories.user_repository import UserRepository
from app.services.assistant_service import AssistantService
from app.services.auth_service import AuthService
from app.services.context_service import ContextService
from app.services.conversation_service import ConversationService
from app.services.llm_service import LLMProvider, build_llm_service
from app.services.title_service import TitleService
from app.services.user_service import UserService


@dataclass
class Container:
    settings: Settings
    db: Database
    llm: LLMProvider
    rate_limiter: RateLimiter
    users: UserRepository
    sessions: SessionRepository
    auth_service: AuthService
    user_service: UserService
    conversation_service: ConversationService
    assistant_service: AssistantService
    title_service: TitleService


def build_container(settings: Settings, db: Database, llm: LLMProvider | None = None) -> Container:
    llm = llm or build_llm_service(settings)
    users, sessions = UserRepository(db), SessionRepository(db)
    conversations, messages = ConversationRepository(db), MessageRepository(db)
    context = ContextService(settings, messages, conversations, llm)
    classifier = IntentClassifier(llm)
    titles = TitleService(llm, conversations)
    nodes = AssistantNodes(users=users, context=context, classifier=classifier, responder=ResponseGenerator(llm),
                           messages=messages, conversations=conversations)
    assistant = AssistantService(settings=settings, conversations=conversations, messages=messages, context=context,
                                 classifier=classifier, graph=build_assistant_graph(nodes), titles=titles)
    return Container(settings=settings, db=db, llm=llm, rate_limiter=RateLimiter(settings.rate_limit_enabled),
                     users=users, sessions=sessions, auth_service=AuthService(settings, users, sessions),
                     user_service=UserService(users),
                     conversation_service=ConversationService(conversations, messages),
                     assistant_service=assistant, title_service=titles)
