import { apiJson } from "@/services/api-client";
import type { Execution } from "@/types";

const X = "/executions";
const enc = encodeURIComponent;

export function getExecution(id: string, signal?: AbortSignal): Promise<Execution> {
  return apiJson<Execution>(`${X}/${enc(id)}`, { signal });
}
/** Approves exactly the plan that was shown: the server refuses if the plan changed since (`planHash`). */
export function confirmExecution(id: string, planHash: string): Promise<Execution> {
  return apiJson<Execution>(`${X}/${enc(id)}/confirm`, { method: "POST", body: { plan_hash: planHash } });
}
export function cancelExecution(id: string): Promise<Execution> {
  return apiJson<Execution>(`${X}/${enc(id)}/cancel`, { method: "POST" });
}
