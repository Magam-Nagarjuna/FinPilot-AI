import React, { useEffect, useState } from 'react';
import { Loader2, X } from 'lucide-react';
import { ApiError } from '../api';
import { useFinancial } from '../context/financial-context';
import { formatInr, Transaction, TransactionCategory } from '../types';

interface AddTransactionModalProps {
  isOpen: boolean;
  onClose: () => void;
  onOpenAccounts?: () => void;
  editingTransaction?: Transaction | null;
  onSaved?: () => void;
}

const getTodayIso = (): string => new Date().toISOString().split('T')[0];

export const AddTransactionModal: React.FC<AddTransactionModalProps> = ({
  isOpen,
  onClose,
  onOpenAccounts,
  editingTransaction = null,
  onSaved,
}) => {
  const { accounts } = useFinancial();
  if (!isOpen) return null;

  const formKey = `${editingTransaction?.id ?? 'new'}-${accounts[0]?.id ?? 'none'}`;
  return (
    <AddTransactionForm
      key={formKey}
      onClose={onClose}
      onOpenAccounts={onOpenAccounts}
      editingTransaction={editingTransaction}
      onSaved={onSaved}
    />
  );
};

const AddTransactionForm: React.FC<Omit<AddTransactionModalProps, 'isOpen'>> = ({
  onClose,
  onOpenAccounts,
  editingTransaction = null,
  onSaved,
}) => {
  const { accounts, createTransaction, updateTransaction } = useFinancial();

  const [title, setTitle] = useState(editingTransaction?.title ?? '');
  const [amount, setAmount] = useState(editingTransaction?.amount ?? '');
  const [type, setType] = useState<'expense' | 'income'>(editingTransaction?.type ?? 'expense');
  const [category, setCategory] = useState<TransactionCategory>(
    editingTransaction?.category ?? 'Food & Dining'
  );
  const [accountId, setAccountId] = useState(
    editingTransaction?.accountId ?? accounts[0]?.id ?? ''
  );
  const [occurredOn, setOccurredOn] = useState(editingTransaction?.occurredOn ?? getTodayIso());
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !submitting) {
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onClose, submitting]);

  const handleClose = () => {
    if (submitting) return;
    setError(null);
    onClose();
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;

    const trimmedTitle = title.trim();
    const parsedAmount = Number(amount);

    if (!trimmedTitle) {
      setError('Please enter a valid transaction title.');
      return;
    }
    if (!Number.isFinite(parsedAmount) || parsedAmount <= 0) {
      setError('Please enter a valid positive amount greater than ₹0.');
      return;
    }
    if (!accountId) {
      setError('Please select a financial account.');
      return;
    }

    setError(null);
    setSubmitting(true);
    try {
      const formattedAmount = parsedAmount.toFixed(2);
      if (editingTransaction) {
        await updateTransaction(editingTransaction.id, {
          accountId,
          title: trimmedTitle,
          amount: formattedAmount,
          type,
          category,
          occurredOn,
        });
      } else {
        await createTransaction({
          accountId,
          title: trimmedTitle,
          amount: formattedAmount,
          type,
          category,
          occurredOn,
          status: 'completed',
        });
      }
      onSaved?.();
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to save transaction.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 bg-slate-900/50 z-50 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="add-tx-modal-title"
    >
      <div className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl w-full max-w-md p-6 shadow-xl relative">
        <div className="flex items-center justify-between mb-4">
          <div>
            <h3 id="add-tx-modal-title" className="text-base font-bold text-slate-900 dark:text-slate-50">
              {editingTransaction ? 'Edit Transaction' : 'Log New Transaction'}
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              FinPilot AI Sentinel audits every entry for anomalies
            </p>
          </div>
          <button
            type="button"
            onClick={handleClose}
            aria-label="Close transaction dialog"
            className="text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white p-1 cursor-pointer"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {accounts.length === 0 ? (
          <div className="p-4 rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-500/30 space-y-3 text-xs text-amber-900 dark:text-amber-200">
            <p className="font-semibold">
              You need at least one financial account before recording transactions.
            </p>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={handleClose}
                className="px-3 py-1.5 text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white cursor-pointer"
              >
                Close
              </button>
              {onOpenAccounts && (
                <button
                  type="button"
                  onClick={onOpenAccounts}
                  className="px-4 py-2 rounded-xl bg-[#9333EA] hover:bg-[#7E22CE] dark:bg-[#A855F7] dark:hover:bg-[#9333EA] text-white font-bold cursor-pointer"
                >
                  Create Financial Account
                </button>
              )}
            </div>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4">
            {error && (
              <div className="p-2.5 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-500/35 text-xs font-medium text-[#DC2626] dark:text-red-200">
                {error}
              </div>
            )}

            {/* Type Toggle */}
            <div className="flex rounded-xl bg-[#F1F5F9] dark:bg-slate-900 p-1">
              <button
                type="button"
                onClick={() => setType('expense')}
                className={`flex-1 py-1.5 text-xs font-bold rounded-lg transition cursor-pointer ${
                  type === 'expense'
                    ? 'bg-white dark:bg-slate-800 text-[#DC2626] dark:text-red-400 shadow-xs'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                }`}
              >
                Outflow / Expense
              </button>
              <button
                type="button"
                onClick={() => setType('income')}
                className={`flex-1 py-1.5 text-xs font-bold rounded-lg transition cursor-pointer ${
                  type === 'income'
                    ? 'bg-white dark:bg-slate-800 text-[#059669] dark:text-emerald-400 shadow-xs'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                }`}
              >
                Inflow / Income
              </button>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                Title / Description
              </label>
              <input
                type="text"
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g. Coffee Roasters, Project Stipend"
                className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3.5 py-2 text-sm text-slate-900 dark:text-slate-100 placeholder:text-slate-400 dark:placeholder:text-slate-500 focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] focus:bg-white dark:focus:bg-slate-900"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                  Amount (₹)
                </label>
                <input
                  type="number"
                  required
                  min="0.01"
                  step="0.01"
                  value={amount}
                  onChange={(e) => setAmount(e.target.value)}
                  placeholder="450"
                  className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3.5 py-2 text-sm text-slate-900 dark:text-slate-100 font-mono placeholder:text-slate-400 dark:placeholder:text-slate-500 focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] focus:bg-white dark:focus:bg-slate-900"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                  Date
                </label>
                <input
                  type="date"
                  required
                  value={occurredOn}
                  onChange={(e) => setOccurredOn(e.target.value)}
                  className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-mono text-slate-900 dark:text-slate-100 focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] focus:bg-white dark:focus:bg-slate-900"
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                  Account
                </label>
                <select
                  value={accountId}
                  onChange={(e) => setAccountId(e.target.value)}
                  className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-medium text-slate-800 dark:text-slate-100 focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] cursor-pointer"
                >
                  {accounts.map((acc) => (
                    <option key={acc.id} value={acc.id}>
                      {acc.name} (₹{formatInr(acc.currentBalance)})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                  Category
                </label>
                <select
                  value={category}
                  onChange={(e) => setCategory(e.target.value as TransactionCategory)}
                  className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-medium text-slate-800 dark:text-slate-100 focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] cursor-pointer"
                >
                  <option value="Food & Dining">Food & Dining</option>
                  <option value="Housing & Rent">Housing & Rent</option>
                  <option value="Shopping">Shopping</option>
                  <option value="Education & Books">Education & Books</option>
                  <option value="Entertainment">Entertainment</option>
                  <option value="Transport">Transport</option>
                  <option value="Utilities">Utilities</option>
                  <option value="Health & Fitness">Health & Fitness</option>
                  <option value="Investments">Investments</option>
                  <option value="Freelance / Income">Freelance / Income</option>
                </select>
              </div>
            </div>

            <div className="pt-2 flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={handleClose}
                className="px-4 py-2 text-xs font-semibold text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitting}
                className="px-5 py-2.5 rounded-xl bg-[#9333EA] hover:bg-[#7E22CE] dark:bg-[#A855F7] dark:hover:bg-[#9333EA] text-white font-bold text-xs transition shadow-xs cursor-pointer disabled:opacity-50 flex items-center gap-1.5"
              >
                {submitting && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                <span>{editingTransaction ? 'Save Changes' : 'Log Record'}</span>
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
};
