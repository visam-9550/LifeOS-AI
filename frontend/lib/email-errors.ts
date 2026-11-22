import { ApiError } from "@/services/api-client";

const OAUTH_MESSAGES: Record<string, string> = {
  session_expired: "Your sign-in session expired before Google finished. Please try connecting again.",
  access_denied: "Google access was not granted, so no account was connected. You can try again whenever you like.",
  incomplete: "The Google sign-in did not finish. Please try connecting again.",
  email_oauth_invalid_state: "That sign-in link was not valid or had expired. Please start the connection again from this page.",
  email_scope_missing: "Google did not grant all the permissions needed. Please connect again and keep every requested permission ticked.",
  email_account_unusable: "That Google account cannot be used here. Try a different account.",
};

/** Friendly text for the `?error=<code>` the backend puts on /email after the Google sign-in. Unknown codes get a generic message. */
export function oauthErrorMessage(code: string): string {
  return OAUTH_MESSAGES[code] ?? "Connecting your Google account did not work. Please try again.";
}

export type MailErrorKind = "reauth" | "not_connected" | "other";

/** Classifies a failed mail request so the UI can offer the right next step (Reconnect, or the Accounts tab). */
export function mailErrorKind(error: unknown): MailErrorKind {
  if (!(error instanceof ApiError)) return "other";
  if (error.code === "email_reauth_required") return "reauth";
  if (error.code === "provider_not_connected") return "not_connected";
  return "other";
}
