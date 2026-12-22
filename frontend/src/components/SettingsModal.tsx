"use client";

import { useState } from "react";
import type { FormEvent } from "react";
import { Check, Pencil, Plus, Trash2, X } from "lucide-react";

import type {
  Category,
  Preferences,
  PromptPreset,
  PromptPresetCreate,
  Theme,
} from "@/types/api";

interface SettingsModalProps {
  preferences: Preferences;
  presets: PromptPreset[];
  saving: boolean;
  onClose: () => void;
  onSave: (values: Pick<Preferences, "bot_name" | "theme" | "default_category">) => Promise<void>;
  onCreatePreset: (values: PromptPresetCreate) => Promise<void>;
  onUpdatePreset: (presetId: string, values: PromptPresetCreate) => Promise<void>;
  onDeletePreset: (presetId: string) => Promise<void>;
}

export default function SettingsModal({
  preferences,
  presets,
  saving,
  onClose,
  onSave,
  onCreatePreset,
  onUpdatePreset,
  onDeletePreset,
}: SettingsModalProps) {
  const [botName, setBotName] = useState(preferences.bot_name);
  const [theme, setTheme] = useState<Theme>(preferences.theme);
  const [category, setCategory] = useState<Category>(preferences.default_category);
  const [error, setError] = useState("");
  const [presetName, setPresetName] = useState("");
  const [systemPrompt, setSystemPrompt] = useState("");
  const [editingPresetId, setEditingPresetId] = useState<string | null>(null);
  const [presetError, setPresetError] = useState("");
  const [savingPreset, setSavingPreset] = useState(false);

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

  function editPreset(preset: PromptPreset) {
    setEditingPresetId(preset.id);
    setPresetName(preset.name);
    setSystemPrompt(preset.system_prompt);
    setPresetError("");
  }

  function resetPresetForm() {
    setEditingPresetId(null);
    setPresetName("");
    setSystemPrompt("");
    setPresetError("");
  }

  async function submitPreset(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPresetError("");
    setSavingPreset(true);
    try {
      const values = { name: presetName.trim(), system_prompt: systemPrompt.trim() };
      if (editingPresetId) {
        await onUpdatePreset(editingPresetId, values);
      } else {
        await onCreatePreset(values);
      }
      resetPresetForm();
    } catch (caught) {
      setPresetError(caught instanceof Error ? caught.message : "Could not save this preset.");
    } finally {
      setSavingPreset(false);
    }
  }

  async function removePreset(preset: PromptPreset) {
    if (!window.confirm(`Delete “${preset.name}”? Threads using it will return to their built-in style.`)) {
      return;
    }
    setPresetError("");
    try {
      await onDeletePreset(preset.id);
      if (editingPresetId === preset.id) resetPresetForm();
    } catch (caught) {
      setPresetError(caught instanceof Error ? caught.message : "Could not delete this preset.");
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

        <section className="preset-manager" aria-labelledby="presets-title">
          <div className="preset-manager-heading">
            <h3 id="presets-title">Custom prompt presets</h3>
            <p>Save instructions to reuse as a conversation style.</p>
          </div>
          {presets.length > 0 ? (
            <ul className="preset-list">
              {presets.map((preset) => (
                <li className="preset-item" key={preset.id}>
                  <span title={preset.system_prompt}>{preset.name}</span>
                  <div>
                    <button
                      type="button"
                      className="icon-button mini"
                      aria-label={`Edit ${preset.name}`}
                      onClick={() => editPreset(preset)}
                    >
                      <Pencil size={14} />
                    </button>
                    <button
                      type="button"
                      className="icon-button mini danger-hover"
                      aria-label={`Delete ${preset.name}`}
                      onClick={() => void removePreset(preset)}
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="preset-empty">No custom presets yet.</p>
          )}
          <form className="preset-form" onSubmit={(event) => void submitPreset(event)}>
            <label htmlFor="preset-name">Preset name</label>
            <input
              id="preset-name"
              maxLength={80}
              minLength={1}
              value={presetName}
              onChange={(event) => setPresetName(event.target.value)}
              required
            />
            <label htmlFor="preset-instructions">System prompt</label>
            <textarea
              id="preset-instructions"
              maxLength={4000}
              minLength={1}
              rows={4}
              value={systemPrompt}
              onChange={(event) => setSystemPrompt(event.target.value)}
              required
            />
            {presetError && <p className="form-message error" role="alert">{presetError}</p>}
            <div className="preset-form-actions">
              {editingPresetId && (
                <button type="button" className="secondary-button" onClick={resetPresetForm}>
                  Cancel edit
                </button>
              )}
              <button
                className="primary-button"
                type="submit"
                disabled={savingPreset || !presetName.trim() || !systemPrompt.trim()}
              >
                {editingPresetId ? <Check size={16} /> : <Plus size={16} />}
                {savingPreset ? "Saving…" : editingPresetId ? "Update preset" : "Add preset"}
              </button>
            </div>
          </form>
        </section>
      </section>
    </div>
  );
}
