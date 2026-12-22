export type Theme = "light" | "dark" | "system";
export type Category = "casual" | "professional" | "creative";
export type MessageRole = "user" | "assistant";
export type Rating = 1 | -1;

export interface Preferences {
  user_id: string;
  bot_name: string;
  theme: Theme;
  default_category: Category;
  updated_at: string;
}

export interface PreferencesUpdate {
  bot_name?: string;
  theme?: Theme;
  default_category?: Category;
}

export interface Thread {
  id: string;
  title: string;
  category: Category;
  preset_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface ThreadCreate {
  title?: string;
  category?: Category;
  preset_id?: string | null;
}

export interface ThreadUpdate {
  title?: string;
  category?: Category;
  preset_id?: string | null;
}

export interface PromptPreset {
  id: string;
  name: string;
  system_prompt: string;
  created_at: string;
  updated_at: string;
}

export interface PromptPresetCreate {
  name: string;
  system_prompt: string;
}

export interface PromptPresetUpdate {
  name?: string;
  system_prompt?: string;
}

export interface Feedback {
  id: string;
  message_id: string;
  rating: Rating;
  comment: string | null;
  created_at: string;
  updated_at: string;
}

export interface FeedbackUpsert {
  rating: Rating;
  comment?: string | null;
}

export interface Message {
  id: string;
  thread_id: string;
  role: MessageRole;
  content: string;
  created_at: string;
  feedback?: Feedback | null;
}

export interface ThreadDetail extends Thread {
  messages: Message[];
}

export type SSEEvent =
  | { type: "user_saved"; message: Message }
  | { type: "chunk"; content: string }
  | { type: "done"; message: Message }
  | { type: "error"; code: string; message: string };
