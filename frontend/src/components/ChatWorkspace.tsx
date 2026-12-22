"use client";

import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { FileJson, FileText, Menu, Settings2 } from "lucide-react";
import { useRouter } from "next/navigation";

import { useAuthUser } from "@/components/AuthGuard";
import ChatWindow from "@/components/ChatWindow";
import SettingsModal from "@/components/SettingsModal";
import Sidebar from "@/components/Sidebar";
import {
  createPreset,
  createThread,
  deletePreset,
  deleteThread,
  exportThread,
  getPreferences,
  getThreadDetail,
  listPresets,
  listThreads,
  patchPreset,
  patchPreferences,
  patchThread,
  streamMessage,
} from "@/lib/api";
import {
  applyTheme,
  cachePreferences,
  getPreferencesSnapshot,
  parseCachedPreferences,
  subscribePreferencesCache,
} from "@/lib/preferences-cache";
import { getSupabaseClient } from "@/lib/supabase";
import type {
  Category,
  Feedback,
  Message,
  Preferences,
  PreferencesUpdate,
  PromptPreset,
  PromptPresetCreate,
  SSEEvent,
  Thread,
} from "@/types/api";

interface ChatWorkspaceProps {
  routeThreadId?: string;
}

interface RetryRequest {
  threadId: string;
  content: string;
  key: string;
  localId: string;
}

type MessageUpdate = (messages: Message[]) => Message[];

const emptyServerSnapshot = () => "";

function retryStorageKey(threadId: string): string {
  return `ai-chat:retry:${threadId}`;
}

function readRetryRequest(threadId: string): RetryRequest | null {
  try {
    const raw = sessionStorage.getItem(retryStorageKey(threadId));
    if (!raw) return null;
    const value: unknown = JSON.parse(raw);
    if (
      typeof value === "object" &&
      value !== null &&
      "threadId" in value &&
      value.threadId === threadId &&
      "content" in value &&
      typeof value.content === "string" &&
      "key" in value &&
      typeof value.key === "string"
    ) {
      return {
        threadId,
        content: value.content,
        key: value.key,
        localId: `optimistic-${value.key}`,
      };
    }
    return null;
  } catch {
    return null;
  }
}

function storeRetryRequest(retry: RetryRequest): void {
  try {
    sessionStorage.setItem(
      retryStorageKey(retry.threadId),
      JSON.stringify({ threadId: retry.threadId, content: retry.content, key: retry.key }),
    );
  } catch {
    // The active component still retains the retry key if session storage is unavailable.
  }
}

function clearStoredRetry(threadId: string): void {
  try {
    sessionStorage.removeItem(retryStorageKey(threadId));
  } catch {
    // The retry key remains scoped to the current component session.
  }
}

function fallbackPreferences(userId: string): Preferences {
  return {
    user_id: userId,
    bot_name: "Assistant",
    theme: "system",
    default_category: "casual",
    updated_at: "",
  };
}

function updateMessageFeedback(
  messagesByThread: Record<string, Message[]>,
  messageId: string,
  feedback: Feedback | null,
): Record<string, Message[]> {
  return Object.fromEntries(
    Object.entries(messagesByThread).map(([threadId, messages]) => [
      threadId,
      messages.map((message) =>
        message.id === messageId ? { ...message, feedback } : message,
      ),
    ]),
  );
}

export default function ChatWorkspace({ routeThreadId }: ChatWorkspaceProps) {
  const router = useRouter();
  const user = useAuthUser();
  const [localThreadId, setLocalThreadId] = useState<string | null>(null);
  const activeThreadId = routeThreadId ?? localThreadId;
  const [threads, setThreads] = useState<Thread[]>([]);
  const [messagesByThread, setMessagesByThread] = useState<Record<string, Message[]>>({});
  const [preferenceRecord, setPreferenceRecord] = useState<{
    userId: string;
    value: Preferences;
  } | null>(null);
  const [draftCategory, setDraftCategory] = useState<Category | null>(null);
  const [draftPresetId, setDraftPresetId] = useState<string | null>(null);
  const [presets, setPresets] = useState<PromptPreset[]>([]);
  const [streamThreadId, setStreamThreadId] = useState<string | null>(null);
  const [streamContent, setStreamContent] = useState("");
  const [retryState, setRetryState] = useState<RetryRequest | null>(null);
  const [streamErrors, setStreamErrors] = useState<Record<string, string>>({});
  const [workspaceError, setWorkspaceError] = useState("");
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [savingPreferences, setSavingPreferences] = useState(false);
  const [exportingFormat, setExportingFormat] = useState<"markdown" | "json" | null>(null);
  const abortController = useRef<AbortController | null>(null);
  const streamingThreadRef = useRef<string | null>(null);

  const subscribePreferences = useCallback(
    (onChange: () => void) => subscribePreferencesCache(user.id, onChange),
    [user.id],
  );
  const getCachedPreferencesSnapshot = useCallback(
    () => getPreferencesSnapshot(user.id),
    [user.id],
  );
  const cachedPreferencesJson = useSyncExternalStore(
    subscribePreferences,
    getCachedPreferencesSnapshot,
    emptyServerSnapshot,
  );
  const cachedPreferences = useMemo(
    () => parseCachedPreferences(cachedPreferencesJson, user.id),
    [cachedPreferencesJson, user.id],
  );
  const preferences =
    (preferenceRecord?.userId === user.id ? preferenceRecord.value : null) ??
    cachedPreferences ??
    fallbackPreferences(user.id);

  const messages = activeThreadId ? messagesByThread[activeThreadId] ?? [] : [];
  const loadingThread = Boolean(
    activeThreadId &&
      !Object.prototype.hasOwnProperty.call(messagesByThread, activeThreadId),
  );
  const streaming = Boolean(activeThreadId && streamThreadId === activeThreadId);
  const retryRequest =
    activeThreadId && retryState?.threadId === activeThreadId
      ? retryState
      : activeThreadId
        ? readRetryRequest(activeThreadId)
        : null;
  const error = activeThreadId
    ? streamErrors[activeThreadId] ||
      (retryRequest && !streaming
        ? "This response did not finish. Retry to continue the same turn."
        : "")
    : "";

  const reloadThreads = useCallback(async () => {
    const updatedThreads = await listThreads();
    setThreads(updatedThreads);
  }, []);

  const setThreadMessages = useCallback((threadId: string, update: MessageUpdate) => {
    setMessagesByThread((current) => ({
      ...current,
      [threadId]: update(current[threadId] ?? []),
    }));
  }, []);

  useEffect(() => {
    let active = true;
    void getPreferences()
      .then((loaded) => {
        if (!active) return;
        setPreferenceRecord({ userId: user.id, value: loaded });
        cachePreferences(loaded);
      })
      .catch((caught: unknown) => {
        if (active) {
          setWorkspaceError(
            caught instanceof Error ? caught.message : "Could not load preferences.",
          );
        }
      });
    void listThreads()
      .then((loaded) => {
        if (active) setThreads(loaded);
      })
      .catch((caught: unknown) => {
        if (active) {
          setWorkspaceError(
            caught instanceof Error ? caught.message : "Could not load conversations.",
          );
        }
      });
    void listPresets()
      .then((loaded) => {
        if (active) setPresets(loaded);
      })
      .catch((caught: unknown) => {
        if (active) {
          setWorkspaceError(
            caught instanceof Error ? caught.message : "Could not load prompt presets.",
          );
        }
      });

    return () => {
      active = false;
    };
  }, [user.id]);

  useEffect(() => {
    applyTheme(preferences.theme);
  }, [preferences.theme]);

  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const updateSystemTheme = () => {
      if (preferences.theme === "system") applyTheme("system");
    };
    media.addEventListener("change", updateSystemTheme);
    return () => media.removeEventListener("change", updateSystemTheme);
  }, [preferences.theme]);

  useEffect(() => {
    if (!activeThreadId) return;
    let active = true;
    void getThreadDetail(activeThreadId)
      .then((detail) => {
        if (!active) return;
        setMessagesByThread((current) => {
          const currentMessages = current[activeThreadId];
          return {
            ...current,
            [activeThreadId]:
              streamingThreadRef.current === activeThreadId && currentMessages
                ? currentMessages
                : detail.messages,
          };
        });
        setThreads((current) => {
          const exists = current.some((thread) => thread.id === detail.id);
          const next = exists
            ? current.map((thread) => (thread.id === detail.id ? detail : thread))
            : [detail, ...current];
          return next.sort((left, right) => right.updated_at.localeCompare(left.updated_at));
        });
      })
      .catch((caught: unknown) => {
        if (!active) return;
        setMessagesByThread((current) => ({
          ...current,
          [activeThreadId]: current[activeThreadId] ?? [],
        }));
        setWorkspaceError(
          caught instanceof Error ? caught.message : "Could not load this conversation.",
        );
      });

    return () => {
      active = false;
      if (streamingThreadRef.current === activeThreadId) abortController.current?.abort();
    };
  }, [activeThreadId]);

  useEffect(
    () => () => {
      abortController.current?.abort();
    },
    [],
  );

  function setStreamError(threadId: string, message: string) {
    setStreamErrors((current) => ({ ...current, [threadId]: message }));
  }

  function applyStreamEvent(event: SSEEvent, retry: RetryRequest): "continue" | "done" | "error" {
    if (event.type === "user_saved") {
      setThreadMessages(retry.threadId, (current) => {
        if (current.some((message) => message.id === event.message.id)) return current;
        const index = current.findIndex((message) => message.id === retry.localId);
        if (index < 0) return [...current, event.message];
        return current.map((message) => (message.id === retry.localId ? event.message : message));
      });
      return "continue";
    }
    if (event.type === "chunk") {
      setStreamContent((current) => current + event.content);
      return "continue";
    }
    if (event.type === "error") {
      setStreamError(retry.threadId, event.message);
      setStreamContent("");
      return "error";
    }

    setThreadMessages(retry.threadId, (current) =>
      current.some((message) => message.id === event.message.id)
        ? current
        : [...current, event.message],
    );
    setRetryState((current) => (current?.threadId === retry.threadId ? null : current));
    clearStoredRetry(retry.threadId);
    setStreamErrors((current) => {
      const next = { ...current };
      delete next[retry.threadId];
      return next;
    });
    setStreamContent("");
    return "done";
  }

  async function runStream(retry: RetryRequest) {
    if (streamingThreadRef.current) return;
    streamingThreadRef.current = retry.threadId;
    const controller = new AbortController();
    abortController.current = controller;
    setStreamThreadId(retry.threadId);
    setStreamError(retry.threadId, "");
    setStreamContent("");

    let completed = false;
    let receivedError = false;
    try {
      for await (const event of streamMessage(
        retry.threadId,
        retry.content,
        retry.key,
        controller.signal,
      )) {
        const result = applyStreamEvent(event, retry);
        if (result !== "continue") {
          completed = result === "done";
          receivedError = result === "error";
          break;
        }
      }
      if (!completed && !receivedError && !controller.signal.aborted) {
        setStreamError(
          retry.threadId,
          "The stream ended before a complete response arrived. Retry this turn.",
        );
      }
    } catch (caught) {
      setStreamContent("");
      setStreamError(
        retry.threadId,
        controller.signal.aborted
          ? "Generation stopped. Retry this turn to continue."
          : caught instanceof Error
            ? caught.message
            : "The response stream failed.",
      );
    } finally {
      if (streamingThreadRef.current === retry.threadId) {
        streamingThreadRef.current = null;
        abortController.current = null;
        setStreamThreadId(null);
      }
    }

    if (completed) {
      void reloadThreads().catch((caught: unknown) => {
        setWorkspaceError(
          caught instanceof Error ? caught.message : "Could not refresh conversations.",
        );
      });
    }
  }

  async function submitMessage(content: string) {
    setWorkspaceError("");
    try {
      let threadId = activeThreadId;
      if (!threadId) {
        const created = await createThread({
          category: draftCategory ?? preferences.default_category,
          preset_id: draftPresetId,
        });
        threadId = created.id;
        setThreads((current) => [created, ...current]);
        setLocalThreadId(created.id);
        router.replace(`/chat/${created.id}`);
      }

      const retry: RetryRequest = {
        threadId,
        content,
        key: crypto.randomUUID(),
        localId: `optimistic-${crypto.randomUUID()}`,
      };
      setRetryState(retry);
      storeRetryRequest(retry);
      setThreadMessages(threadId, (current) => [
        ...current,
        {
          id: retry.localId,
          thread_id: retry.threadId,
          role: "user",
          content,
          created_at: new Date().toISOString(),
        },
      ]);
      await runStream(retry);
    } catch (caught) {
      setWorkspaceError(
        caught instanceof Error ? caught.message : "Could not start this conversation.",
      );
    }
  }

  function retryMessage() {
    if (retryRequest) void runStream(retryRequest);
  }

  async function startNewThread() {
    setWorkspaceError("");
    try {
      const category = activeThreadId
        ? preferences.default_category
        : draftCategory ?? preferences.default_category;
      const created = await createThread({ category });
      setDraftCategory(null);
      setDraftPresetId(null);
      setThreads((current) => [created, ...current]);
      setLocalThreadId(created.id);
      router.push(`/chat/${created.id}`);
      setMobileSidebarOpen(false);
    } catch (caught) {
      setWorkspaceError(
        caught instanceof Error ? caught.message : "Could not create a conversation.",
      );
    }
  }

  async function renameThread(threadId: string, title: string) {
    try {
      const updated = await patchThread(threadId, { title });
      setThreads((current) =>
        current.map((thread) => (thread.id === threadId ? updated : thread)),
      );
    } catch (caught) {
      setWorkspaceError(
        caught instanceof Error ? caught.message : "Could not rename this conversation.",
      );
    }
  }

  async function removeThread(threadId: string) {
    try {
      await deleteThread(threadId);
      setThreads((current) => current.filter((thread) => thread.id !== threadId));
      clearStoredRetry(threadId);
      if (activeThreadId === threadId) {
        abortController.current?.abort();
        setLocalThreadId(null);
        router.push("/chat");
      }
    } catch (caught) {
      setWorkspaceError(
        caught instanceof Error ? caught.message : "Could not delete this conversation.",
      );
    }
  }

  async function downloadThread(format: "markdown" | "json") {
    if (!activeThreadId) return;
    setWorkspaceError("");
    setExportingFormat(format);
    try {
      await exportThread(activeThreadId, format);
    } catch (caught) {
      setWorkspaceError(
        caught instanceof Error ? caught.message : "Could not export this conversation.",
      );
    } finally {
      setExportingFormat(null);
    }
  }

  async function changeConversationStyle(value: string) {
    if (value.startsWith("preset:")) {
      const presetId = value.slice("preset:".length);
      if (!presets.some((preset) => preset.id === presetId)) return;
      if (!activeThreadId) {
        setDraftPresetId(presetId);
        return;
      }
      try {
        const updated = await patchThread(activeThreadId, { preset_id: presetId });
        setThreads((current) =>
          current.map((thread) => (thread.id === activeThreadId ? updated : thread)),
        );
      } catch (caught) {
        setWorkspaceError(
          caught instanceof Error ? caught.message : "Could not change the conversation style.",
        );
      }
      return;
    }

    const category = value.slice("category:".length) as Category;
    if (!activeThreadId) {
      setDraftPresetId(null);
      setDraftCategory(category);
      return;
    }
    try {
      const updated = await patchThread(activeThreadId, { category, preset_id: null });
      setThreads((current) =>
        current.map((thread) => (thread.id === activeThreadId ? updated : thread)),
      );
    } catch (caught) {
      setWorkspaceError(
        caught instanceof Error ? caught.message : "Could not change the conversation style.",
      );
    }
  }

  async function addPreset(values: PromptPresetCreate) {
    const created = await createPreset(values);
    setPresets((current) => [created, ...current]);
  }

  async function editPreset(presetId: string, values: PromptPresetCreate) {
    const updated = await patchPreset(presetId, values);
    setPresets((current) =>
      [updated, ...current.filter((preset) => preset.id !== presetId)].sort(
        (left, right) => right.updated_at.localeCompare(left.updated_at),
      ),
    );
  }

  async function removePreset(presetId: string) {
    await deletePreset(presetId);
    setPresets((current) => current.filter((preset) => preset.id !== presetId));
    setThreads((current) =>
      current.map((thread) =>
        thread.preset_id === presetId ? { ...thread, preset_id: null } : thread,
      ),
    );
    if (draftPresetId === presetId) setDraftPresetId(null);
  }

  async function savePreferences(values: PreferencesUpdate) {
    const previous = preferences;
    const optimistic: Preferences = {
      ...previous,
      ...values,
      bot_name: values.bot_name?.trim() || previous.bot_name,
    };
    setSavingPreferences(true);
    setPreferenceRecord({ userId: user.id, value: optimistic });
    cachePreferences(optimistic);
    try {
      const saved = await patchPreferences(values);
      setPreferenceRecord({ userId: user.id, value: saved });
      cachePreferences(saved);
    } catch (caught) {
      setPreferenceRecord({ userId: user.id, value: previous });
      cachePreferences(previous);
      throw caught;
    } finally {
      setSavingPreferences(false);
    }
  }

  function handleFeedbackChange(messageId: string, feedback: Feedback | null) {
    setMessagesByThread((current) => updateMessageFeedback(current, messageId, feedback));
  }

  async function signOut() {
    const supabase = getSupabaseClient();
    if (!supabase) return;
    try {
      const { error: signOutError } = await supabase.auth.signOut();
      if (signOutError) {
        setWorkspaceError(signOutError.message);
        return;
      }
      router.replace("/login");
    } catch (caught) {
      setWorkspaceError(caught instanceof Error ? caught.message : "Could not sign out.");
    }
  }

  const selectedThread = threads.find((thread) => thread.id === activeThreadId);
  const activeCategory =
    selectedThread?.category ?? draftCategory ?? preferences.default_category;
  const activePresetId = selectedThread ? selectedThread.preset_id : draftPresetId;
  const activeStyle =
    activePresetId && presets.some((preset) => preset.id === activePresetId)
      ? `preset:${activePresetId}`
      : `category:${activeCategory}`;

  return (
    <div className="app-shell">
      <Sidebar
        threads={threads}
        activeThreadId={activeThreadId ?? null}
        mobileOpen={mobileSidebarOpen}
        onMobileClose={() => setMobileSidebarOpen(false)}
        onNewThread={() => void startNewThread()}
        onSelectThread={(threadId) => {
          setLocalThreadId(threadId);
          router.push(`/chat/${threadId}`);
        }}
        onRenameThread={renameThread}
        onDeleteThread={removeThread}
        onOpenSettings={() => setSettingsOpen(true)}
        onSignOut={() => void signOut()}
      />

      <main className="workspace-main">
        <header className="workspace-header">
          <div className="header-title-group">
            <button
              type="button"
              className="icon-button mobile-menu-button"
              aria-label="Open conversations"
              onClick={() => setMobileSidebarOpen(true)}
            >
              <Menu size={20} />
            </button>
            <div className="header-thread-title">
              <span>{selectedThread?.title ?? "A new conversation"}</span>
              <span className="header-caption">A little space to think</span>
            </div>
          </div>
          <div className="header-actions">
            <button
              className="icon-button settings-shortcut"
              type="button"
              aria-label="Export conversation as Markdown"
              title="Export as Markdown"
              disabled={!selectedThread || loadingThread || streaming || exportingFormat !== null}
              onClick={() => void downloadThread("markdown")}
            >
              <FileText size={18} />
            </button>
            <button
              className="icon-button settings-shortcut"
              type="button"
              aria-label="Export conversation as JSON"
              title="Export as JSON"
              disabled={!selectedThread || loadingThread || streaming || exportingFormat !== null}
              onClick={() => void downloadThread("json")}
            >
              <FileJson size={18} />
            </button>
            <label className="sr-only" htmlFor="active-category">
              Conversation style
            </label>
            <select
              id="active-category"
              className="category-select"
              value={activeStyle}
              disabled={loadingThread}
              onChange={(event) => void changeConversationStyle(event.target.value)}
            >
              <optgroup label="Built-in styles">
                <option value="category:casual">Casual</option>
                <option value="category:professional">Professional</option>
                <option value="category:creative">Creative</option>
              </optgroup>
              {presets.length > 0 && (
                <optgroup label="Custom presets">
                  {presets.map((preset) => (
                    <option key={preset.id} value={`preset:${preset.id}`}>
                      {preset.name}
                    </option>
                  ))}
                </optgroup>
              )}
            </select>
            <button
              className="icon-button settings-shortcut"
              type="button"
              aria-label="Open preferences"
              title="Preferences"
              onClick={() => setSettingsOpen(true)}
            >
              <Settings2 size={18} />
            </button>
          </div>
        </header>

        {workspaceError && (
          <div className="workspace-alert" role="alert">
            {workspaceError}
            <button type="button" className="alert-dismiss" onClick={() => setWorkspaceError("")}>
              Dismiss
            </button>
          </div>
        )}

        <ChatWindow
          messages={messages}
          botName={preferences.bot_name}
          isStreaming={streaming}
          streamContent={streamContent}
          loadingThread={loadingThread}
          error={error}
          canRetry={Boolean(retryRequest)}
          onSubmit={submitMessage}
          onRetry={retryMessage}
          onStop={() => abortController.current?.abort()}
          onFeedbackChange={handleFeedbackChange}
        />
      </main>

      {settingsOpen && (
        <SettingsModal
          preferences={preferences}
          presets={presets}
          saving={savingPreferences}
          onClose={() => setSettingsOpen(false)}
          onSave={savePreferences}
          onCreatePreset={addPreset}
          onUpdatePreset={editPreset}
          onDeletePreset={removePreset}
        />
      )}
    </div>
  );
}
