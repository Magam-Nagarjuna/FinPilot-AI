import React from 'react';
import {
  LayoutDashboard,
  Bot,
  Zap,
  ReceiptIndianRupee,
  Target,
  Bell,
  ShieldCheck,
  Sparkles,
  ChevronRight,
  TrendingUp,
  X,
  CreditCard,
  LogOut,
} from 'lucide-react';
import { useAuth } from '../context/auth-context';
import { useFinancial } from '../context/financial-context';
import { FinancialTab, formatInr } from '../types';

interface SidebarProps {
  mobileOpen: boolean;
  setMobileOpen: (open: boolean) => void;
  onOpenProfile: () => void;
  onOpenAccounts: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  mobileOpen,
  setMobileOpen,
  onOpenProfile,
  onOpenAccounts,
}) => {
  const { user, logout } = useAuth();
  const { activeTab, setActiveTab, unreadAlertCount, activePlan } = useFinancial();

  const navItems: Array<{
    id: FinancialTab;
    label: string;
    icon: typeof LayoutDashboard;
    badge: string | null;
    desc: string;
  }> = [
    {
      id: 'dashboard',
      label: 'Financial Dashboard',
      icon: LayoutDashboard,
      badge: null,
      desc: 'Balance, cashflow & KPIs',
    },
    {
      id: 'action-agent',
      label: 'Action Agent',
      icon: Zap,
      badge: 'HITL',
      desc: 'Goal planner & execution',
    },
    {
      id: 'copilot',
      label: 'AI Copilot Chat',
      icon: Bot,
      badge: 'Gemini',
      desc: 'Gemini financial Q&A',
    },
    {
      id: 'transactions',
      label: 'Transactions & Anomaly',
      icon: ReceiptIndianRupee,
      badge: null,
      desc: 'Auditing & categorization',
    },
    {
      id: 'goals',
      label: 'Savings Goals',
      icon: Target,
      badge: null,
      desc: 'Target vaults & deadlines',
    },
    {
      id: 'alerts',
      label: 'Smart Alerts',
      icon: Bell,
      badge: unreadAlertCount > 0 ? `${unreadAlertCount} new` : null,
      desc: 'Limit & due date alerts',
    },
  ];

  return (
    <>
      {/* Mobile backdrop */}
      {mobileOpen && (
        <div
          className="fixed inset-0 bg-slate-900/50 z-40 md:hidden"
          onClick={() => setMobileOpen(false)}
        />
      )}

      <aside
        className={`fixed top-0 left-0 h-screen w-72 bg-white dark:bg-slate-800 border-r border-slate-200 dark:border-slate-700 z-50 flex flex-col transition-transform duration-300 md:translate-x-0 shadow-sm ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        {/* Brand Header */}
        <div className="p-6 border-b border-slate-200 dark:border-slate-700 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="relative">
              <div className="w-10 h-10 rounded-xl bg-[#9333EA] dark:bg-[#A855F7] flex items-center justify-center shadow-sm">
                <Zap className="w-5 h-5 text-white fill-purple-200" />
              </div>
              <span className="absolute -top-0.5 -right-0.5 flex h-2.5 w-2.5 rounded-full bg-[#059669] ring-2 ring-white dark:ring-slate-800" />
            </div>
            <div>
              <div className="flex items-center gap-1.5">
                <span className="font-bold text-lg tracking-tight text-slate-900 dark:text-slate-50">
                  FinPilot
                </span>
                <span className="text-[10px] font-semibold uppercase tracking-wider bg-[#F3E8FF] dark:bg-purple-500/20 text-[#7E22CE] dark:text-purple-300 px-1.5 py-0.5 rounded border border-purple-200 dark:border-purple-500/30">
                  AI
                </span>
              </div>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 font-medium">
                Agentic Financial Intelligence
              </p>
            </div>
          </div>
          <button
            type="button"
            aria-label="Close navigation menu"
            className="md:hidden text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white p-1"
            onClick={() => setMobileOpen(false)}
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Authenticated Workspace Card */}
        <div className="px-3.5 py-3 mx-3 my-3 rounded-xl bg-[#F1F5F9] dark:bg-slate-900/70 border border-slate-200 dark:border-slate-700 flex items-center gap-3">
          <button
            type="button"
            onClick={onOpenAccounts}
            className="w-9 h-9 rounded-xl bg-[#F3E8FF] dark:bg-purple-500/20 text-[#7E22CE] dark:text-purple-300 border border-purple-200 dark:border-purple-500/30 flex items-center justify-center font-bold text-sm shrink-0 hover:bg-purple-200/70 dark:hover:bg-purple-500/30 transition cursor-pointer"
            title="Manage Financial Accounts"
          >
            <CreditCard className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={onOpenProfile}
            className="min-w-0 flex-1 text-left cursor-pointer group"
            title="Account & Security Settings"
          >
            <p className="text-xs font-bold text-slate-900 dark:text-slate-100 truncate group-hover:text-[#9333EA] dark:group-hover:text-purple-400">
              {user?.fullName ?? 'Account'}
            </p>
            <p className="text-[11px] text-slate-500 dark:text-slate-400 truncate font-mono">
              {user?.planLabel ?? 'PostgreSQL Live'}
            </p>
          </button>
          <div className="flex items-center gap-1 bg-emerald-50 dark:bg-emerald-500/15 text-[#059669] dark:text-emerald-300 px-2 py-0.5 rounded text-[10px] font-semibold border border-emerald-200 dark:border-emerald-500/30">
            <ShieldCheck className="w-3 h-3" />
            <span>Live</span>
          </div>
        </div>

        {/* Navigation items */}
        <nav className="flex-1 px-3 space-y-1.5 overflow-y-auto py-2">
          <div className="px-3 pb-1 text-[11px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
            Tools & Features
          </div>
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  setActiveTab(item.id);
                  setMobileOpen(false);
                }}
                className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-left transition-colors group relative cursor-pointer ${
                  isActive
                    ? 'bg-[#F3E8FF] dark:bg-purple-500/15 text-[#7E22CE] dark:text-purple-100 font-semibold border border-purple-200 dark:border-purple-500/40'
                    : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white hover:bg-slate-50 dark:hover:bg-slate-700/60 border border-transparent'
                }`}
              >
                <div
                  className={`p-2 rounded-lg transition-colors ${
                    isActive
                      ? 'bg-[#9333EA] dark:bg-[#A855F7] text-white shadow-xs'
                      : 'bg-[#F1F5F9] dark:bg-slate-700 text-slate-500 dark:text-slate-300 group-hover:bg-[#F3E8FF] dark:group-hover:bg-purple-500/20 group-hover:text-[#7E22CE] dark:group-hover:text-purple-300'
                  }`}
                >
                  <Icon className="w-4 h-4" />
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center justify-between gap-1.5">
                    <span className="text-sm truncate">{item.label}</span>
                    {item.badge && (
                      <span
                        className={`text-[10px] px-1.5 py-0.5 rounded-full font-semibold border shrink-0 ${
                          item.badge.includes('new')
                            ? 'bg-amber-50 dark:bg-amber-500/15 text-[#D97706] dark:text-amber-300 border-amber-200 dark:border-amber-500/30'
                            : 'bg-[#F3E8FF] dark:bg-purple-500/20 text-[#7E22CE] dark:text-purple-300 border-purple-200 dark:border-purple-500/30'
                        }`}
                      >
                        {item.badge}
                      </span>
                    )}
                  </div>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400 truncate group-hover:text-slate-600 dark:group-hover:text-slate-300">
                    {item.desc}
                  </p>
                </div>
                {isActive && (
                  <ChevronRight className="w-4 h-4 text-[#9333EA] dark:text-purple-400 shrink-0" />
                )}
              </button>
            );
          })}
        </nav>

        {/* Safety Lock Info Box */}
        <div className="p-4 m-3 rounded-xl bg-[#F3E8FF] dark:bg-purple-500/10 border border-purple-200 dark:border-purple-500/30 relative overflow-hidden">
          <div className="flex items-center gap-2 mb-1">
            <Sparkles className="w-4 h-4 text-[#9333EA] dark:text-purple-400" />
            <span className="text-xs font-bold text-slate-900 dark:text-slate-100">
              Safe Action Protocol
            </span>
          </div>
          <p className="text-[11px] text-slate-600 dark:text-slate-300 leading-relaxed mb-2.5">
            Every action step requires explicit user review and never moves balances automatically.
          </p>
          <div className="flex items-center gap-1.5 text-[10px] text-[#7E22CE] dark:text-purple-300 font-semibold font-mono">
            <TrendingUp className="w-3.5 h-3.5 shrink-0" />
            <span>
              {activePlan
                ? `₹${formatInr(activePlan.targetSavings)} projected optimization`
                : 'No active optimization plans'}
            </span>
          </div>
        </div>

        {/* Footer Meta */}
        <div className="p-3 border-t border-slate-200 dark:border-slate-700 flex items-center justify-between px-4">
          <span className="text-[11px] text-slate-500 dark:text-slate-400 font-mono font-medium">
            FinPilot AI
          </span>
          <button
            type="button"
            onClick={() => void logout()}
            className="text-[11px] text-slate-600 dark:text-slate-300 hover:text-[#DC2626] dark:hover:text-red-400 font-semibold flex items-center gap-1 transition cursor-pointer"
          >
            <LogOut className="w-3 h-3" />
            <span>Sign out</span>
          </button>
        </div>
      </aside>
    </>
  );
};
