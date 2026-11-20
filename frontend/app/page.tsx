import { cookies } from "next/headers";
import { redirect } from "next/navigation";

// `logged_in` is only a UX hint; the backend still enforces authentication on every API call.
export default async function Home() {
  const store = await cookies();
  redirect(store.has("logged_in") ? "/dashboard" : "/login");
}
