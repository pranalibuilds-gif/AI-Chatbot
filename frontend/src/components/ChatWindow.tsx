"use client";

import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import { ArrowUp, Lightbulb, LoaderCircle, Square } from "lucide-react";

import MessageBubble from "@/components/MessageBubble";
import type { Feedback, Message } from "@/types/api";

interface ChatWindowProps {
  messages: Message[];
  botName: string;
  isStreaming: boolean;
  streamContent: string;
  loadingThread: boolean;
  error: string;
  canRetry: boolean;
  onSubmit: (content: string) => Promise<void>;
  onRetry: () => void;
  onStop: () => void;
  onFeedbackChange: (messageId: string, feedback: Feedback | null) => void;
}

const suggestions = [
  "Help me think through a big decision",
  "Explain a tricky idea in simple terms",
  "Give me a fresh perspective",
];

export default function ChatWindow({
  messages,
  botName,
  isStreaming,
  streamContent,
  loadingThread,
  error,
  canRetry,
  onSubmit,
  onRetry,
  onStop,
  onFeedbackChange,
}: ChatWindowProps) {
  const [draft, setDraft] = useState("");
  const scrollRef = useRef<HTMLDivElement>(null);
  const composerRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, streamContent, isStreaming]);

  async function submit(event?: FormEvent<HTMLFormElement>, text = draft) {
    event?.preventDefault();
    const content = text.trim();
    if (!content || isStreaming) return;
    setDraft("");
    await onSubmit(content);
    composerRef.current?.focus();
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void submit();
    }
  }

  return (
    <section className="chat-panel" aria-label="Chat conversation">
      <div className="chat-scroll" ref={scrollRef}>
        {messages.length === 0 && !loadingThread ? (
          <div className="empty-state">
            <div className="empty-orbit">
              <Lightbulb size={26} />
            </div>
            <p className="eyebrow">A SPACE TO THINK OUT LOUD</p>
            <h1>What’s on your mind?</h1>
            <p className="empty-copy">
              Start with a question, a half-formed thought, or something you’re curious about.
            </p>
            <div className="suggestion-list">
              {suggestions.map((suggestion) => (
                <button key={suggestion} type="button" onClick={() => void submit(undefined, suggestion)}>
                  {suggestion}
                  <ArrowUp size={14} />
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="message-list">
            {loadingThread && messages.length === 0 && (
              <div className="thread-loading">
                <LoaderCircle size={18} className="spin" />
                Loading conversation…
              </div>
            )}
            {messages.map((message) => (
              <MessageBubble
                key={message.id}
                message={message}
                botName={botName}
                onFeedbackChange={onFeedbackChange}
              />
            ))}
            {isStreaming && (
              <MessageBubble
                message={{
                  id: "__streaming__",
                  thread_id: "",
                  role: "assistant",
                  content: streamContent,
                  created_at: new Date().toISOString(),
                }}
                botName={botName}
                streaming
                onFeedbackChange={onFeedbackChange}
              />
            )}
          </div>
        )}
      </div>

      <div className="composer-wrap">
        {error && (
          <div className="chat-error" role="alert">
            <span>{error}</span>
            {canRetry && (
              <button type="button" className="text-button" onClick={onRetry} disabled={isStreaming}>
                Retry this turn
              </button>
            )}
          </div>
        )}
        <form className="composer" onSubmit={(event) => void submit(event)}>
          <textarea
            ref={composerRef}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={handleKeyDown}
            maxLength={8000}
            placeholder="Message your assistant…"
            aria-label="Write a message"
            rows={1}
            disabled={isStreaming}
          />
          <div className="composer-footer">
            <span className="composer-hint">Enter to send · Shift + Enter for a new line</span>
            {isStreaming ? (
              <button
                type="button"
                className="stop-button"
                onClick={onStop}
                aria-label="Stop generating"
              >
                <Square size={14} fill="currentColor" />
                Stop
              </button>
            ) : (
              <button
                type="submit"
                className="send-button"
                aria-label="Send message"
                disabled={!draft.trim()}
              >
                <ArrowUp size={18} />
              </button>
            )}
          </div>
        </form>
        <p className="composer-disclaimer">
          Morrow can make mistakes. Consider checking important information.
        </p>
      </div>
    </section>
  );
}
