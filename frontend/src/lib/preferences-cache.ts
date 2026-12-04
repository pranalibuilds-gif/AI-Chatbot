"use client";

import type { Preferences, Theme } from "@/types/api";

const lastUserKey = "ai-chat:last-user";

function preferencesKey(userId: string): string {
  return `ai-chat:preferences:${userId}`;
}

export function getPreferencesSnapshot(userId: string): string {
  try {
    return localStorage.getItem(preferencesKey(userId)) ?? "";
  } catch {
    return "";
  }
}

export function subscribePreferencesCache(userId: string, onChange: () => void): () => void {
  const key = preferencesKey(userId);
  const handleStorage = (event: StorageEvent) => {
    if (event.key === key || event.key === null) onChange();
  };
  window.addEventListener("storage", handleStorage);
  window.addEventListener("ai-chat:preferences-cache", onChange);
  return () => {
    window.removeEventListener("storage", handleStorage);
    window.removeEventListener("ai-chat:preferences-cache", onChange);
  };
}

function isPreferences(value: unknown): value is Preferences {
  if (typeof value !== "object" || value === null) return false;
  const record = value as Record<string, unknown>;
  return (
    typeof record.user_id === "string" &&
    typeof record.bot_name === "string" &&
    (record.theme === "light" || record.theme === "dark" || record.theme === "system") &&
    (record.default_category === "casual" ||
      record.default_category === "professional" ||
      record.default_category === "creative") &&
    typeof record.updated_at === "string"
  );
}

export function parseCachedPreferences(raw: string, userId: string): Preferences | null {
  if (!raw) return null;
  try {
    const parsed: unknown = JSON.parse(raw);
    return isPreferences(parsed) && parsed.user_id === userId ? parsed : null;
  } catch {
    return null;
  }
}

export function cachePreferences(preferences: Preferences): void {
  try {
    localStorage.setItem(preferencesKey(preferences.user_id), JSON.stringify(preferences));
    localStorage.setItem(lastUserKey, preferences.user_id);
    window.dispatchEvent(new Event("ai-chat:preferences-cache"));
  } catch {
    // The server remains the source of truth when browser storage is unavailable.
  }
}

export function applyTheme(theme: Theme): void {
  const isDark =
    theme === "dark" ||
    (theme === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.classList.toggle("dark", isDark);
}
