import React, { useEffect, useState } from 'react';
import { CheckCircle2, KeyRound, Loader2, LogOut, ShieldCheck, User, X } from 'lucide-react';
import { ApiError } from '../api';
import { useAuth } from '../context/auth-context';

interface ProfileModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export const ProfileModal: React.FC<ProfileModalProps> = ({ isOpen, onClose }) => {
  const { user, updateProfile, changePassword, logout } = useAuth();

  const [fullName, setFullName] = useState(user?.fullName ?? '');
  const [planLabel, setPlanLabel] = useState(user?.planLabel ?? '');
  const [profileSaving, setProfileSaving] = useState(false);
  const [profileMsg, setProfileMsg] = useState<string | null>(null);
  const [profileErr, setProfileErr] = useState<string | null>(null);

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [passwordSaving, setPasswordSaving] = useState(false);
  const [passwordMsg, setPasswordMsg] = useState<string | null>(null);
  const [passwordErr, setPasswordErr] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !profileSaving && !passwordSaving) {
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [isOpen, onClose, passwordSaving, profileSaving]);

  if (!isOpen || !user) return null;

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (profileSaving) return;
    setProfileMsg(null);
    setProfileErr(null);

    if (!fullName.trim()) {
      setProfileErr('Full name cannot be empty.');
      return;
    }

    setProfileSaving(true);
    try {
      await updateProfile({
        fullName: fullName.trim(),
        planLabel: planLabel.trim() || undefined,
      });
      setProfileMsg('Profile updated.');
    } catch (err) {
      setProfileErr(err instanceof ApiError ? err.message : 'Unable to update profile.');
    } finally {
      setProfileSaving(false);
    }
  };

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (passwordSaving) return;
    setPasswordMsg(null);
    setPasswordErr(null);

    if (newPassword.length < 8 || !/[A-Za-z]/.test(newPassword) || !/\d/.test(newPassword)) {
      setPasswordErr('New password must be at least 8 characters and include a letter and digit.');
      return;
    }

    setPasswordSaving(true);
    try {
      const message = await changePassword(currentPassword, newPassword);
      setPasswordMsg(message);
      setCurrentPassword('');
      setNewPassword('');
    } catch (err) {
      setPasswordErr(err instanceof ApiError ? err.message : 'Unable to change password.');
    } finally {
      setPasswordSaving(false);
    }
  };

  return (
    <div
      className="fixed inset-0 bg-slate-900/50 z-50 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="profile-modal-title"
    >
      <div className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl w-full max-w-lg p-6 shadow-xl relative max-h-[90vh] overflow-y-auto">
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-[#F3E8FF] dark:bg-purple-500/20 text-[#7E22CE] dark:text-purple-300">
              <User className="w-4 h-4" />
            </div>
            <div>
              <h3 id="profile-modal-title" className="text-base font-bold text-slate-900 dark:text-slate-50">
                Account & Security
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 font-mono">{user.email}</p>
            </div>
          </div>
          <button
            type="button"
            aria-label="Close profile dialog"
            onClick={onClose}
            className="text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white p-1 cursor-pointer"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="mb-5 p-3 rounded-xl bg-[#F1F5F9] dark:bg-slate-900/70 border border-slate-200 dark:border-slate-700 flex items-center justify-between text-xs">
          <span className="text-slate-600 dark:text-slate-300">
            Role: <strong className="uppercase text-slate-900 dark:text-slate-50 font-mono">{user.role}</strong>
          </span>
          <span className="flex items-center gap-1 text-[#059669] dark:text-emerald-400 font-semibold">
            <ShieldCheck className="w-3.5 h-3.5" /> Active Session
          </span>
        </div>

        {/* Profile Form */}
        <form onSubmit={handleSaveProfile} className="space-y-3 pb-5 border-b border-slate-200 dark:border-slate-700">
          <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
            Profile Details
          </h4>
          {profileErr && (
            <div className="p-2.5 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-500/35 text-xs text-[#DC2626] dark:text-red-200">
              {profileErr}
            </div>
          )}
          {profileMsg && (
            <div className="p-2.5 rounded-xl bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-500/35 text-xs text-[#059669] dark:text-emerald-200 flex items-center gap-1.5">
              <CheckCircle2 className="w-3.5 h-3.5" />
              <span>{profileMsg}</span>
            </div>
          )}
          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
              Full Name
            </label>
            <input
              type="text"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3.5 py-2 text-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] focus:bg-white dark:focus:bg-slate-900"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
              Workspace Label
            </label>
            <input
              type="text"
              value={planLabel}
              onChange={(e) => setPlanLabel(e.target.value)}
              className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3.5 py-2 text-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] focus:bg-white dark:focus:bg-slate-900"
            />
          </div>
          <div className="flex justify-end">
            <button
              type="submit"
              disabled={profileSaving}
              className="px-4 py-2 rounded-xl bg-[#9333EA] hover:bg-[#7E22CE] dark:bg-[#A855F7] dark:hover:bg-[#9333EA] text-white text-xs font-bold transition cursor-pointer disabled:opacity-50 flex items-center gap-1.5"
            >
              {profileSaving && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
              <span>Save Profile</span>
            </button>
          </div>
        </form>

        {/* Password Change Form */}
        <form onSubmit={handleChangePassword} className="space-y-3 pt-5 pb-5 border-b border-slate-200 dark:border-slate-700">
          <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 flex items-center gap-1.5">
            <KeyRound className="w-3.5 h-3.5" /> Change Password
          </h4>
          {passwordErr && (
            <div className="p-2.5 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-500/35 text-xs text-[#DC2626] dark:text-red-200">
              {passwordErr}
            </div>
          )}
          {passwordMsg && (
            <div className="p-2.5 rounded-xl bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-500/35 text-xs text-[#059669] dark:text-emerald-200 flex items-center gap-1.5">
              <CheckCircle2 className="w-3.5 h-3.5" />
              <span>{passwordMsg}</span>
            </div>
          )}
          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
              Current Password
            </label>
            <input
              type="password"
              required
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3.5 py-2 text-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] focus:bg-white dark:focus:bg-slate-900"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
              New Password
            </label>
            <input
              type="password"
              required
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="Min 8 chars with letter & digit"
              className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3.5 py-2 text-sm text-slate-900 dark:text-slate-100 placeholder:text-slate-400 dark:placeholder:text-slate-500 focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] focus:bg-white dark:focus:bg-slate-900"
            />
          </div>
          <div className="flex justify-end">
            <button
              type="submit"
              disabled={passwordSaving}
              className="px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-900 dark:bg-slate-700 dark:hover:bg-slate-600 text-white text-xs font-bold transition cursor-pointer disabled:opacity-50 flex items-center gap-1.5"
            >
              {passwordSaving && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
              <span>Update Password</span>
            </button>
          </div>
        </form>

        <div className="pt-4 flex items-center justify-between">
          <button
            type="button"
            onClick={() => {
              onClose();
              void logout();
            }}
            className="px-4 py-2 rounded-xl bg-red-50 hover:bg-red-100 dark:bg-red-950/40 dark:hover:bg-red-950/60 text-[#DC2626] dark:text-red-300 border border-red-200 dark:border-red-500/35 text-xs font-bold flex items-center gap-1.5 transition cursor-pointer"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span>Sign Out</span>
          </button>
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 text-xs font-semibold text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white cursor-pointer"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
};
