"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Bot } from "lucide-react";

import RatingControls from "@/components/RatingControls";
import type { Feedback, Message } from "@/types/api";

interface MessageBubbleProps {
  message: Message;
  botName: string;
  streaming?: boolean;
  onFeedbackChange: (messageId: string, feedback: Feedback | null) => void;
}

export default function MessageBubble({
  message,
  botName,
  streaming = false,
  onFeedbackChange,
}: MessageBubbleProps) {
  const isAssistant = message.role === "assistant";

  return (
    <article className={`message-row ${isAssistant ? "message-assistant" : "message-user"}`}>
      {isAssistant && (
        <div className="assistant-avatar" aria-hidden="true">
          <Bot size={17} />
        </div>
      )}
      <div className="message-content-wrap">
        {isAssistant && <span className="message-author">{botName}</span>}
        <div className={`message-bubble ${isAssistant ? "assistant-bubble" : "user-bubble"}`}>
          {isAssistant ? (
            message.content ? (
              <div className="markdown-body">
                <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown>
                {streaming && <span className="streaming-cursor" aria-label="Generating" />}
              </div>
            ) : (
              <span className="thinking-indicator">
                <i />
                <i />
                <i />
                <span className="sr-only">Thinking</span>
              </span>
            )
          ) : (
            <p className="user-message-text">{message.content}</p>
          )}
        </div>
        {isAssistant && !streaming && !message.id.startsWith("optimistic-") && (
          <RatingControls
            key={`${message.id}:${message.feedback?.rating ?? ""}:${message.feedback?.comment ?? ""}:${message.feedback?.updated_at ?? ""}`}
            messageId={message.id}
            feedback={message.feedback}
            onChange={(feedback) => onFeedbackChange(message.id, feedback)}
          />
        )}
      </div>
    </article>
  );
}
