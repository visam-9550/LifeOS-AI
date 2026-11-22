"""Learning documents (RAG library), retrieval search and the AI tutor."""
from bson import ObjectId
from fastapi import APIRouter, Depends, File, Form, Response, UploadFile

from app.core.errors import DocumentError, ToolValidationError
from app.dependencies.auth import current_user, get_container, rate_limit_by_user
from app.dependencies.container import Container
from app.models.user import User
from app.schemas import learning_rag as g
from app.services.refs import is_object_id

router = APIRouter(prefix="/learning", tags=["learning"])
LLM = [Depends(rate_limit_by_user("execution"))]


@router.post("/documents", response_model=g.DocumentOut, status_code=201, dependencies=LLM)
async def upload_document(file: UploadFile = File(...), title: str | None = Form(None, max_length=120), user: User = Depends(current_user),
                          container: Container = Depends(get_container)) -> g.DocumentOut:
    """Multipart upload of a text/Markdown/code file. It is validated, chunked, embedded and stored privately for you."""
    svc = container.learning.documents
    data = await file.read(container.settings.rag_max_upload_bytes + 1)  # never read more than one byte past the limit
    if not file.filename:
        raise DocumentError("The file has no name.")
    return svc.view(await svc.upload(user.id, file.filename, data, title))


@router.get("/documents", response_model=g.DocumentListOut)
async def list_documents(user: User = Depends(current_user), container: Container = Depends(get_container)) -> g.DocumentListOut:
    svc = container.learning.documents
    return g.DocumentListOut(items=[svc.view(d) for d in await svc.list_all(user.id)])


@router.post("/documents/search", response_model=g.SearchOut, dependencies=LLM)
async def search_documents(payload: g.SearchIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> g.SearchOut:
    """Retrieval only (no model answer): shows exactly what the tutor would be given for this question."""
    ids = None
    if payload.document_ids is not None:
        if not all(is_object_id(i) for i in payload.document_ids):
            raise ToolValidationError("One of the document ids is not valid.")
        ids = [ObjectId(i) for i in payload.document_ids]
    res = await container.learning.retriever.retrieve(user.id, payload.query, document_ids=ids, k=payload.k)
    hits = [g.HitOut(n=h.n, chunk_id=h.chunk_id, document_id=h.document_id, title=h.title, section=h.section, text=h.text[:1500], score=h.score,
                     vector_score=h.vector_score, lexical_score=h.lexical_score) for h in res.hits]
    note = "Searched only your own indexed documents."
    if res.stale_documents:
        note += f" {res.stale_documents} document(s) were indexed with another embedding model and need a re-index."
    return g.SearchOut(hits=hits, excluded_suspicious=res.excluded_suspicious, indexed_documents=res.indexed_documents,
                       stale_documents=res.stale_documents, note=note)


@router.get("/documents/{document_id}", response_model=g.DocumentOut)
async def get_document(document_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> g.DocumentOut:
    svc = container.learning.documents
    return svc.view(await svc.get(user.id, document_id))


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(document_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> Response:
    await container.learning.documents.delete(user.id, document_id)
    return Response(status_code=204)


@router.post("/documents/{document_id}/reindex", response_model=g.DocumentOut, dependencies=LLM)
async def reindex_document(document_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> g.DocumentOut:
    svc = container.learning.documents
    return svc.view(await svc.reindex(user.id, document_id))


@router.post("/tutor", response_model=g.TutorOut, dependencies=LLM)
async def tutor(payload: g.TutorIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> g.TutorOut:
    return await container.learning.tutor.ask(user.id, payload)


@router.get("/tutor/sessions")
async def tutor_sessions(user: User = Depends(current_user), container: Container = Depends(get_container)) -> dict:
    return {"items": await container.learning.tutor.list_sessions(user.id)}


@router.get("/tutor/sessions/{session_id}", response_model=g.TutorSessionOut)
async def tutor_session(session_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> g.TutorSessionOut:
    return await container.learning.tutor.get_session(user.id, session_id)
