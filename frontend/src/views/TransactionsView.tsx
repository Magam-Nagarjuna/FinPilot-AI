import React, { useCallback, useEffect, useState } from 'react';
import {
  Search,
  AlertTriangle,
  Trash2,
  Plus,
  TrendingDown,
  TrendingUp,
  Receipt,
  Edit3,
  ChevronLeft,
  ChevronRight,
  Loader2,
} from 'lucide-react';
import { ApiError, transactionsApi } from '../api';
import { AddTransactionModal } from '../components/AddTransactionModal';
import { useFinancial } from '../context/financial-context';
import { formatInr, toDecimalNumber, Transaction, TransactionCategory } from '../types';

const PAGE_SIZE = 10;

export const TransactionsView: React.FC<{ onOpenAdd: () => void }> = ({ onOpenAdd }) => {
  const { accounts, dashboard, analyticsOverview, deleteTransaction } = useFinancial();

  const mlAnomalyById = React.useMemo(
    () =>
      new Map(
        (analyticsOverview?.anomalies.anomalies ?? []).map((item) => [item.transactionId, item])
      ),
    [analyticsOverview]
  );

  const [items, setItems] = useState<Transaction[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [editingTx, setEditingTx] = useState<Transaction | null>(null);

  const [searchTerm, setSearchTerm] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [selectedCategory, setSelectedCategory] = useState<string>('All');
  const [selectedAccountId, setSelectedAccountId] = useState<string>('All');
  const [selectedType, setSelectedType] = useState<'All' | 'income' | 'expense'>('All');
  const [onlyAnomalies, setOnlyAnomalies] = useState(false);
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [sortBy, setSortBy] = useState<'occurred_on' | 'amount'>('occurred_on');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc');
  const [reloadTick, setReloadTick] = useState(0);

  useEffect(() => {
    const debounceTimer = setTimeout(() => {
      setDebouncedSearch(searchTerm.trim());
    }, 300);
    return () => clearTimeout(debounceTimer);
  }, [searchTerm]);

  const categories: string[] = [
    'All',
    'Food & Dining',
    'Housing & Rent',
    'Freelance / Income',
    'Shopping',
    'Education & Books',
    'Entertainment',
    'Transport',
    'Utilities',
    'Investments',
    'Health & Fitness',
  ];

  const triggerReload = useCallback(() => {
    setReloadTick((t) => t + 1);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;

    const loadTransactions = async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await transactionsApi.list(
          {
            search: debouncedSearch || undefined,
            category:
              selectedCategory === 'All'
                ? undefined
                : (selectedCategory as TransactionCategory),
            accountId: selectedAccountId === 'All' ? undefined : selectedAccountId,
            type: selectedType === 'All' ? undefined : selectedType,
            isAnomaly: onlyAnomalies ? true : undefined,
            startDate: startDate || undefined,
            endDate: endDate || undefined,
            sortBy,
            sortOrder,
            limit: PAGE_SIZE,
            offset: page * PAGE_SIZE,
          },
          controller.signal
        );
        if (!active || controller.signal.aborted) return;
        setItems(res.items);
        setTotal(res.total);
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (!active) return;
        setError(err instanceof ApiError ? err.message : 'Unable to load transactions.');
      } finally {
        if (active) setLoading(false);
      }
    };

    void loadTransactions();

    return () => {
      active = false;
      controller.abort();
    };
  }, [
    debouncedSearch,
    selectedCategory,
    selectedAccountId,
    selectedType,
    onlyAnomalies,
    startDate,
    endDate,
    sortBy,
    sortOrder,
    page,
    reloadTick,
    dashboard,
  ]);

  const handleDelete = async (id: string) => {
    if (deletingId) return;
    setError(null);
    setDeletingId(id);
    try {
      await deleteTransaction(id);
      triggerReload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to delete transaction.');
    } finally {
      setDeletingId(null);
    }
  };

  const pageInflow = items
    .filter((t) => t.type === 'income')
    .reduce((sum, t) => sum + toDecimalNumber(t.amount), 0);
  const pageOutflow = items
    .filter((t) => t.type === 'expense')
    .reduce((sum, t) => sum + toDecimalNumber(t.amount), 0);
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="space-y-6 pb-12">
      {/* Header and Controls */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl md:text-2xl font-bold text-slate-900 dark:text-slate-50 tracking-tight flex items-center gap-2">
            <Receipt className="w-6 h-6 text-[#9333EA] dark:text-purple-400" />
            <span>Transaction Management & Anomaly Audit</span>
          </h2>
          <p className="text-xs md:text-sm text-slate-500 dark:text-slate-400">
            Multi-account PostgreSQL ledger with automated outlier flagging and balance reconciliation
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={() => {
              setPage(0);
              setOnlyAnomalies(!onlyAnomalies);
            }}
            className={`px-3 py-2 rounded-xl text-xs font-bold flex items-center gap-1.5 transition cursor-pointer border ${
              onlyAnomalies
                ? 'bg-amber-100 dark:bg-amber-950/50 text-amber-900 dark:text-amber-200 border-amber-300 dark:border-amber-500/40'
                : 'bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200 border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-700'
            }`}
          >
            <AlertTriangle className="w-3.5 h-3.5 text-[#D97706] dark:text-amber-400" />
            <span>Only Anomalies ({dashboard?.anomalyCount ?? 0})</span>
          </button>

          <button
            type="button"
            onClick={onOpenAdd}
            className="px-4 py-2 rounded-xl bg-[#9333EA] hover:bg-[#7E22CE] dark:bg-[#A855F7] dark:hover:bg-[#9333EA] text-white text-xs font-bold flex items-center gap-1.5 shadow-2xs transition cursor-pointer"
          >
            <Plus className="w-4 h-4" />
            <span>Log Transaction</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-500/35 text-xs font-medium text-[#DC2626] dark:text-red-200">
          {error}
        </div>
      )}

      {/* Filter Toolbar */}
      <div className="p-4 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-2xs space-y-3">
        <div className="flex flex-col lg:flex-row items-stretch lg:items-center justify-between gap-3">
          <div className="relative flex-1">
            <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchTerm}
              onChange={(e) => {
                setPage(0);
                setSearchTerm(e.target.value);
              }}
              placeholder="Search by vendor or category..."
              className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl pl-10 pr-4 py-2 text-xs md:text-sm text-slate-900 dark:text-slate-100 placeholder-slate-400 dark:placeholder-slate-500 focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] focus:bg-white dark:focus:bg-slate-900"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Account Dropdown */}
            <select
              value={selectedAccountId}
              onChange={(e) => {
                setPage(0);
                setSelectedAccountId(e.target.value);
              }}
              className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-medium text-slate-700 dark:text-slate-200 focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] cursor-pointer"
            >
              <option value="All">All Accounts</option>
              {accounts.map((acc) => (
                <option key={acc.id} value={acc.id}>
                  {acc.name}
                </option>
              ))}
            </select>

            {/* Category Dropdown */}
            <select
              value={selectedCategory}
              onChange={(e) => {
                setPage(0);
                setSelectedCategory(e.target.value);
              }}
              className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-medium text-slate-700 dark:text-slate-200 focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] cursor-pointer"
            >
              {categories.map((c) => (
                <option key={c} value={c}>
                  {c === 'All' ? 'All Categories' : c}
                </option>
              ))}
            </select>

            {/* Type Selector */}
            <div className="flex rounded-xl bg-[#F1F5F9] dark:bg-slate-900 p-0.5 text-xs">
              {(['All', 'expense', 'income'] as const).map((type) => (
                <button
                  key={type}
                  type="button"
                  onClick={() => {
                    setPage(0);
                    setSelectedType(type);
                  }}
                  className={`px-3 py-1.5 rounded-lg font-semibold capitalize transition cursor-pointer ${
                    selectedType === type
                      ? 'bg-white dark:bg-slate-800 text-[#7E22CE] dark:text-purple-300 shadow-2xs'
                      : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                  }`}
                >
                  {type}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Date range and Sort controls */}
        <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-slate-200 dark:border-slate-700 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-slate-500 dark:text-slate-400 font-semibold">Date Range:</span>
            <input
              type="date"
              value={startDate}
              onChange={(e) => {
                setPage(0);
                setStartDate(e.target.value);
              }}
              className="bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-lg px-2.5 py-1 text-xs text-slate-700 dark:text-slate-200 font-mono"
            />
            <span className="text-slate-400">to</span>
            <input
              type="date"
              value={endDate}
              onChange={(e) => {
                setPage(0);
                setEndDate(e.target.value);
              }}
              className="bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-lg px-2.5 py-1 text-xs text-slate-700 dark:text-slate-200 font-mono"
            />
          </div>

          <div className="flex items-center gap-2">
            <span className="text-slate-500 dark:text-slate-400 font-semibold">Sort:</span>
            <select
              value={`${sortBy}:${sortOrder}`}
              onChange={(e) => {
                const [field, order] = e.target.value.split(':') as [
                  'occurred_on' | 'amount',
                  'asc' | 'desc',
                ];
                setPage(0);
                setSortBy(field);
                setSortOrder(order);
              }}
              className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-lg px-2.5 py-1 text-xs font-medium text-slate-700 dark:text-slate-200 cursor-pointer"
            >
              <option value="occurred_on:desc">Newest First</option>
              <option value="occurred_on:asc">Oldest First</option>
              <option value="amount:desc">Highest Amount</option>
              <option value="amount:asc">Lowest Amount</option>
            </select>
          </div>
        </div>
      </div>

      {/* Summary Chips */}
      <div className="flex flex-wrap items-center gap-4 text-xs font-mono text-slate-600 dark:text-slate-400 px-1">
        <span>
          Showing <strong className="text-slate-900 dark:text-slate-50">{items.length}</strong> of{' '}
          <strong className="text-slate-900 dark:text-slate-50">{total}</strong> records
        </span>
        <span>•</span>
        <span className="text-[#059669] dark:text-emerald-400 font-semibold">
          Page Inflow: +₹{pageInflow.toLocaleString('en-IN')}
        </span>
        <span>•</span>
        <span className="text-[#DC2626] dark:text-red-400 font-semibold">
          Page Outflow: −₹{pageOutflow.toLocaleString('en-IN')}
        </span>
      </div>

      {/* Transactions Table */}
      <div className="rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-2xs overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs md:text-sm">
            <thead className="bg-[#F1F5F9] dark:bg-slate-900/70 border-b border-slate-200 dark:border-slate-700 text-[11px] font-bold uppercase tracking-wider text-slate-600 dark:text-slate-300">
              <tr>
                <th className="py-3 px-4">Transaction / Vendor</th>
                <th className="py-3 px-4">Category</th>
                <th className="py-3 px-4">Account</th>
                <th className="py-3 px-4">Date</th>
                <th className="py-3 px-4 text-right">Amount (₹)</th>
                <th className="py-3 px-4 text-center">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200/80 dark:divide-slate-700">
              {loading ? (
                <tr>
                  <td colSpan={6} className="text-center py-12 text-slate-500 dark:text-slate-400 text-sm">
                    <Loader2 className="w-5 h-5 animate-spin inline-block mr-2 text-[#9333EA] dark:text-purple-400" />
                    Loading transactions...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={6} className="text-center py-12 text-slate-500 dark:text-slate-400 text-sm">
                    No transactions match the selected filters.
                  </td>
                </tr>
              ) : (
                items.map((tx) => {
                  const mlAnomaly = mlAnomalyById.get(tx.id);
                  const flagged = tx.isAnomaly || Boolean(mlAnomaly);
                  return (
                  <tr
                    key={tx.id}
                    className={`hover:bg-slate-50 dark:hover:bg-slate-700/50 transition group ${
                      flagged ? 'bg-amber-50/50 dark:bg-amber-950/20' : ''
                    }`}
                  >
                    <td className="py-3.5 px-4">
                      <div className="flex items-start gap-3">
                        <div
                          className={`w-8 h-8 rounded-xl flex items-center justify-center shrink-0 font-bold text-sm mt-0.5 ${
                            tx.type === 'income'
                              ? 'bg-emerald-50 text-[#059669] dark:bg-emerald-500/15 dark:text-emerald-300'
                              : flagged
                              ? 'bg-amber-50 text-[#D97706] dark:bg-amber-500/15 dark:text-amber-300'
                              : 'bg-[#F1F5F9] text-slate-600 dark:bg-slate-700 dark:text-slate-300'
                          }`}
                        >
                          {tx.type === 'income' ? (
                            <TrendingUp className="w-4 h-4" />
                          ) : (
                            <TrendingDown className="w-4 h-4" />
                          )}
                        </div>
                        <div>
                          <p className="font-bold text-slate-900 dark:text-slate-50 group-hover:text-[#9333EA] dark:group-hover:text-purple-300 transition">
                            {tx.title}
                          </p>
                          {flagged && (
                            <div className="flex flex-wrap items-center gap-1.5 mt-1 text-[11px] text-amber-900 dark:text-amber-200 bg-amber-100/80 dark:bg-amber-950/40 px-2 py-0.5 rounded border border-amber-200 dark:border-amber-500/35 max-w-fit font-medium">
                              <AlertTriangle className="w-3 h-3 shrink-0 text-[#D97706] dark:text-amber-400" />
                              <span>
                                {mlAnomaly?.explanation || tx.anomalyReason || 'Unusual spending detected'}
                              </span>
                              {mlAnomaly && (
                                <span className="font-mono text-[10px] uppercase px-1.5 py-0.2 rounded bg-white dark:bg-slate-900 border border-amber-300 dark:border-amber-500/40">
                                  {mlAnomaly.severity} • {mlAnomaly.detectionMethod.replace(/_/g, ' ')}
                                </span>
                              )}
                            </div>
                          )}
                        </div>
                      </div>
                    </td>

                    <td className="py-3.5 px-4">
                      <span className="px-2.5 py-1 rounded-md bg-[#F1F5F9] dark:bg-slate-700 text-slate-700 dark:text-slate-200 text-xs font-medium">
                        {tx.category}
                      </span>
                    </td>

                    <td className="py-3.5 px-4 text-slate-600 dark:text-slate-300 font-mono text-xs">
                      {tx.accountName ?? 'Account'}
                    </td>

                    <td className="py-3.5 px-4 text-slate-500 dark:text-slate-400 font-mono text-xs">
                      {tx.occurredOn}
                    </td>

                    <td className="py-3.5 px-4 text-right font-mono font-bold">
                      <span
                        className={
                          tx.type === 'income'
                            ? 'text-[#059669] dark:text-emerald-400'
                            : 'text-slate-900 dark:text-slate-50'
                        }
                      >
                        {tx.type === 'income' ? '+' : '−'}₹{formatInr(tx.amount)}
                      </span>
                    </td>

                    <td className="py-3.5 px-4 text-center">
                      <div className="inline-flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => setEditingTx(tx)}
                          className="p-1.5 text-slate-500 dark:text-slate-400 hover:text-[#7E22CE] dark:hover:text-purple-300 hover:bg-[#F3E8FF] dark:hover:bg-purple-500/15 rounded-lg transition cursor-pointer"
                          title="Edit transaction"
                        >
                          <Edit3 className="w-4 h-4" />
                        </button>
                        <button
                          type="button"
                          disabled={deletingId === tx.id}
                          onClick={() => void handleDelete(tx.id)}
                          className="p-1.5 text-slate-500 dark:text-slate-400 hover:text-[#DC2626] dark:hover:text-red-400 hover:bg-red-50 dark:hover:bg-red-500/15 rounded-lg transition cursor-pointer disabled:opacity-50"
                          title="Delete transaction"
                        >
                          {deletingId === tx.id ? (
                            <Loader2 className="w-4 h-4 animate-spin" />
                          ) : (
                            <Trash2 className="w-4 h-4" />
                          )}
                        </button>
                      </div>
                    </td>
                  </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination Bar */}
        <div className="px-4 py-3 border-t border-slate-200 dark:border-slate-700 flex items-center justify-between text-xs text-slate-600 dark:text-slate-300">
          <span>
            Page <strong>{page + 1}</strong> of <strong>{totalPages}</strong>
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={page === 0}
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              className="px-3 py-1.5 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-700 disabled:opacity-40 cursor-pointer flex items-center gap-1"
            >
              <ChevronLeft className="w-3.5 h-3.5" />
              <span>Previous</span>
            </button>
            <button
              type="button"
              disabled={page + 1 >= totalPages}
              onClick={() => setPage((p) => p + 1)}
              className="px-3 py-1.5 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-700 disabled:opacity-40 cursor-pointer flex items-center gap-1"
            >
              <span>Next</span>
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>

      {/* Edit Transaction Modal */}
      <AddTransactionModal
        isOpen={editingTx !== null}
        onClose={() => setEditingTx(null)}
        editingTransaction={editingTx}
        onSaved={triggerReload}
      />
    </div>
  );
};
