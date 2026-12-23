export const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";

/** Lets an exam run without a camera. For local development only. */
export const ALLOW_CAMERA_BYPASS = process.env.NEXT_PUBLIC_ALLOW_CAMERA_BYPASS === "true";

const TOKEN_KEY = "hr_token";
export const SIGNED_OUT_EVENT = "hr-signed-out";

export const getAdminToken = () => sessionStorage.getItem(TOKEN_KEY);
export const setAdminToken = (token: string) => sessionStorage.setItem(TOKEN_KEY, token);
export const clearAdminToken = () => sessionStorage.removeItem(TOKEN_KEY);

/** fetch for the HR dashboard: sends the session, and signs out when the server rejects it. */
export async function adminFetch(url: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  const token = getAdminToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(url, { ...init, headers });
  if (response.status === 401) {
    clearAdminToken();
    window.dispatchEvent(new Event(SIGNED_OUT_EVENT));
  }
  return response;
}
