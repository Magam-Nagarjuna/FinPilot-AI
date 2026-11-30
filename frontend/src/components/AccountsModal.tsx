import React, { useEffect, useState } from 'react';
import { CreditCard, Edit3, Loader2, Plus, Trash2, X } from 'lucide-react';
import { ApiError } from '../api';
import { useFinancial } from '../context/financial-context';
import { AccountCategory, FinancialAccount, formatInr } from '../types';

interface AccountsModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export const AccountsModal: React.FC<AccountsModalProps> = ({ isOpen, onClose }) => {
  const { accounts, createAccount, updateAccount, deleteAccount } = useFinancial();

  const [name, setName] = useState('');
  const [accountType, setAccountType] = useState<AccountCategory>('bank');
  const [initialBalance, setInitialBalance] = useState('0');
  const [editingId, setEditingId] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !submitting) {
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [isOpen, onClose, submitting]);

  if (!isOpen) return null;

  const resetForm = () => {
    setName('');
    setAccountType('bank');
    setInitialBalance('0');
    setEditingId(null);
    setError(null);
  };

  const handleStartEdit = (acc: FinancialAccount) => {
    setEditingId(acc.id);
    setName(acc.name);
    setAccountType(acc.accountType);
    setError(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;
    const trimmed = name.trim();
    if (!trimmed) {
      setError('Account name is required.');
      return;
    }

    setError(null);
    setSubmitting(true);
    try {
      if (editingId) {
        await updateAccount(editingId, { name: trimmed, accountType });
      } else {
        const parsed = Number(initialBalance);
        if (!Number.isFinite(parsed) || parsed < 0) {
          setError('Initial balance must be zero or a positive number.');
          setSubmitting(false);
          return;
        }
        await createAccount({
          name: trimmed,
          accountType,
          currency: 'INR',
          currentBalance: parsed.toFixed(2),
        });
      }
      resetForm();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to save financial account.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleDelete = async (id: string) => {
    if (deletingId) return;
    setError(null);
    setDeletingId(id);
    try {
      await deleteAccount(id);
      if (editingId === id) {
        resetForm();
      }
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : 'Unable to delete account. Accounts with history cannot be removed.'
      );
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div
      className="fixed inset-0 bg-slate-900/50 z-50 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="accounts-modal-title"
    >
      <div className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl w-full max-w-lg p-6 shadow-xl relative max-h-[90vh] overflow-y-auto">
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-[#F3E8FF] dark:bg-purple-500/20 text-[#7E22CE] dark:text-purple-300">
              <CreditCard className="w-4 h-4" />
            </div>
            <div>
              <h3 id="accounts-modal-title" className="text-base font-bold text-slate-900 dark:text-slate-50">
                Manage Financial Accounts
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Create accounts, edit metadata, or remove unused accounts
              </p>
            </div>
          </div>
          <button
            type="button"
            aria-label="Close accounts dialog"
            onClick={() => {
              resetForm();
              onClose();
            }}
            className="text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white p-1 cursor-pointer"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {error && (
          <div className="mb-4 p-2.5 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-500/35 text-xs font-medium text-[#DC2626] dark:text-red-200">
            {error}
          </div>
        )}

        {/* Existing Accounts List */}
        <div className="space-y-2 mb-5">
          {accounts.length === 0 ? (
            <div className="p-4 rounded-xl bg-[#F1F5F9] dark:bg-slate-900/70 border border-slate-200 dark:border-slate-700 text-xs text-slate-600 dark:text-slate-300 text-center">
              No financial accounts yet. Add your first account below to start recording transactions.
            </div>
          ) : (
            accounts.map((acc) => (
              <div
                key={acc.id}
                className="p-3 rounded-xl bg-[#F1F5F9] dark:bg-slate-900/70 border border-slate-200 dark:border-slate-700 flex items-center justify-between gap-3"
              >
                <div className="min-w-0">
                  <p className="text-xs font-bold text-slate-900 dark:text-slate-100 truncate">{acc.name}</p>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400 uppercase font-mono">
                    {acc.accountType} • {acc.currency}
                  </p>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <span className="text-xs font-bold font-mono text-slate-900 dark:text-slate-100">
                    ₹{formatInr(acc.currentBalance)}
                  </span>
                  <button
                    type="button"
                    onClick={() => handleStartEdit(acc)}
                    className="p-1.5 rounded-lg text-slate-500 dark:text-slate-400 hover:text-[#7E22CE] dark:hover:text-purple-300 hover:bg-[#F3E8FF] dark:hover:bg-purple-500/15 transition cursor-pointer"
                    title="Edit account"
                  >
                    <Edit3 className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    disabled={deletingId === acc.id}
                    onClick={() => void handleDelete(acc.id)}
                    className="p-1.5 rounded-lg text-slate-500 dark:text-slate-400 hover:text-[#DC2626] dark:hover:text-red-400 hover:bg-red-50 dark:hover:bg-red-500/15 transition cursor-pointer disabled:opacity-50"
                    title="Delete account"
                  >
                    {deletingId === acc.id ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    ) : (
                      <Trash2 className="w-3.5 h-3.5" />
                    )}
                  </button>
                </div>
              </div>
            ))
          )}
        </div>

        {/* Add / Edit Form */}
        <form onSubmit={handleSubmit} className="space-y-3 pt-4 border-t border-slate-200 dark:border-slate-700">
          <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
            {editingId ? 'Edit Account Metadata' : 'Add New Account'}
          </h4>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                Account Name
              </label>
              <input
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. HDFC Bank"
                className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm text-slate-900 dark:text-slate-100 placeholder:text-slate-400 dark:placeholder:text-slate-500 focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] focus:bg-white dark:focus:bg-slate-900"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                Account Type
              </label>
              <select
                value={accountType}
                onChange={(e) => setAccountType(e.target.value as AccountCategory)}
                className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-medium text-slate-800 dark:text-slate-100 focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] cursor-pointer"
              >
                <option value="bank">Bank Account</option>
                <option value="upi">UPI / Wallet</option>
                <option value="savings">Savings Account</option>
                <option value="cash">Cash / Pocket</option>
              </select>
            </div>
          </div>

          {!editingId && (
            <div>
              <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                Opening Balance (₹)
              </label>
              <input
                type="number"
                min="0"
                step="0.01"
                value={initialBalance}
                onChange={(e) => setInitialBalance(e.target.value)}
                className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3.5 py-2 text-sm text-slate-900 dark:text-slate-100 font-mono focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] focus:bg-white dark:focus:bg-slate-900"
              />
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-2">
            {editingId && (
              <button
                type="button"
                onClick={resetForm}
                className="px-3 py-2 text-xs font-semibold text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white cursor-pointer"
              >
                Cancel Edit
              </button>
            )}
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-2 rounded-xl bg-[#9333EA] hover:bg-[#7E22CE] dark:bg-[#A855F7] dark:hover:bg-[#9333EA] text-white text-xs font-bold flex items-center gap-1.5 shadow-xs transition cursor-pointer disabled:opacity-50"
            >
              {submitting ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Plus className="w-3.5 h-3.5" />
              )}
              <span>{editingId ? 'Save Changes' : 'Add Account'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
