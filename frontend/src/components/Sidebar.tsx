"use client";

import { useState } from "react";
import type { FormEvent } from "react";
import Link from "next/link";
import {
  Check,
  ChevronLeft,
  ChevronRight,
  LogOut,
  MessageSquare,
  MoreHorizontal,
  Pencil,
  Plus,
  Settings,
  Trash2,
  X,
} from "lucide-react";

import type { Thread } from "@/types/api";

interface SidebarProps {
  threads: Thread[];
  activeThreadId: string | null;
  mobileOpen: boolean;
  onMobileClose: () => void;
  onNewThread: () => void;
  onSelectThread: (threadId: string) => void;
  onRenameThread: (threadId: string, title: string) => Promise<void>;
  onDeleteThread: (threadId: string) => Promise<void>;
  onOpenSettings: () => void;
  onSignOut: () => void;
}

export default function Sidebar({
  threads,
  activeThreadId,
  mobileOpen,
  onMobileClose,
  onNewThread,
  onSelectThread,
  onRenameThread,
  onDeleteThread,
  onOpenSettings,
  onSignOut,
}: SidebarProps) {
  const [collapsed, setCollapsed] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");

  function beginRename(thread: Thread) {
    setEditingId(thread.id);
    setEditTitle(thread.title);
  }

  async function saveRename(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editingId || !editTitle.trim()) return;
    await onRenameThread(editingId, editTitle.trim());
    setEditingId(null);
  }

  async function confirmDelete(thread: Thread) {
    if (window.confirm(`Delete “${thread.title}”? This cannot be undone.`)) {
      await onDeleteThread(thread.id);
    }
  }

  return (
    <>
      {mobileOpen && (
        <button
          className="sidebar-backdrop"
          type="button"
          aria-label="Close navigation"
          onClick={onMobileClose}
        />
      )}
      <aside
        className={`sidebar${collapsed ? " sidebar-collapsed" : ""}${mobileOpen ? " sidebar-mobile-open" : ""}`}
        aria-label="Conversation navigation"
      >
        <div className="sidebar-header">
          <Link className="brand-lockup" href="/chat" onClick={onMobileClose}>
            <span className="brand-mark">m</span>
            {!collapsed && <span>Morrow</span>}
          </Link>
          <button
            type="button"
            className="icon-button sidebar-collapse"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            onClick={() => setCollapsed((value) => !value)}
          >
            {collapsed ? <ChevronRight size={17} /> : <ChevronLeft size={17} />}
          </button>
          <button
            type="button"
            className="icon-button sidebar-close"
            aria-label="Close navigation"
            onClick={onMobileClose}
          >
            <X size={18} />
          </button>
        </div>

        <button className="new-chat-button" type="button" onClick={onNewThread}>
          <Plus size={18} />
          {!collapsed && <span>New conversation</span>}
        </button>

        {!collapsed && <p className="sidebar-section-label">RECENT</p>}
        <nav className="thread-list" aria-label="Recent conversations">
          {threads.map((thread) => (
            <div
              className={`thread-item${activeThreadId === thread.id ? " thread-item-active" : ""}`}
              key={thread.id}
            >
              {editingId === thread.id ? (
                <form className="thread-rename-form" onSubmit={saveRename}>
                  <input
                    aria-label="Conversation title"
                    autoFocus
                    maxLength={120}
                    value={editTitle}
                    onChange={(event) => setEditTitle(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Escape") setEditingId(null);
                    }}
                  />
                  <button className="icon-button mini" type="submit" aria-label="Save title">
                    <Check size={15} />
                  </button>
                </form>
              ) : (
                <>
                  <button
                    type="button"
                    className="thread-select"
                    title={thread.title}
                    onClick={() => {
                      onSelectThread(thread.id);
                      onMobileClose();
                    }}
                  >
                    <MessageSquare size={16} aria-hidden="true" />
                    {!collapsed && <span>{thread.title}</span>}
                  </button>
                  {!collapsed && (
                    <div className="thread-actions">
                      <button
                        type="button"
                        className="icon-button mini"
                        aria-label={`Rename ${thread.title}`}
                        title="Rename"
                        onClick={() => beginRename(thread)}
                      >
                        <Pencil size={14} />
                      </button>
                      <button
                        type="button"
                        className="icon-button mini danger-hover"
                        aria-label={`Delete ${thread.title}`}
                        title="Delete"
                        onClick={() => void confirmDelete(thread)}
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>
                  )}
                  {collapsed && (
                    <span className="thread-hover-actions" aria-hidden="true">
                      <MoreHorizontal size={15} />
                    </span>
                  )}
                </>
              )}
            </div>
          ))}
          {threads.length === 0 && !collapsed && (
            <p className="sidebar-empty">Your conversations will appear here.</p>
          )}
        </nav>

        <div className="sidebar-footer">
          <button type="button" className="sidebar-footer-button" onClick={onOpenSettings}>
            <Settings size={17} />
            {!collapsed && <span>Preferences</span>}
          </button>
          <button type="button" className="sidebar-footer-button" onClick={onSignOut}>
            <LogOut size={17} />
            {!collapsed && <span>Sign out</span>}
          </button>
        </div>
      </aside>
    </>
  );
}
