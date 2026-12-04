"use client";

import { useState } from "react";
import type { FormEvent } from "react";
import { Check, X } from "lucide-react";

import type { Category, Preferences, Theme } from "@/types/api";

interface SettingsModalProps {
  preferences: Preferences;
  saving: boolean;
  onClose: () => void;
  onSave: (values: Pick<Preferences, "bot_name" | "theme" | "default_category">) => Promise<void>;
}

export default function SettingsModal({
  preferences,
  saving,
  onClose,
  onSave,
}: SettingsModalProps) {
  const [botName, setBotName] = useState(preferences.bot_name);
  const [theme, setTheme] = useState<Theme>(preferences.theme);
  const [category, setCategory] = useState<Category>(preferences.default_category);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    try {
      await onSave({
        bot_name: botName.trim(),
        theme,
        default_category: category,
      });
      onClose();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not save preferences.");
    }
  }

  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={onClose}>
      <section
        className="settings-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="settings-title"
        onMouseDown={(event) => event.stopPropagation()}
      >
        <header className="modal-header">
          <div>
            <p className="eyebrow">MAKE IT YOURS</p>
            <h2 id="settings-title">Preferences</h2>
          </div>
          <button className="icon-button" type="button" aria-label="Close settings" onClick={onClose}>
            <X size={18} />
          </button>
        </header>
        <form className="settings-form" onSubmit={submit}>
          <label htmlFor="bot-name">Assistant name</label>
          <input
            id="bot-name"
            maxLength={50}
            minLength={1}
            value={botName}
            onChange={(event) => setBotName(event.target.value)}
            required
          />

          <label htmlFor="theme">Appearance</label>
          <select id="theme" value={theme} onChange={(event) => setTheme(event.target.value as Theme)}>
            <option value="system">Match device</option>
            <option value="light">Light</option>
            <option value="dark">Dark</option>
          </select>

          <label htmlFor="default-category">Default conversation style</label>
          <select
            id="default-category"
            value={category}
            onChange={(event) => setCategory(event.target.value as Category)}
          >
            <option value="casual">Casual</option>
            <option value="professional">Professional</option>
            <option value="creative">Creative</option>
          </select>

          {error && <p className="form-message error" role="alert">{error}</p>}
          <div className="modal-actions">
            <button type="button" className="secondary-button" onClick={onClose}>
              Cancel
            </button>
            <button className="primary-button" type="submit" disabled={saving || !botName.trim()}>
              <Check size={16} />
              {saving ? "Saving…" : "Save preferences"}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
