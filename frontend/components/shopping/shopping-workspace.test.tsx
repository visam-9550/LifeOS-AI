import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ShoppingWorkspace } from "@/components/shopping/shopping-workspace";
import { getResearchStatus } from "@/services/research";
import { addShoppingItem, listShopping, searchProducts, updateShoppingItem } from "@/services/shopping";

vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));
vi.mock("@/services/research", () => ({ getResearchStatus: vi.fn() }));
vi.mock("@/services/shopping", () => ({
  listShopping: vi.fn(), addShoppingItem: vi.fn(), updateShoppingItem: vi.fn(), deleteShoppingItem: vi.fn(), clearBought: vi.fn(), searchProducts: vi.fn(),
}));

const item = { id: "i1", name: "Wireless mouse", quantity: 2, notes: "Logitech", url: null, price: null, status: "open" as const, created_at: "2026-12-01T00:00:00Z", bought_at: null };

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(listShopping).mockResolvedValue({ items: [item], open: 1, bought: 0 });
  vi.mocked(getResearchStatus).mockResolvedValue({ available: true, provider: "openai", note: "" });
  vi.mocked(addShoppingItem).mockResolvedValue({ added: [item], already: [] });
});

describe("ShoppingWorkspace", () => {
  it("shows the list, adds items and ticks them off", async () => {
    vi.mocked(updateShoppingItem).mockResolvedValue({ ...item, status: "bought" });
    const user = userEvent.setup();
    render(<ShoppingWorkspace />);
    expect(await screen.findByText("Wireless mouse")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Add an item"), "2 notebooks{Enter}");
    expect(addShoppingItem).toHaveBeenCalledWith({ name: "2 notebooks" });
    await user.click(screen.getByRole("checkbox", { name: "Mark Wireless mouse as bought" }));
    expect(updateShoppingItem).toHaveBeenCalledWith("i1", { status: "bought" });
  });

  it("searches products and saves one with its price and link", async () => {
    vi.mocked(searchProducts).mockResolvedValue({ query: "running shoes", sources: [], notes: ["Prices vary."], products: [
      { name: "ASICS Jolt 4", price: "Rs 2,799", why: "Cushioned", specs: ["Neutral"], source_n: 1, url: "https://shoes.example/a", source: "shoes.example" },
      { name: "Nike Revolution 7", price: null, why: "", specs: [], source_n: 2, url: null, source: null },
    ] });
    const user = userEvent.setup();
    render(<ShoppingWorkspace />);
    await user.type(await screen.findByLabelText("What are you looking for?"), "running shoes");
    await user.type(screen.getByLabelText("Budget"), "Rs 3000");
    await user.click(screen.getByRole("button", { name: "Search" }));
    expect(searchProducts).toHaveBeenCalledWith("running shoes", "Rs 3000");
    expect(await screen.findByText("Price not shown")).toBeInTheDocument();
    await user.click(screen.getAllByRole("button", { name: "Add to list" })[0]);
    expect(addShoppingItem).toHaveBeenCalledWith({ name: "ASICS Jolt 4", price: "Rs 2,799", url: "https://shoes.example/a" });
  });

  it("explains when product search isn't available but keeps the list", async () => {
    vi.mocked(getResearchStatus).mockResolvedValue({ available: false, provider: null, note: "" });
    render(<ShoppingWorkspace />);
    expect(await screen.findByText(/Product search needs web search/)).toBeInTheDocument();
    expect(screen.getByLabelText("Add an item")).toBeInTheDocument();
  });
});
