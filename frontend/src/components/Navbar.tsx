import React from 'react';
import { Bell, Menu, Moon, Plus, Sun, User, Zap } from 'lucide-react';
import { useAuth } from '../context/auth-context';
import { useFinancial } from '../context/financial-context';
import { useTheme } from '../context/theme-context';
import { formatInr } from '../types';

interface NavbarProps {
  onOpenMobileMenu: () => void;
  onOpenQuickAdd: () => void;
  onOpenProfile: () => void;
}

export const Navbar: React.FC<NavbarProps> = ({
  onOpenMobileMenu,
  onOpenQuickAdd,
  onOpenProfile,
}) => {
  const { user } = useAuth();
  const { unreadAlertCount, setActiveTab, dashboard } = useFinancial();
  const { theme, toggleTheme } = useTheme();

  return (
    <header className="sticky top-0 z-30 w-full bg-white dark:bg-slate-800 border-b border-slate-200 dark:border-slate-700 px-4 md:px-8 py-3 flex items-center justify-between shadow-2xs transition-colors">
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          aria-label="Open navigation menu"
          className="p-2 text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700 md:hidden cursor-pointer"
        >
          <Menu className="w-5 h-5" />
        </button>

        <div>
          <h1 className="text-base md:text-lg font-bold text-slate-900 dark:text-slate-50 tracking-tight flex items-center gap-2">
            <span>Financial Overview</span>
            <span className="hidden sm:inline-block text-xs font-semibold text-[#7E22CE] dark:text-purple-300 bg-[#F3E8FF] dark:bg-purple-500/15 px-2.5 py-0.5 rounded-full border border-purple-200 dark:border-purple-500/30">
              Action Mode Ready
            </span>
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400 hidden sm:block">
            AI copilot & autonomous action planner for personal financial optimization
          </p>
        </div>
      </div>

      <div className="flex items-center gap-2 md:gap-3">
        {/* Launch action agent button */}
        <button
          type="button"
          onClick={() => setActiveTab('action-agent')}
          className="hidden lg:flex items-center gap-2 px-3.5 py-2 rounded-xl bg-[#9333EA] hover:bg-[#7E22CE] dark:bg-[#A855F7] dark:hover:bg-[#9333EA] text-white text-xs font-semibold shadow-xs transition-colors cursor-pointer"
        >
          <Zap className="w-3.5 h-3.5 fill-current" />
          <span>Launch Action Agent</span>
        </button>

        {/* Quick Add Transaction Modal trigger */}
        <button
          type="button"
          onClick={onOpenQuickAdd}
          className="flex items-center gap-1.5 px-3 py-2 rounded-xl bg-white dark:bg-slate-900 hover:bg-slate-50 dark:hover:bg-slate-700 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 text-xs font-semibold shadow-2xs transition-colors cursor-pointer"
        >
          <Plus className="w-3.5 h-3.5 text-[#9333EA] dark:text-purple-400" />
          <span className="hidden sm:inline">Add Transaction</span>
        </button>

        {/* Theme Switcher */}
        <button
          type="button"
          onClick={toggleTheme}
          aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
          title={theme === 'dark' ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
          className="p-2 rounded-xl bg-white dark:bg-slate-900 hover:bg-slate-50 dark:hover:bg-slate-700 border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:text-[#9333EA] dark:hover:text-purple-400 transition-colors cursor-pointer shadow-2xs"
        >
          {theme === 'dark' ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
        </button>

        {/* Notifications Icon */}
        <button
          type="button"
          onClick={() => setActiveTab('alerts')}
          aria-label="Smart Alerts"
          className="relative p-2 rounded-xl bg-white dark:bg-slate-900 hover:bg-slate-50 dark:hover:bg-slate-700 border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white transition-colors cursor-pointer shadow-2xs"
          title="Smart Alerts"
        >
          <Bell className="w-4 h-4" />
          {unreadAlertCount > 0 && (
            <span className="absolute -top-1 -right-1 flex h-4 w-4 items-center justify-center rounded-full bg-[#DC2626] text-[10px] font-bold text-white shadow-sm">
              {unreadAlertCount}
            </span>
          )}
        </button>

        {/* Profile trigger */}
        <button
          type="button"
          onClick={onOpenProfile}
          aria-label="Account and Security"
          className="p-2 rounded-xl bg-white dark:bg-slate-900 hover:bg-slate-50 dark:hover:bg-slate-700 border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:text-[#9333EA] dark:hover:text-purple-400 transition-colors cursor-pointer shadow-2xs"
          title={user?.email ?? 'Account & Security'}
        >
          <User className="w-4 h-4" />
        </button>

        {/* Live Balance Pill */}
        <div className="hidden sm:flex items-center gap-2 pl-3 border-l border-slate-200 dark:border-slate-700">
          <div className="text-right">
            <span className="text-[10px] uppercase font-bold text-slate-500 dark:text-slate-400 block tracking-wider">
              Live Balance
            </span>
            <span className="text-xs font-bold font-mono text-slate-900 dark:text-slate-50">
              ₹{formatInr(dashboard?.totalBalance ?? '0')}
            </span>
          </div>
        </div>
      </div>
    </header>
  );
};
