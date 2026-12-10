import { NextResponse, type NextRequest } from "next/server";

/**
 * Edge routing guard (Next 16 `proxy`, formerly `middleware`).
 * Uses the readable `logged_in` hint cookie purely for redirects/UX — it is NOT security.
 * Every API call is authenticated by the backend via HttpOnly cookies.
 */
export function proxy(request: NextRequest) {
  const { pathname, searchParams } = request.nextUrl;
  const loggedIn = request.cookies.has("logged_in");
  const isAuthPage = pathname === "/login" || pathname === "/register";

  if (!loggedIn && !isAuthPage && pathname !== "/forgot-password") {
    const url = request.nextUrl.clone();
    url.pathname = "/login";
    url.search = "";
    return NextResponse.redirect(url);
  }
  // `expired=1` means the client found the session dead; don't bounce back into the app.
  if (loggedIn && isAuthPage && searchParams.get("expired") !== "1") {
    const url = request.nextUrl.clone();
    url.pathname = "/dashboard";
    url.search = "";
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

export const config = {
  // Every signed-in section (keep in step with components/layout/nav-items.ts) plus the auth pages.
  matcher: ["/dashboard/:path*", "/assistant/:path*", "/planner/:path*", "/calendar/:path*", "/finance/:path*", "/learning/:path*", "/email/:path*",
            "/research/:path*", "/shopping/:path*", "/settings/:path*", "/login", "/register", "/forgot-password"],
};
