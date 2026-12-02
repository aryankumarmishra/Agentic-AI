export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch("/api" + path, { cache: "no-store", ...init, credentials: "same-origin",
    headers: { ...(init.body && !(init.body instanceof FormData) ? { "Content-Type": "application/json" } : {}), ...init.headers } });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    const message = Array.isArray(error.detail) ? error.detail.map((item: { msg: string }) => item.msg).join(". ") : error.detail;
    throw new ApiError(response.status, message ?? "The workspace service could not complete the request.");
  }
  return response.status === 204 ? undefined as T : await response.json() as T;
}

export function json(method: string, data?: unknown): RequestInit {
  return { method, ...(data === undefined ? {} : { body: JSON.stringify(data) }) };
}

export function message(error: unknown) {
  return error instanceof Error ? error.message : "The request could not be completed.";
}
