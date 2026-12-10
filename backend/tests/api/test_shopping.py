"""Shopping agent: the list (REST + chat), and product search where prices are kept only when a source states them."""
from app.research.search import SearchHit, SearchResult
from app.schemas.intent import Intent
from app.schemas.shopping import ProductDraft, ProductsDraft
from app.services.shopping_service import _quantity, price_supported
from tests.api.test_assistant import chat
from tests.api.test_execution import plan_for
from tests.conftest import register
from tests.fakes.fake_tools import step

S = Intent.SHOPPING


async def test_list_add_tick_off_remove_and_no_duplicates(authed):
    r = await authed.post("/api/v1/shopping/items", json={"name": "Wireless mouse", "notes": "Logitech", "quantity": 1})
    assert r.status_code == 201 and r.json()["added"][0]["name"] == "Wireless mouse"
    again = (await authed.post("/api/v1/shopping/items", json={"name": "wireless mouse"})).json()
    assert again["added"] == [] and again["already"] == ["Wireless mouse"]
    item = r.json()["added"][0]
    bought = (await authed.patch(f"/api/v1/shopping/items/{item['id']}", json={"status": "bought"})).json()
    assert bought["status"] == "bought" and bought["bought_at"]
    listing = (await authed.get("/api/v1/shopping/items")).json()
    assert (listing["open"], listing["bought"]) == (0, 1)
    assert (await authed.post("/api/v1/shopping/items/clear-bought")).json() == {"removed": 1}
    assert (await authed.delete(f"/api/v1/shopping/items/{item['id']}")).status_code == 404


async def test_the_list_is_private(authed, make_client):
    item = (await authed.post("/api/v1/shopping/items", json={"name": "Milk"})).json()["added"][0]
    other = await make_client()
    await register(other, email="bob@example.com", name="Bob Example")
    assert (await other.get("/api/v1/shopping/items")).json()["items"] == []
    assert (await other.delete(f"/api/v1/shopping/items/{item['id']}")).status_code == 404


async def test_chat_adds_several_items_with_quantities_and_lists_them(authed, llm):
    plan_for(llm, [S], step("s1", "SHOPPING", "ADD_TO_SHOPPING_LIST", items="milk; 2 dozen eggs; 3 notebooks"), action=True)
    body = (await chat(authed, "Add milk, 2 dozen eggs and 3 notebooks to my shopping list")).json()
    assert body["execution"]["status"] == "COMPLETED", body
    assert "  - milk" in body["response"] and "  - 2 dozen eggs" in body["response"] and "  - 3 × notebooks" in body["response"]
    plan_for(llm, [S], step("s1", "SHOPPING", "MARK_BOUGHT", item="milk"), action=True)
    assert (await chat(authed, "I bought the milk")).json()["response"] == "Ticked off 'milk'."
    plan_for(llm, [S], step("s1", "SHOPPING", "GET_SHOPPING_LIST", status="open"), action=False)
    listing = (await chat(authed, "What's on my shopping list?")).json()["response"]
    assert listing.startswith("Your shopping list (2 to buy):") and "milk" not in listing


async def test_product_search_keeps_only_prices_a_source_states(authed, fake_search, llm):
    fake_search.results["best running shoes under Rs 3000 to buy 2026"] = SearchResult(query="q", hits=[
        SearchHit(url="https://shoes.example/asics", title="Best budget running shoes", snippet="ASICS Jolt 4 at Rs 2,799 is great for beginners."),
        SearchHit(url="https://shoes.example/nike", title="Nike Revolution review", snippet="The Nike Revolution 7 has a soft midsole.")])
    llm.generated[ProductsDraft] = ProductsDraft(products=[
        ProductDraft(name="ASICS Jolt 4", price="Rs 2,799", why="Cushioned, under budget", source=1),
        ProductDraft(name="Nike Revolution 7", price="Rs 2,495", why="Soft midsole", source=2),  # price not in any source: dropped
        ProductDraft(name="Invented Shoe", price="Rs 999", source=9),  # unknown source: no link, no price
    ], notes=["Prices vary by store."])
    r = await authed.post("/api/v1/shopping/search", json={"query": "running shoes", "max_price": "Rs 3000"})
    assert r.status_code == 200, r.text
    products = {p["name"]: p for p in r.json()["products"]}
    assert products["ASICS Jolt 4"]["price"] == "Rs 2,799" and products["ASICS Jolt 4"]["url"] == "https://shoes.example/asics"
    assert products["Nike Revolution 7"]["price"] is None and products["Invented Shoe"]["url"] is None
    assert "Prices are shown only when a source states them" in " ".join(r.json()["notes"])


async def test_product_search_needs_a_search_provider(authed):
    r = await authed.post("/api/v1/shopping/search", json={"query": "kettle"})
    assert r.status_code == 503


async def test_chat_product_search_reply_never_offers_to_buy(authed, fake_search, llm):
    llm.generated[ProductsDraft] = ProductsDraft(products=[ProductDraft(name="Logitech M185", why="Reliable", source=1)])
    plan_for(llm, [S], step("s1", "SHOPPING", "SEARCH_PRODUCTS", query="wireless mouse"), action=False)
    body = (await chat(authed, "Find me a wireless mouse")).json()
    assert body["execution"]["status"] == "COMPLETED", body
    assert "1. Logitech M185 — price not shown: Reliable" in body["response"] and "I never buy anything for you." in body["response"]


def test_quantities_and_price_checks():
    assert _quantity("3 notebooks", 1) == (3, "notebooks") and _quantity("2 dozen eggs", 1) == (1, "2 dozen eggs")
    assert _quantity("3 x pens", 1) == (3, "pens") and _quantity("milk", 2) == (2, "milk")
    assert price_supported("Rs 2,799", "now Rs 2799 only") and not price_supported("Rs 2,495", "costs Rs 2,799")
    assert not price_supported(None, "x") and not price_supported("Rs 5", "Rs 5")
