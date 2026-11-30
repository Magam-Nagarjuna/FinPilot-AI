import React, { Suspense, lazy, useState } from 'react';
import { Loader2 } from 'lucide-react';
import { AuthProvider } from './context/AuthContext';
import { FinancialProvider } from './context/FinancialContext';
import { ThemeProvider } from './context/ThemeContext';
import { useAuth } from './context/auth-context';
import { useFinancial } from './context/financial-context';
import { Sidebar } from './components/Sidebar';
import { Navbar } from './components/Navbar';
import { AuthScreen } from './components/AuthScreen';

const DashboardView = lazy(() =>
  import('./views/DashboardView').then((m) => ({ default: m.DashboardView }))
);
const CopilotChatView = lazy(() =>
  import('./views/CopilotChatView').then((m) => ({ default: m.CopilotChatView }))
);
const ActionAgentView = lazy(() =>
  import('./views/ActionAgentView').then((m) => ({ default: m.ActionAgentView }))
);
const TransactionsView = lazy(() =>
  import('./views/TransactionsView').then((m) => ({ default: m.TransactionsView }))
);
const GoalsView = lazy(() =>
  import('./views/GoalsView').then((m) => ({ default: m.GoalsView }))
);
const AlertsView = lazy(() =>
  import('./views/AlertsView').then((m) => ({ default: m.AlertsView }))
);
const AddTransactionModal = lazy(() =>
  import('./components/AddTransactionModal').then((m) => ({ default: m.AddTransactionModal }))
);
const AccountsModal = lazy(() =>
  import('./components/AccountsModal').then((m) => ({ default: m.AccountsModal }))
);
const ProfileModal = lazy(() =>
  import('./components/ProfileModal').then((m) => ({ default: m.ProfileModal }))
);

const ViewFallback: React.FC = () => (
  <div className="min-h-[240px] flex items-center justify-center gap-2.5 text-slate-500 dark:text-slate-400">
    <Loader2 className="w-5 h-5 animate-spin text-purple-600 dark:text-purple-400" />
    <span className="text-xs font-medium">Loading workspace module...</span>
  </div>
);

const AppContent: React.FC = () => {
  const { user } = useAuth();
  const { activeTab } = useFinancial();
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [quickAddOpen, setQuickAddOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [accountsOpen, setAccountsOpen] = useState(false);

  return (
    <div className="min-h-screen bg-[#F8FAFC] dark:bg-[#0F172A] text-slate-900 dark:text-slate-50 flex flex-col font-sans selection:bg-purple-100 selection:text-purple-900 dark:selection:bg-purple-500/30 dark:selection:text-purple-100 transition-colors">
      {/* Sidebar Navigation */}
      <Sidebar
        mobileOpen={mobileSidebarOpen}
        setMobileOpen={setMobileSidebarOpen}
        onOpenProfile={() => setProfileOpen(true)}
        onOpenAccounts={() => setAccountsOpen(true)}
      />

      {/* Main App Workspace */}
      <div className="flex-1 md:pl-72 flex flex-col min-h-screen">
        <Navbar
          onOpenMobileMenu={() => setMobileSidebarOpen(true)}
          onOpenQuickAdd={() => setQuickAddOpen(true)}
          onOpenProfile={() => setProfileOpen(true)}
        />

        <main className="flex-1 p-4 md:p-8 max-w-7xl w-full mx-auto">
          <Suspense fallback={<ViewFallback />}>
            {activeTab === 'dashboard' && (
              <DashboardView onManageAccounts={() => setAccountsOpen(true)} />
            )}
            {activeTab === 'copilot' && <CopilotChatView key={user?.id ?? 'anon'} />}
            {activeTab === 'action-agent' && <ActionAgentView key={user?.id ?? 'anon'} />}
            {activeTab === 'transactions' && (
              <TransactionsView onOpenAdd={() => setQuickAddOpen(true)} />
            )}
            {activeTab === 'goals' && <GoalsView />}
            {activeTab === 'alerts' && <AlertsView />}
          </Suspense>
        </main>
      </div>

      <Suspense fallback={null}>
        {quickAddOpen && (
          <AddTransactionModal
            isOpen={quickAddOpen}
            onClose={() => setQuickAddOpen(false)}
            onOpenAccounts={() => {
              setQuickAddOpen(false);
              setAccountsOpen(true);
            }}
          />
        )}

        {accountsOpen && (
          <AccountsModal isOpen={accountsOpen} onClose={() => setAccountsOpen(false)} />
        )}

        {profileOpen && (
          <ProfileModal isOpen={profileOpen} onClose={() => setProfileOpen(false)} />
        )}
      </Suspense>
    </div>
  );
};

const AuthGate: React.FC = () => {
  const { user, isAuthenticated, isInitializing } = useAuth();

  if (isInitializing) {
    return (
      <div className="min-h-screen bg-[#F8FAFC] dark:bg-[#0F172A] flex flex-col items-center justify-center gap-3 text-slate-600 dark:text-slate-300">
        <Loader2 className="w-7 h-7 animate-spin text-purple-600 dark:text-purple-400" />
        <p className="text-xs font-semibold tracking-wide">Restoring FinPilot AI session...</p>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <AuthScreen />;
  }

  return (
    <FinancialProvider key={user?.id ?? 'anon'}>
      <AppContent />
    </FinancialProvider>
  );
};

export default function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <AuthGate />
      </AuthProvider>
    </ThemeProvider>
  );
}
