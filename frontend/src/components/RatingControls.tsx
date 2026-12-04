"use client";

import { useState } from "react";
import { MessageSquareText, ThumbsDown, ThumbsUp } from "lucide-react";

import { deleteFeedback, putFeedback } from "@/lib/api";
import type { Feedback, Rating } from "@/types/api";

interface RatingControlsProps {
  messageId: string;
  feedback?: Feedback | null;
  onChange: (feedback: Feedback | null) => void;
}

export default function RatingControls({
  messageId,
  feedback,
  onChange,
}: RatingControlsProps) {
  const [comment, setComment] = useState(feedback?.comment ?? "");
  const [commentOpen, setCommentOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function setRating(rating: Rating) {
    setBusy(true);
    setError("");
    try {
      if (feedback?.rating === rating) {
        await deleteFeedback(messageId);
        onChange(null);
      } else {
        const updated = await putFeedback(messageId, {
          rating,
          comment: comment.trim() || null,
        });
        onChange(updated);
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not save your rating.");
    } finally {
      setBusy(false);
    }
  }

  async function saveComment() {
    if (!feedback) return;
    setBusy(true);
    setError("");
    try {
      const updated = await putFeedback(messageId, {
        rating: feedback.rating,
        comment: comment.trim() || null,
      });
      setCommentOpen(false);
      onChange(updated);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not save your note.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="rating-area">
      <div className="rating-controls" aria-label="Rate this response">
        <button
          type="button"
          className={`rating-button${feedback?.rating === 1 ? " rating-active" : ""}`}
          aria-label={feedback?.rating === 1 ? "Remove thumbs up" : "Thumbs up"}
          aria-pressed={feedback?.rating === 1}
          disabled={busy}
          onClick={() => void setRating(1)}
        >
          <ThumbsUp size={15} />
        </button>
        <button
          type="button"
          className={`rating-button${feedback?.rating === -1 ? " rating-active" : ""}`}
          aria-label={feedback?.rating === -1 ? "Remove thumbs down" : "Thumbs down"}
          aria-pressed={feedback?.rating === -1}
          disabled={busy}
          onClick={() => void setRating(-1)}
        >
          <ThumbsDown size={15} />
        </button>
        {feedback && (
          <button
            type="button"
            className="rating-note-button"
            onClick={() => setCommentOpen((open) => !open)}
          >
            <MessageSquareText size={14} />
            {feedback.comment ? "Edit note" : "Add a note"}
          </button>
        )}
      </div>
      {commentOpen && feedback && (
        <div className="rating-note-editor">
          <input
            aria-label="Optional feedback note"
            maxLength={1000}
            placeholder="What could be better?"
            value={comment}
            onChange={(event) => setComment(event.target.value)}
          />
          <button type="button" className="text-button" disabled={busy} onClick={() => void saveComment()}>
            Save
          </button>
        </div>
      )}
      {error && <span className="rating-error" role="alert">{error}</span>}
    </div>
  );
}
