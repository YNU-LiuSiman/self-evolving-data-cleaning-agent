import React, { useEffect, useState } from 'react';
import { Eye, EyeOff, KeyRound, Lock, ShieldCheck, X } from 'lucide-react';
import { api } from '../lib/api';

interface Props {
  open: boolean;
  hint?: string;
  onClose: () => void;
  onUnlocked: () => void;
}

export const PasscodeModal: React.FC<Props> = ({ open, hint, onClose, onUnlocked }) => {
  const [passcode, setPasscode] = useState('');
  const [showCode, setShowCode] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setError(null);
      setPasscode('');
    }
  }, [open]);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!passcode.trim()) {
      setError('请输入演示解锁口令');
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await api.unlock(passcode.trim());
      onUnlocked();
      onClose();
    } catch (err: any) {
      setError(err?.message || '口令校验失败');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-950/50 backdrop-blur-xs flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl border border-slate-200 shadow-2xl w-full max-w-md overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-100 flex items-center justify-between bg-slate-50/70">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-xl bg-amber-100 text-amber-700 flex items-center justify-center">
              <Lock className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-extrabold text-slate-900">解锁实时 AI 与管理操作</h3>
              <p className="text-[11px] text-slate-500">公网 API 额度防盗刷保护 · 24h 会话令牌</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition"
            aria-label="关闭"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          <div className="rounded-xl bg-sky-50/80 border border-sky-200/80 p-3 text-xs text-sky-900 leading-relaxed space-y-1">
            <div className="font-bold flex items-center gap-1.5 text-sky-800">
              <ShieldCheck className="w-3.5 h-3.5" />
              零成本只读展示始终开放
            </div>
            <p className="text-[11.5px] text-sky-800/90">
              {hint ||
                '访客无需口令即可浏览全部 25 颗公开数据星球、93 次真实实验大屏、历史轨迹重放、记忆蓝图与红队拦截演示。输入口令后解锁「召唤 CleanBot 实时清洗」「经验蒸馏」及「记忆编辑」。'}
            </p>
          </div>

          <div>
            <label className="block text-xs font-bold text-slate-700 mb-1.5">演示口令 (Demo Passcode)</label>
            <div className="relative">
              <KeyRound className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type={showCode ? 'text' : 'password'}
                value={passcode}
                onChange={(e) => setPasscode(e.target.value)}
                autoFocus
                placeholder="输入服务器配置的演示口令..."
                className="w-full pl-9 pr-10 py-2.5 text-sm rounded-xl border border-slate-200 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100 outline-hidden bg-white font-mono"
              />
              <button
                type="button"
                onClick={() => setShowCode((v) => !v)}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 text-slate-400 hover:text-slate-700"
                title={showCode ? '隐藏口令' : '显示口令'}
              >
                {showCode ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>

          {error && (
            <div className="rounded-xl bg-rose-50 border border-rose-200 px-3 py-2 text-xs font-medium text-rose-700">
              {error}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={onClose}
              className="px-3.5 py-2 rounded-xl text-xs font-semibold text-slate-600 hover:bg-slate-100 transition"
            >
              继续只读浏览
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-2 rounded-xl text-xs font-bold bg-slate-900 text-white hover:bg-slate-800 disabled:opacity-60 transition"
            >
              {submitting ? '校验中...' : '立即解锁'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
