"use client";

import type {
  Feedback,
  FeedbackUpsert,
  Preferences,
  PreferencesUpdate,
  PromptPreset,
  PromptPresetCreate,
  PromptPresetUpdate,
  SSEEvent,
  Thread,
  ThreadCreate,
  ThreadDetail,
  ThreadUpdate,
} from "@/types/api";
import { getSupabaseClient } from "@/lib/supabase";
import { parseSseStream } from "@/lib/sse";

const API_BASE_URL = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000").replace(
  /\/$/,
  "",
);

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function redirectToLogin(): void {
  if (typeof window !== "undefined" && window.location.pathname !== "/login") {
    window.dispatchEvent(new Event("ai-chat:unauthorized"));
  }
}

async function authHeaders(init: RequestInit): Promise<Headers> {
  const supabase = getSupabaseClient();
  if (!supabase) {
    throw new Error("Supabase is not configured. Set the frontend environment variables.");
  }

  const { data, error } = await supabase.auth.getSession();
  if (error) throw new Error(`Could not read the Supabase session: ${error.message}`);

  const accessToken = data.session?.access_token;
  if (!accessToken) {
    redirectToLogin();
    throw new ApiError("Your session has expired. Sign in again.", 401);
  }

  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${accessToken}`);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  return headers;
}

async function checkedFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = await authHeaders(init);
  const response = await fetch(`${API_BASE_URL}/api/v1${path}`, { ...init, headers });
  if (response.status === 401) redirectToLogin();
  return response;
}

async function errorFromResponse(response: Response): Promise<ApiError> {
  const body = await response.text();
  let message = body || `Request failed (${response.status})`;
  if (body) {
    try {
      const parsed: unknown = JSON.parse(body);
      if (
        typeof parsed === "object" &&
        parsed !== null &&
        "detail" in parsed &&
        typeof parsed.detail === "string"
      ) {
        message = parsed.detail;
      }
    } catch {
      message = body;
    }
  }
  return new ApiError(message, response.status);
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await checkedFetch(path, init);
  if (!response.ok) throw await errorFromResponse(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function getPreferences(): Promise<Preferences> {
  return request("/preferences");
}

export function patchPreferences(payload: PreferencesUpdate): Promise<Preferences> {
  return request("/preferences", { method: "PATCH", body: JSON.stringify(payload) });
}

export function listThreads(): Promise<Thread[]> {
  return request("/threads");
}

export function listPresets(): Promise<PromptPreset[]> {
  return request("/presets");
}

export function createPreset(payload: PromptPresetCreate): Promise<PromptPreset> {
  return request("/presets", { method: "POST", body: JSON.stringify(payload) });
}

export function patchPreset(
  presetId: string,
  payload: PromptPresetUpdate,
): Promise<PromptPreset> {
  return request(`/presets/${encodeURIComponent(presetId)}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deletePreset(presetId: string): Promise<void> {
  return request(`/presets/${encodeURIComponent(presetId)}`, { method: "DELETE" });
}

export function createThread(payload: ThreadCreate = {}): Promise<Thread> {
  return request("/threads", { method: "POST", body: JSON.stringify(payload) });
}

export function getThreadDetail(threadId: string): Promise<ThreadDetail> {
  return request(`/threads/${encodeURIComponent(threadId)}`);
}

export function patchThread(threadId: string, payload: ThreadUpdate): Promise<Thread> {
  return request(`/threads/${encodeURIComponent(threadId)}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteThread(threadId: string): Promise<void> {
  return request(`/threads/${encodeURIComponent(threadId)}`, { method: "DELETE" });
}

export async function exportThread(
  threadId: string,
  format: "markdown" | "json",
): Promise<void> {
  const response = await checkedFetch(
    `/threads/${encodeURIComponent(threadId)}/export?format=${format}`,
  );
  if (!response.ok) throw await errorFromResponse(response);

  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = `thread-${threadId}.${format === "markdown" ? "md" : "json"}`;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function putFeedback(messageId: string, payload: FeedbackUpsert): Promise<Feedback> {
  return request(`/messages/${encodeURIComponent(messageId)}/feedback`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function deleteFeedback(messageId: string): Promise<void> {
  return request(`/messages/${encodeURIComponent(messageId)}/feedback`, {
    method: "DELETE",
  });
}

export async function* streamMessage(
  threadId: string,
  content: string,
  idempotencyKey: string,
  signal: AbortSignal,
): AsyncGenerator<SSEEvent> {
  const response = await checkedFetch(`/threads/${encodeURIComponent(threadId)}/messages`, {
    method: "POST",
    body: JSON.stringify({ content, idempotency_key: idempotencyKey }),
    signal,
  });
  if (!response.ok) throw await errorFromResponse(response);
  if (!response.body) throw new Error("The chat response did not include a readable stream.");
  yield* parseSseStream(response.body, signal);
}
