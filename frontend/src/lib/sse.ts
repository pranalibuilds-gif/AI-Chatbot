import type { Message, SSEEvent } from "@/types/api";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isMessage(value: unknown): value is Message {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.thread_id === "string" &&
    (value.role === "user" || value.role === "assistant") &&
    typeof value.content === "string" &&
    typeof value.created_at === "string"
  );
}

function parseFrame(frame: string): SSEEvent | null {
  const data: string[] = [];
  let eventName: string | undefined;

  for (const line of frame.split(/\r?\n/)) {
    if (!line || line.startsWith(":")) continue;
    const separator = line.indexOf(":");
    const field = separator < 0 ? line : line.slice(0, separator);
    const value = separator < 0 ? "" : line.slice(separator + 1).replace(/^ /, "");
    if (field === "data") data.push(value);
    if (field === "event") eventName = value;
  }

  if (data.length === 0) return null;
  const parsed: unknown = JSON.parse(data.join("\n"));
  if (!isRecord(parsed)) throw new Error("SSE event data must be a JSON object.");
  const type = typeof parsed.type === "string" ? parsed.type : eventName;

  if ((type === "user_saved" || type === "done") && isMessage(parsed.message)) {
    return { type, message: parsed.message };
  }
  if (type === "chunk" && typeof parsed.content === "string") {
    return { type, content: parsed.content };
  }
  if (type === "error" && typeof parsed.code === "string" && typeof parsed.message === "string") {
    return { type, code: parsed.code, message: parsed.message };
  }
  if (type === "user_saved" || type === "done" || type === "chunk" || type === "error") {
    throw new Error(`Malformed SSE ${type} event.`);
  }
  return null;
}

export async function* parseSseStream(
  stream: ReadableStream<Uint8Array>,
  signal?: AbortSignal,
): AsyncGenerator<SSEEvent> {
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let finished = false;

  try {
    while (true) {
      if (signal?.aborted) throw new DOMException("The request was aborted.", "AbortError");
      const { value, done } = await reader.read();
      if (value) buffer += decoder.decode(value, { stream: true });
      if (done) {
        buffer += decoder.decode();
        finished = true;
      }

      let boundary = /\r?\n\r?\n/.exec(buffer);
      while (boundary) {
        const frame = buffer.slice(0, boundary.index);
        buffer = buffer.slice(boundary.index + boundary[0].length);
        const event = parseFrame(frame);
        if (event) yield event;
        boundary = /\r?\n\r?\n/.exec(buffer);
      }
      if (done) break;
    }

    if (buffer.trim()) {
      const event = parseFrame(buffer);
      if (event) yield event;
    }
  } finally {
    if (!finished) {
      await reader.cancel().catch(() => undefined);
    }
    reader.releaseLock();
  }
}
