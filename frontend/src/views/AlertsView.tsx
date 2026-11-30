import React, { useState } from 'react';
import {
  Bell,
  AlertTriangle,
  AlertCircle,
  Info,
  Sparkles,
  Check,
  CheckCheck,
  Zap,
} from 'lucide-react';
import { useFinancial } from '../context/financial-context';

export const AlertsView: React.FC = () => {
  const { alerts, unreadAlertCount, analyticsOverview, markAlertRead, markAllAlertsRead, setActiveTab } =
    useFinancial();
  const [markingAll, setMarkingAll] = useState(false);

  const getAlertIcon = (type: string) => {
    switch (type) {
      case 'warning':
        return <AlertTriangle className="w-5 h-5 text-[#D97706] dark:text-amber-400" />;
      case 'alert':
        return <AlertCircle className="w-5 h-5 text-[#DC2626] dark:text-red-400" />;
      case 'tip':
        return <Sparkles className="w-5 h-5 text-[#9333EA] dark:text-purple-400" />;
      case 'info':
      default:
        return <Info className="w-5 h-5 text-cyan-600 dark:text-cyan-400" />;
    }
  };

  const getAlertBorder = (type: string) => {
    switch (type) {
      case 'warning':
        return 'border-amber-200 dark:border-amber-500/35 bg-amber-50/70 dark:bg-amber-950/30';
      case 'alert':
        return 'border-red-200 dark:border-red-500/35 bg-red-50/70 dark:bg-red-950/30';
      case 'tip':
        return 'border-purple-200 dark:border-purple-500/35 bg-[#F3E8FF]/70 dark:bg-purple-950/30';
      case 'info':
      default:
        return 'border-cyan-200 dark:border-cyan-500/35 bg-cyan-50/70 dark:bg-cyan-950/30';
    }
  };

  const handleMarkAll = async () => {
    if (markingAll) return;
    setMarkingAll(true);
    try {
      await markAllAlertsRead();
    } finally {
      setMarkingAll(false);
    }
  };

  return (
    <div className="space-y-6 pb-12">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-xl md:text-2xl font-bold text-slate-900 dark:text-slate-50 tracking-tight flex items-center gap-2">
            <Bell className="w-6 h-6 text-[#9333EA] dark:text-purple-400" />
            <span>Smart Alerts & Sentinel Notifications</span>
          </h2>
          <p className="text-xs md:text-sm text-slate-500 dark:text-slate-400">
            Backend-generated warnings for unusual spending, low balances, and goal milestones
          </p>
        </div>

        {unreadAlertCount > 0 && (
          <button
            type="button"
            disabled={markingAll}
            onClick={() => void handleMarkAll()}
            className="px-3.5 py-2 rounded-xl bg-white dark:bg-slate-800 hover:bg-slate-50 dark:hover:bg-slate-700 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 text-xs font-bold flex items-center gap-1.5 shadow-2xs transition cursor-pointer disabled:opacity-50 self-start sm:self-auto"
          >
            <CheckCheck className="w-4 h-4 text-[#9333EA] dark:text-purple-400" />
            <span>Mark All Read ({unreadAlertCount})</span>
          </button>
        )}
      </div>

      {/* ML Unusual Spending & Recurring Reminders Summary */}
      {analyticsOverview &&
        (analyticsOverview.anomalies.anomalies.length > 0 ||
          analyticsOverview.recurringExpenses.items.length > 0) && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {analyticsOverview.anomalies.anomalies.length > 0 && (
              <div className="p-4 rounded-2xl bg-amber-50/80 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-500/35 space-y-2">
                <p className="text-xs font-bold text-amber-900 dark:text-amber-200 flex items-center gap-1.5">
                  <AlertTriangle className="w-4 h-4 text-[#D97706] dark:text-amber-400" />
                  Unusual Spending Monitor ({analyticsOverview.anomalies.detectionMethod.replace(/_/g, ' ')})
                </p>
                {analyticsOverview.anomalies.anomalies.slice(0, 3).map((item) => (
                  <p key={item.transactionId} className="text-xs text-amber-800 dark:text-amber-100">
                    • {item.title} (₹{Number(item.amount).toLocaleString('en-IN')}) — {item.explanation}
                  </p>
                ))}
              </div>
            )}

            {analyticsOverview.recurringExpenses.items.length > 0 && (
              <div className="p-4 rounded-2xl bg-cyan-50/80 dark:bg-cyan-950/30 border border-cyan-200 dark:border-cyan-500/35 space-y-2">
                <p className="text-xs font-bold text-cyan-900 dark:text-cyan-200 flex items-center gap-1.5">
                  <Bell className="w-4 h-4 text-cyan-600 dark:text-cyan-400" />
                  Upcoming Recurring Expenses (Advisory Only)
                </p>
                {analyticsOverview.recurringExpenses.items.slice(0, 3).map((item) => (
                  <p key={`${item.normalizedDescription}-${item.category}`} className="text-xs text-cyan-800 dark:text-cyan-100">
                    • {item.normalizedDescription} (~₹{Number(item.recurringAmount).toLocaleString('en-IN')}{' '}
                    {item.frequency}) • Next est. {item.estimatedNextPaymentDate}
                  </p>
                ))}
              </div>
            )}
          </div>
        )}

      {/* Alert Feed */}
      {alerts.length === 0 ? (
        <div className="p-10 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-center text-sm text-slate-500 dark:text-slate-400">
          No sentinel alerts right now. Alerts appear automatically when unusual spending, low balances, or goal milestones occur.
        </div>
      ) : (
        <div className="space-y-3">
          {alerts.map((alert) => (
            <div
              key={alert.id}
              className={`p-5 rounded-2xl border transition-all flex flex-col sm:flex-row items-start justify-between gap-4 ${
                alert.isRead
                  ? 'border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800/80'
                  : `${getAlertBorder(alert.type)} shadow-2xs`
              }`}
            >
              <div className="flex items-start gap-4">
                <div className="p-2.5 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 shrink-0 mt-0.5 shadow-2xs">
                  {getAlertIcon(alert.type)}
                </div>
                <div>
                  <div className="flex items-center gap-2">
                    <h3 className="text-sm md:text-base font-bold text-slate-900 dark:text-slate-50">
                      {alert.title}
                    </h3>
                    {!alert.isRead && <span className="w-2 h-2 rounded-full bg-[#9333EA] dark:bg-purple-400" />}
                  </div>
                  <p className="text-xs md:text-sm text-slate-600 dark:text-slate-300 mt-1 max-w-2xl leading-relaxed">
                    {alert.message}
                  </p>
                  <span className="text-[11px] text-slate-500 dark:text-slate-400 font-mono mt-2 block">
                    {new Date(alert.createdAt).toLocaleString()} • FinPilot AI Sentinel Engine
                  </span>
                </div>
              </div>

              <div className="flex flex-row sm:flex-col items-center sm:items-end justify-between w-full sm:w-auto gap-2 shrink-0 self-end sm:self-center">
                {alert.actionLabel && (
                  <button
                    type="button"
                    onClick={() => setActiveTab('action-agent')}
                    className="px-3.5 py-1.5 rounded-lg bg-[#9333EA] hover:bg-[#7E22CE] dark:bg-[#A855F7] dark:hover:bg-[#9333EA] text-white text-xs font-bold flex items-center gap-1.5 transition shadow-2xs cursor-pointer"
                  >
                    <Zap className="w-3.5 h-3.5 fill-current" />
                    <span>{alert.actionLabel}</span>
                  </button>
                )}

                {!alert.isRead && (
                  <button
                    type="button"
                    onClick={() => void markAlertRead(alert.id)}
                    className="px-2.5 py-1 text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white text-xs flex items-center gap-1 transition cursor-pointer font-medium"
                  >
                    <Check className="w-3.5 h-3.5" />
                    <span>Mark as read</span>
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
