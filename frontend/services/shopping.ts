import { apiJson } from "@/services/api-client";

export interface ShoppingItem {
  id: string;
  name: string;
  quantity: number;
  notes: string | null;
  url: string | null;
  price: string | null;
  status: "open" | "bought";
  created_at: string;
  bought_at: string | null;
}

export interface Product {
  name: string;
  price: string | null;
  why: string;
  specs: string[];
  source_n: number | null;
  url: string | null;
  source: string | null;
}

export interface ProductSearch {
  query: string;
  products: Product[];
  sources: { n: number; title: string; url: string; domain: string }[];
  notes: string[];
}

export function listShopping(signal?: AbortSignal): Promise<{ items: ShoppingItem[]; open: number; bought: number }> {
  return apiJson(`/shopping/items`, { query: { status: "all" }, signal });
}
export function addShoppingItem(body: { name: string; quantity?: number; notes?: string | null; url?: string | null; price?: string | null }):
  Promise<{ added: ShoppingItem[]; already: string[] }> {
  return apiJson(`/shopping/items`, { method: "POST", body });
}
export function updateShoppingItem(id: string, patch: Partial<Pick<ShoppingItem, "name" | "quantity" | "notes" | "status" | "price">>): Promise<ShoppingItem> {
  return apiJson(`/shopping/items/${id}`, { method: "PATCH", body: patch });
}
export function deleteShoppingItem(id: string): Promise<void> {
  return apiJson(`/shopping/items/${id}`, { method: "DELETE" });
}
export function clearBought(): Promise<{ removed: number }> {
  return apiJson(`/shopping/items/clear-bought`, { method: "POST" });
}
/** Live web search for products. Prices appear only when a source states them. */
export function searchProducts(query: string, maxPrice?: string): Promise<ProductSearch> {
  return apiJson(`/shopping/search`, { method: "POST", body: { query, max_price: maxPrice || null } });
}
