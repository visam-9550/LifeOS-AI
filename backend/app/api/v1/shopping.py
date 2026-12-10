"""Shopping list and product search for the Shopping page. Every route is scoped to the signed-in user; nothing is ever bought."""
from typing import Literal

from fastapi import APIRouter, Depends, Response

from app.core.errors import RecordNotFoundError
from app.dependencies.auth import current_user, get_container, rate_limit_by_user
from app.dependencies.container import Container
from app.models.user import User
from app.schemas import shopping as sh
from app.services.research_service import local_today
from app.utils.ids import parse_object_id
from app.utils.time import utcnow

router = APIRouter(prefix="/shopping", tags=["shopping"])


@router.get("/items", response_model=sh.ItemListOut)
async def list_items(status: Literal["open", "bought", "all"] = "all", user: User = Depends(current_user),
                     container: Container = Depends(get_container)) -> sh.ItemListOut:
    return await container.shopping.items(user.id, status)


@router.post("/items", response_model=sh.AddedOut, status_code=201)
async def add_item(payload: sh.ItemIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> sh.AddedOut:
    return await container.shopping.add(user.id, [payload.name], payload.notes, url=payload.url, price=payload.price, quantity=payload.quantity)


@router.patch("/items/{item_id}", response_model=sh.ItemOut)
async def update_item(item_id: str, payload: sh.ItemPatch, user: User = Depends(current_user), container: Container = Depends(get_container)) -> sh.ItemOut:
    return await container.shopping.update(user.id, parse_object_id(item_id), payload)


@router.delete("/items/{item_id}", status_code=204)
async def delete_item(item_id: str, user: User = Depends(current_user), container: Container = Depends(get_container)) -> Response:
    if not await container.shopping.remove_by_id(user.id, parse_object_id(item_id)):
        raise RecordNotFoundError("That item is not on your shopping list.")
    return Response(status_code=204)


@router.post("/items/clear-bought")
async def clear_bought(user: User = Depends(current_user), container: Container = Depends(get_container)) -> dict:
    return {"removed": await container.shopping.clear_bought(user.id)}


@router.post("/search", response_model=sh.ProductSearchOut, dependencies=[Depends(rate_limit_by_user("research"))])
async def search(payload: sh.ProductSearchIn, user: User = Depends(current_user), container: Container = Depends(get_container)) -> sh.ProductSearchOut:
    return await container.shopping.search_products(payload, today=local_today(utcnow(), user.preferences.timezone))
