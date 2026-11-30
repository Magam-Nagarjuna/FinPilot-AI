import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  AlertTriangle,
  Bot,
  Check,
  CheckCircle2,
  Edit3,
  Lightbulb,
  MessageSquarePlus,
  RefreshCw,
  Send,
  ShieldCheck,
  Sparkles,
  Trash2,
  TrendingUp,
  User as UserIcon,
  X,
  Zap,
} from 'lucide-react';
import { ApiError, copilotApi } from '../api';
import { useAuth } from '../context/auth-context';
import { useFinancial } from '../context/financial-context';
import {
  formatInr,
  type CopilotDataCard,
  type CopilotMessage,
  type CopilotSession,
} from '../types';

const STARTER_PROMPTS = [
  'Analyze my spending categories and tell me where I can save this month.',
  'Explain my financial wellness score, expense forecast, and any spending anomalies.',
  'How much monthly contribution do I need to hit my savings goals on time?',
  'Check my recurring commitments and unusual transactions.',
];

const renderInlineMarkdown = (text: string): React.ReactNode[] => {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-slate-900 dark:text-white">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code
          key={idx}
          className="px-1.5 py-0.5 rounded bg-white dark:bg-slate-900 text-purple-700 dark:text-purple-300 font-mono text-xs border border-slate-200 dark:border-slate-700"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
};

/** Render structured Markdown safely as React nodes without HTML injection. */
const SafeMarkdownContent: React.FC<{ content: string }> = ({ content }) => {
  const lines = content.split(/\r?\n/);
  const blocks: React.ReactNode[] = [];
  let bulletItems: string[] = [];
  let orderedItems: string[] = [];
  let blockIndex = 0;

  const flushLists = () => {
    if (bulletItems.length > 0) {
      const items = bulletItems;
      bulletItems = [];
      blocks.push(
        <ul
          key={`ul-${blockIndex++}`}
          className="list-disc pl-5 space-y-1 text-slate-800 dark:text-slate-100"
        >
          {items.map((item, idx) => (
            <li key={idx}>{renderInlineMarkdown(item)}</li>
          ))}
        </ul>
      );
    }
    if (orderedItems.length > 0) {
      const items = orderedItems;
      orderedItems = [];
      blocks.push(
        <ol
          key={`ol-${blockIndex++}`}
          className="list-decimal pl-5 space-y-1 text-slate-800 dark:text-slate-100"
        >
          {items.map((item, idx) => (
            <li key={idx}>{renderInlineMarkdown(item)}</li>
          ))}
        </ol>
      );
    }
  };

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line) {
      flushLists();
      continue;
    }

    const bulletMatch = line.match(/^[-*]\s+(.+)$/);
    if (bulletMatch) {
      if (orderedItems.length > 0) flushLists();
      bulletItems.push(bulletMatch[1]);
      continue;
    }

    const orderedMatch = line.match(/^\d+\.\s+(.+)$/);
    if (orderedMatch) {
      if (bulletItems.length > 0) flushLists();
      orderedItems.push(orderedMatch[1]);
      continue;
    }

    flushLists();

    const headingMatch = line.match(/^#{1,3}\s+(.+)$/);
    if (headingMatch) {
      blocks.push(
        <h4
          key={`h-${blockIndex++}`}
          className="text-sm font-semibold text-slate-900 dark:text-white pt-1"
        >
          {renderInlineMarkdown(headingMatch[1])}
        </h4>
      );
      continue;
    }

    blocks.push(
      <p key={`p-${blockIndex++}`} className="text-slate-800 dark:text-slate-100 leading-relaxed">
        {renderInlineMarkdown(line)}
      </p>
    );
  }

  flushLists();

  return <div className="space-y-2 text-sm">{blocks}</div>;
};

const cardBadgeClasses = (type: CopilotDataCard['type']): string => {
  switch (type) {
    case 'anomaly':
      return 'bg-red-50/90 border-red-200 text-red-900 dark:bg-red-950/35 dark:border-red-500/35 dark:text-red-200';
    case 'emergency_reserves':
    case 'savings_rate':
    case 'goal_progress':
      return 'bg-emerald-50/90 border-emerald-200 text-emerald-900 dark:bg-emerald-950/35 dark:border-emerald-500/35 dark:text-emerald-200';
    case 'income_vs_expenses':
    case 'spending_categories':
    case 'breakdown':
      return 'bg-purple-50/90 border-purple-200 text-purple-900 dark:bg-purple-950/35 dark:border-purple-500/35 dark:text-purple-200';
    default:
      return 'bg-amber-50/90 border-amber-200 text-amber-900 dark:bg-amber-950/35 dark:border-amber-500/35 dark:text-amber-200';
  }
};

const formatRelativeTimestamp = (iso: string): string => {
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) {
    return iso;
  }
  return dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
};

const generateIdempotencyKey = (): string => {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `copilot-${crypto.randomUUID()}`;
  }
  return `copilot-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
};

export const CopilotChatView: React.FC = () => {
  const { user } = useAuth();
  const { dashboard, openActionAgentWithObjective } = useFinancial();

  const [sessions, setSessions] = useState<CopilotSession[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<CopilotMessage[]>([]);
  const [isLoadingSessions, setIsLoadingSessions] = useState(true);
  const [isLoadingMessages, setIsLoadingMessages] = useState(false);
  const [isSending, setIsSending] = useState(false);

  const [input, setInput] = useState('');
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [pendingRetry, setPendingRetry] = useState<{
    sessionId: string | null;
    content: string;
    idempotencyKey: string;
  } | null>(null);

  const [editingSessionId, setEditingSessionId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState('');

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const sendInFlightRef = useRef(false);

  const scrollToBottom = useCallback(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, []);

  useEffect(() => {
    scrollToBottom();
  }, [messages, isSending, scrollToBottom]);

  const loadSessionMessages = useCallback(async (sessionId: string, signal?: AbortSignal) => {
    setIsLoadingMessages(true);
    setErrorBanner(null);
    try {
      const detail = await copilotApi.getSession(sessionId, signal);
      setMessages(detail.messages);
    } catch (err) {
      if (err instanceof Error && err.name === 'AbortError') return;
      setErrorBanner(
        err instanceof ApiError
          ? err.message
          : 'Unable to load conversation messages from server.'
      );
    } finally {
      setIsLoadingMessages(false);
    }
  }, []);

  const loadSessions = useCallback(
    async (signal?: AbortSignal, showSpinner = true) => {
      if (showSpinner) {
        setIsLoadingSessions(true);
        setErrorBanner(null);
      }
      try {
        const list = await copilotApi.listSessions(signal);
        setSessions(list);
        if (list.length > 0) {
          const targetId = list[0].id;
          setActiveSessionId(targetId);
          await loadSessionMessages(targetId, signal);
        } else {
          setActiveSessionId(null);
          setMessages([]);
        }
      } catch (err) {
        if (err instanceof Error && err.name === 'AbortError') return;
        setErrorBanner(
          err instanceof ApiError
            ? err.message
            : 'Unable to load AI Copilot sessions.'
        );
      } finally {
        setIsLoadingSessions(false);
      }
    },
    [loadSessionMessages]
  );

  // Load persisted Copilot sessions for the current user key.
  useEffect(() => {
    if (!user?.id) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      void loadSessions(controller.signal, false);
    }, 0);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [user?.id, loadSessions]);

  const handleSelectSession = async (sessionId: string) => {
    if (sessionId === activeSessionId || isSending) return;
    setActiveSessionId(sessionId);
    setPendingRetry(null);
    await loadSessionMessages(sessionId);
  };

  const handleCreateSession = async () => {
    if (isSending) return;
    setErrorBanner(null);
    setPendingRetry(null);
    try {
      const created = await copilotApi.createSession('New Copilot Chat');
      setSessions((prev) => [created, ...prev]);
      setActiveSessionId(created.id);
      setMessages([]);
    } catch (err) {
      setErrorBanner(
        err instanceof ApiError ? err.message : 'Failed to create a new chat session.'
      );
    }
  };

  const startRename = (session: CopilotSession) => {
    setEditingSessionId(session.id);
    setEditingTitle(session.title);
  };

  const commitRename = async (sessionId: string) => {
    const trimmed = editingTitle.trim();
    if (!trimmed) {
      setEditingSessionId(null);
      return;
    }
    try {
      const updated = await copilotApi.renameSession(sessionId, trimmed);
      setSessions((prev) => prev.map((s) => (s.id === sessionId ? updated : s)));
      setEditingSessionId(null);
    } catch (err) {
      setErrorBanner(err instanceof ApiError ? err.message : 'Failed to rename session.');
    }
  };

  const handleDeleteSession = async (sessionId: string) => {
    if (isSending) return;
    setErrorBanner(null);
    try {
      await copilotApi.deleteSession(sessionId);
      const remaining = sessions.filter((s) => s.id !== sessionId);
      setSessions(remaining);
      if (activeSessionId === sessionId) {
        if (remaining.length > 0) {
          setActiveSessionId(remaining[0].id);
          await loadSessionMessages(remaining[0].id);
        } else {
          setActiveSessionId(null);
          setMessages([]);
        }
      }
    } catch (err) {
      setErrorBanner(err instanceof ApiError ? err.message : 'Failed to delete session.');
    }
  };

  const submitPrompt = async (
    rawText: string,
    existingIdempotencyKey?: string,
    targetSessionOverride?: string | null
  ) => {
    const trimmed = rawText.trim();
    if (!trimmed || sendInFlightRef.current) return;

    sendInFlightRef.current = true;
    setIsSending(true);
    setErrorBanner(null);
    setPendingRetry(null);

    const idempotencyKey = existingIdempotencyKey ?? generateIdempotencyKey();
    let targetSessionId = targetSessionOverride ?? activeSessionId;

    try {
      if (!targetSessionId) {
        const created = await copilotApi.createSession('Financial Copilot');
        targetSessionId = created.id;
        setSessions((prev) => [created, ...prev]);
        setActiveSessionId(created.id);
      }

      if (!existingIdempotencyKey) {
        setInput('');
      }

      const response = await copilotApi.sendMessage(targetSessionId, {
        content: trimmed,
        idempotencyKey,
      });

      setMessages((prev) => {
        const filtered = prev.filter(
          (m) =>
            m.id !== response.userMessage.id && m.id !== response.assistantMessage.id
        );
        return [...filtered, response.userMessage, response.assistantMessage];
      });

      // Refresh session metadata so title auto-rename, count, and timestamp stay synced.
      const refreshedSessions = await copilotApi.listSessions();
      setSessions(refreshedSessions);
    } catch (err) {
      const friendly =
        err instanceof ApiError
          ? err.message
          : 'Failed to reach Gemini AI Copilot. Please try again.';
      setErrorBanner(friendly);
      setPendingRetry({
        sessionId: targetSessionId,
        content: trimmed,
        idempotencyKey,
      });
    } finally {
      sendInFlightRef.current = false;
      setIsSending(false);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    void submitPrompt(input);
  };

  const activeSession = sessions.find((s) => s.id === activeSessionId) ?? null;

  return (
    <div className="h-[calc(100vh-8.5rem)] min-h-[540px] flex flex-col lg:flex-row gap-4 max-w-6xl mx-auto">
      {/* Persistent Chat Sessions Sidebar */}
      <aside className="w-full lg:w-72 shrink-0 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl flex flex-col overflow-hidden shadow-sm">
        <div className="p-3.5 border-b border-slate-200 dark:border-slate-700 flex items-center justify-between gap-2 bg-white dark:bg-slate-800">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-700 dark:text-slate-200">
              Conversations
            </p>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">Saved in PostgreSQL</p>
          </div>
          <button
            type="button"
            onClick={() => void handleCreateSession()}
            disabled={isSending}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-[#9333EA] hover:bg-[#7E22CE] dark:bg-[#A855F7] dark:hover:bg-[#9333EA] text-white text-xs font-semibold transition-colors shadow-sm disabled:opacity-50"
          >
            <MessageSquarePlus className="w-3.5 h-3.5" />
            New Chat
          </button>
        </div>

        <div className="flex-1 min-h-0 overflow-y-auto p-2.5 space-y-1.5 max-h-44 lg:max-h-none bg-white dark:bg-slate-800">
          {isLoadingSessions ? (
            <div className="text-xs text-slate-500 dark:text-slate-400 px-3 py-4 text-center">
              Loading sessions...
            </div>
          ) : sessions.length === 0 ? (
            <div className="text-xs text-slate-500 dark:text-slate-400 px-3 py-4 text-center">
              No chats yet. Ask a financial question to start your first session.
            </div>
          ) : (
            sessions.map((session) => {
              const isActive = session.id === activeSessionId;
              const isEditing = editingSessionId === session.id;
              return (
                <div
                  key={session.id}
                  className={`group rounded-xl border px-3 py-2.5 transition-colors ${
                    isActive
                      ? 'bg-[#F3E8FF] border-purple-200 text-slate-900 dark:bg-purple-500/15 dark:border-purple-500/40 dark:text-slate-50'
                      : 'bg-white border-slate-200/80 text-slate-700 hover:border-purple-200 hover:bg-slate-50 dark:bg-slate-800 dark:border-slate-700/80 dark:text-slate-300 dark:hover:border-slate-600 dark:hover:bg-slate-700/60'
                  }`}
                >
                  {isEditing ? (
                    <div className="flex items-center gap-1">
                      <input
                        type="text"
                        value={editingTitle}
                        onChange={(e) => setEditingTitle(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') void commitRename(session.id);
                          if (e.key === 'Escape') setEditingSessionId(null);
                        }}
                        className="flex-1 min-w-0 bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-lg px-2 py-1 text-xs text-slate-900 dark:text-slate-100 focus:outline-none focus:border-purple-600 dark:focus:border-purple-400"
                        maxLength={180}
                        autoFocus
                      />
                      <button
                        type="button"
                        onClick={() => void commitRename(session.id)}
                        className="p-1 text-emerald-600 hover:text-emerald-700 dark:text-emerald-400 dark:hover:text-emerald-300"
                        aria-label="Save title"
                      >
                        <Check className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingSessionId(null)}
                        className="p-1 text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200"
                        aria-label="Cancel rename"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  ) : (
                    <div className="flex items-start justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => void handleSelectSession(session.id)}
                        className="flex-1 min-w-0 text-left"
                      >
                        <p
                          className={`text-xs font-semibold truncate ${
                            isActive
                              ? 'text-purple-900 dark:text-purple-100'
                              : 'text-slate-900 dark:text-slate-100'
                          }`}
                        >
                          {session.title}
                        </p>
                        <p className="text-[11px] text-slate-500 dark:text-slate-400 truncate mt-0.5">
                          {session.messageCount} msg{session.messageCount === 1 ? '' : 's'}
                          {session.lastMessagePreview
                            ? ` • ${session.lastMessagePreview}`
                            : ''}
                        </p>
                      </button>
                      <div className="flex items-center gap-0.5 opacity-80 group-hover:opacity-100">
                        <button
                          type="button"
                          onClick={() => startRename(session)}
                          className="p-1 rounded text-slate-500 hover:text-slate-900 hover:bg-slate-200/70 dark:text-slate-400 dark:hover:text-white dark:hover:bg-slate-700"
                          title="Rename session"
                          aria-label="Rename session"
                        >
                          <Edit3 className="w-3 h-3" />
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDeleteSession(session.id)}
                          disabled={isSending}
                          className="p-1 rounded text-slate-500 hover:text-red-600 hover:bg-red-50 dark:text-slate-400 dark:hover:text-red-400 dark:hover:bg-red-500/10 disabled:opacity-40"
                          title="Delete session"
                          aria-label="Delete session"
                        >
                          <Trash2 className="w-3 h-3" />
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>
      </aside>

      {/* Main Copilot Workspace */}
      <div className="flex-1 min-w-0 min-h-0 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl flex flex-col overflow-hidden shadow-sm">
        {/* Header & External AI Privacy Disclosure */}
        <div className="shrink-0 px-5 py-3.5 border-b border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-9 h-9 rounded-xl bg-[#9333EA] dark:bg-[#A855F7] flex items-center justify-center shrink-0 shadow-sm">
              <Bot className="w-5 h-5 text-white" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <h2 className="text-sm font-bold text-slate-900 dark:text-slate-50 truncate">
                  {activeSession ? activeSession.title : 'FinPilot AI Financial Copilot'}
                </h2>
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider bg-purple-50 text-purple-700 border border-purple-200 dark:bg-purple-500/15 dark:text-purple-300 dark:border-purple-500/30">
                  <Sparkles className="w-2.5 h-2.5" />
                  Gemini Powered
                </span>
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Grounded in your live PostgreSQL balances, transactions, and savings goals
                {dashboard ? ` • Balance ₹${formatInr(dashboard.totalBalance)}` : ''}
              </p>
            </div>
          </div>

          <div className="inline-flex items-center gap-1.5 text-[11px] text-slate-600 dark:text-slate-300 bg-slate-50 dark:bg-slate-900/70 border border-slate-200 dark:border-slate-700 rounded-lg px-2.5 py-1.5">
            <ShieldCheck className="w-3.5 h-3.5 text-[#059669] dark:text-emerald-400 shrink-0" />
            <span>
              External Gemini AI sends redacted financial metrics only (never passwords, emails, or tokens).
            </span>
          </div>
        </div>

        {/* Messages Feed */}
        <div className="flex-1 min-h-0 overflow-y-auto px-4 sm:px-6 py-5 pb-6 space-y-5 bg-white dark:bg-slate-800">
          {isLoadingMessages ? (
            <div className="flex items-center justify-center h-full text-sm text-slate-500 dark:text-slate-400">
              Loading conversation history...
            </div>
          ) : messages.length === 0 ? (
            <div className="max-w-2xl mx-auto my-auto py-8 text-center space-y-5">
              <div className="w-12 h-12 rounded-2xl bg-[#F3E8FF] border border-purple-200 dark:bg-purple-500/15 dark:border-purple-500/30 flex items-center justify-center mx-auto text-[#9333EA] dark:text-purple-300">
                <Sparkles className="w-6 h-6" />
              </div>
              <div className="space-y-1.5">
                <h3 className="text-lg font-bold text-slate-900 dark:text-slate-50">
                  Ask FinPilot AI Copilot Anything About Your Finances
                </h3>
                <p className="text-sm text-slate-600 dark:text-slate-400">
                  Responses use your real backend calculations (income, expenses, emergency buffer,
                  cashflow trends, and goal progress) paired with Google Gemini reasoning.
                </p>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-left">
                {STARTER_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    disabled={isSending}
                    onClick={() => void submitPrompt(prompt)}
                    className="p-3.5 rounded-xl bg-slate-50 hover:bg-[#F3E8FF]/70 border border-slate-200 hover:border-purple-300 text-xs font-medium text-slate-800 dark:bg-slate-900/60 dark:hover:bg-slate-700/70 dark:border-slate-700 dark:hover:border-purple-500/50 dark:text-slate-100 transition-colors shadow-2xs disabled:opacity-50"
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg) => {
              const isUser = msg.sender === 'user';
              return (
                <div
                  key={msg.id}
                  className={`flex gap-3.5 ${isUser ? 'flex-row-reverse' : 'flex-row'}`}
                >
                  <div
                    className={`w-8 h-8 rounded-xl flex items-center justify-center shrink-0 mt-0.5 ${
                      isUser
                        ? 'bg-[#F3E8FF] text-[#7E22CE] border border-purple-200 dark:bg-purple-500/20 dark:text-purple-300 dark:border-purple-500/30'
                        : 'bg-[#9333EA] dark:bg-[#A855F7] text-white shadow-xs'
                    }`}
                  >
                    {isUser ? (
                      <UserIcon className="w-4 h-4" />
                    ) : (
                      <Bot className="w-4 h-4" />
                    )}
                  </div>

                  <div
                    className={`flex flex-col max-w-[85%] lg:max-w-[78%] ${
                      isUser ? 'items-end' : 'items-start'
                    }`}
                  >
                    <div
                      className={`rounded-2xl px-4 py-3.5 ${
                        isUser
                          ? 'bg-[#9333EA] text-white rounded-tr-sm shadow-xs'
                          : 'bg-[#F1F5F9] border border-slate-200 text-[#0F172A] dark:bg-slate-700/60 dark:border-slate-700 dark:text-slate-100 rounded-tl-sm shadow-2xs w-full'
                      }`}
                    >
                      {isUser ? (
                        <p className="text-sm whitespace-pre-wrap leading-relaxed">{msg.content}</p>
                      ) : (
                        <SafeMarkdownContent content={msg.content} />
                      )}

                      {/* Structured Financial Data Cards */}
                      {!isUser && msg.dataCards.length > 0 && (
                        <div className="mt-4 grid grid-cols-1 md:grid-cols-2 gap-3">
                          {msg.dataCards.map((card, idx) => (
                            <div
                              key={`${card.type}-${idx}`}
                              className={`rounded-xl border p-3.5 ${cardBadgeClasses(card.type)}`}
                            >
                              <div className="flex items-center gap-1.5 text-xs font-semibold mb-2.5">
                                {card.type === 'anomaly' ? (
                                  <AlertTriangle className="w-3.5 h-3.5 shrink-0 text-[#DC2626] dark:text-red-400" />
                                ) : (
                                  <TrendingUp className="w-3.5 h-3.5 shrink-0 text-[#059669] dark:text-emerald-400" />
                                )}
                                <span className="truncate">{card.title}</span>
                              </div>
                              <div className="space-y-1.5 text-xs">
                                {card.details.map((detail, dIdx) => (
                                  <div
                                    key={dIdx}
                                    className="flex items-center justify-between gap-3 py-1 border-b border-slate-200/80 dark:border-slate-700/80 last:border-b-0"
                                  >
                                    <span className="text-slate-600 dark:text-slate-300">
                                      {detail.label}
                                    </span>
                                    <span className="font-semibold text-slate-900 dark:text-white text-right">
                                      {detail.value}
                                    </span>
                                  </div>
                                ))}
                              </div>
                            </div>
                          ))}
                        </div>
                      )}

                      {/* Insights */}
                      {!isUser && msg.insights.length > 0 && (
                        <div className="mt-4 pt-3 border-t border-slate-200 dark:border-slate-600/70 space-y-1.5">
                          <div className="flex items-center gap-1.5 text-xs font-semibold text-[#D97706] dark:text-amber-300">
                            <Lightbulb className="w-3.5 h-3.5" />
                            Key Insights
                          </div>
                          <ul className="space-y-1 text-xs text-slate-700 dark:text-slate-200">
                            {msg.insights.map((insight, idx) => (
                              <li key={idx} className="flex items-start gap-2">
                                <span className="text-[#D97706] dark:text-amber-400 mt-0.5">•</span>
                                <span>{insight}</span>
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}

                      {/* Recommendations */}
                      {!isUser && msg.recommendations.length > 0 && (
                        <div className="mt-3 pt-3 border-t border-slate-200 dark:border-slate-600/70 space-y-1.5">
                          <div className="flex items-center gap-1.5 text-xs font-semibold text-[#059669] dark:text-emerald-300">
                            <CheckCircle2 className="w-3.5 h-3.5" />
                            Recommended Next Steps (Advisory)
                          </div>
                          <ul className="space-y-1 text-xs text-slate-700 dark:text-slate-200">
                            {msg.recommendations.map((rec, idx) => (
                              <li key={idx} className="flex items-start gap-2">
                                <span className="text-[#059669] dark:text-emerald-400 mt-0.5">→</span>
                                <span>{rec}</span>
                              </li>
                            ))}
                          </ul>
                          <div className="pt-2">
                            <button
                              type="button"
                              onClick={() => openActionAgentWithObjective(msg.recommendations[0])}
                              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#F3E8FF] hover:bg-purple-200/70 border border-purple-200 text-[11px] font-semibold text-[#7E22CE] dark:bg-purple-500/15 dark:hover:bg-purple-500/25 dark:border-purple-500/40 dark:text-purple-200 transition-colors"
                            >
                              <Zap className="w-3.5 h-3.5 text-[#9333EA] dark:text-purple-300" />
                              Draft Plan in Action Agent (Requires Approval)
                            </button>
                          </div>
                        </div>
                      )}

                      {/* Disclaimers */}
                      {!isUser && msg.disclaimers.length > 0 && (
                        <div className="mt-3 pt-2.5 border-t border-slate-200 dark:border-slate-600/70 text-[11px] text-slate-500 dark:text-slate-400 space-y-1">
                          {msg.disclaimers.map((disclaimer, idx) => (
                            <p key={idx}>{disclaimer}</p>
                          ))}
                        </div>
                      )}
                    </div>

                    {/* Follow-up Suggested Questions */}
                    {!isUser && msg.suggestedQuestions.length > 0 && (
                      <div className="flex flex-wrap gap-2 mt-2.5">
                        {msg.suggestedQuestions.map((question, idx) => (
                          <button
                            key={idx}
                            type="button"
                            disabled={isSending}
                            onClick={() => void submitPrompt(question)}
                            className="text-xs font-medium px-3 py-1.5 rounded-full bg-white hover:bg-[#F3E8FF] border border-slate-200 hover:border-purple-300 text-slate-700 hover:text-[#7E22CE] dark:bg-slate-800 dark:border-slate-700 dark:hover:border-purple-500/50 dark:text-slate-200 dark:hover:text-purple-300 transition-colors disabled:opacity-50"
                          >
                            {question}
                          </button>
                        ))}
                      </div>
                    )}

                    <span className="text-[11px] font-medium text-slate-500 dark:text-slate-400 mt-1.5 px-1">
                      {formatRelativeTimestamp(msg.createdAt)}
                    </span>
                  </div>
                </div>
              );
            })
          )}

          {isSending && (
            <div className="flex gap-3.5 items-start">
              <div className="w-8 h-8 rounded-xl bg-[#9333EA] dark:bg-[#A855F7] flex items-center justify-center shrink-0">
                <Bot className="w-4 h-4 text-white" />
              </div>
              <div className="bg-[#F1F5F9] dark:bg-slate-700/60 border border-slate-200 dark:border-slate-700 rounded-2xl rounded-tl-sm px-4 py-3 text-xs font-medium text-slate-700 dark:text-slate-200 flex items-center gap-2">
                <span className="w-2 h-2 rounded-full bg-[#9333EA] dark:bg-purple-400 animate-pulse" />
                Analyzing your live financial metrics with Google Gemini...
              </div>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        {/* Error & Retry Banner */}
        {errorBanner && (
          <div className="shrink-0 mx-4 sm:mx-6 mb-2 px-3.5 py-2.5 rounded-xl bg-red-50 border border-red-200 text-xs text-red-800 dark:bg-red-950/40 dark:border-red-500/35 dark:text-red-200 flex items-center justify-between gap-3">
            <div className="flex items-center gap-2 min-w-0">
              <AlertCircle className="w-4 h-4 text-[#DC2626] dark:text-red-400 shrink-0" />
              <span className="truncate font-medium">{errorBanner}</span>
            </div>
            {pendingRetry && (
              <button
                type="button"
                disabled={isSending}
                onClick={() =>
                  void submitPrompt(
                    pendingRetry.content,
                    pendingRetry.idempotencyKey,
                    pendingRetry.sessionId
                  )
                }
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white hover:bg-red-100 border border-red-200 text-[#DC2626] dark:bg-red-500/20 dark:hover:bg-red-500/30 dark:border-red-500/40 dark:text-red-100 font-semibold shrink-0 transition-colors"
              >
                <RefreshCw className="w-3 h-3" />
                Retry
              </button>
            )}
          </div>
        )}

        {/* Composer */}
        <form
          onSubmit={handleSubmit}
          className="shrink-0 p-3.5 sm:px-5 border-t border-slate-200 dark:border-slate-700 bg-slate-50/80 dark:bg-slate-900/50"
        >
          <div className="relative flex items-center gap-2">
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              disabled={isSending}
              maxLength={4000}
              placeholder="Ask about your budget, savings goals, cashflow trends, or anomalies..."
              className="flex-1 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-slate-100 rounded-xl px-4 py-3 text-sm focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] focus:ring-2 focus:ring-purple-600/20 dark:focus:ring-purple-400/20 transition-all placeholder:text-slate-400 dark:placeholder:text-slate-500 disabled:bg-slate-100 dark:disabled:bg-slate-800 disabled:opacity-70"
            />
            <button
              type="submit"
              disabled={!input.trim() || isSending}
              aria-label="Send message"
              className="inline-flex items-center gap-1.5 px-4 py-3 rounded-xl bg-[#9333EA] hover:bg-[#7E22CE] dark:bg-[#A855F7] dark:hover:bg-[#9333EA] text-white text-sm font-semibold transition-colors shadow-xs disabled:opacity-50"
            >
              <Send className="w-4 h-4" />
              <span className="hidden sm:inline">Send</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
