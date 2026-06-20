import { apiFetch } from "@/lib/api/client";
import type { AuthTokenResponse } from "@/lib/api/types";

/**
 * Exchanges credentials for a DRF auth token.
 *
 * The backend user model uses email as its identifier, but DRF's
 * `obtain_auth_token` serializer field is named `username`, so the email value
 * is sent under the `username` key.
 */
export async function login(
  email: string,
  password: string,
): Promise<string> {
  const data = await apiFetch<AuthTokenResponse>("/api/auth-token/", {
    method: "POST",
    body: { username: email, password },
    auth: false,
  });
  return data.token;
}
