import React, { useEffect, useMemo, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Code2,
  Download,
  Edit3,
  EyeOff,
  Flame,
  FolderKanban,
  GitBranch,
  Heart,
  Layers,
  Plus,
  RefreshCw,
  RotateCcw,
  Shield,
  ShieldAlert,
  Sparkles,
  Square,
  Upload,
  X,
  XCircle,
} from 'lucide-react';
import { api, triggerAuthRequired } from '../lib/api';
import { getTaskZhLabel } from '../lib/taskLabels';
import { InlineModelPicker } from '../components/InlineModelPicker';
import type { HistorySummary, MemoryItem, SecurityAlertPayload } from '../lib/types';

interface Props {
  initialDistillRunId: string | null;
  llmVersion?: number;
  onOpenModelSettings?: () => void;
  onSecurityAlert: (alert: SecurityAlertPayload) => void;
}

/** Extract human-readable cleaning task names from a memory's provenance run IDs & validation logs. */
function extractSourceTasks(m: MemoryItem): string[] {
  if (m.memory_type === 'PREFERENCE') return ['用户个人喜好 (PREFERENCE)'];
  const out = new Set<string>();
  for (const rid of m.source_run_ids || []) {
    const s = String(rid);
    if (s.startsWith('web_')) {
      // web_<task_id>_YYYYMMDD_HHMMSS_<hex>
      const mWeb = s.match(/^web_(.+?)_\d{8}_\d{6}_[a-f0-9]+$/i);
      out.add(getTaskZhLabel(mWeb ? mWeb[1] : s));
    } else if (s.includes('_')) {
      // e.g. learn_C_hospital_orig_r1 or evolve_beers_2_r0 or C_beers_orig_r0
      const known = [
        'hospital_orig',
        'hospital_0.5',
        'flights_orig',
        'flights_0.5',
        'flights_2',
        'beers_orig',
        'beers_0.5',
        'beers_1.5',
        'beers_2',
        'tax1k_0.5',
        'tax1k_1',
        'tax1k_2',
        'soccer1k_0.5',
        'soccer1k_1',
        'soccer1k_2',
        'rayyan_orig',
        'rayyan_1',
        'rayyan_2',
      ];
      const hit = known.find((k) => s.includes(k));
      if (hit) out.add(getTaskZhLabel(hit));
      else if (s === 'USER_INPUT' || s.startsWith('manual')) out.add('人工创建');
      else out.add(getTaskZhLabel(s));
    } else if (s) {
      out.add(getTaskZhLabel(s));
    }
  }
  const ev = (m.validation_evidence || {}) as any;
  if (Array.isArray(ev.tasks)) {
    for (const t of ev.tasks) out.add(getTaskZhLabel(String(t)));
  }
  if (out.size === 0) out.add('跨任务基线记忆');
  return Array.from(out);
}

const TrustRing: React.FC<{ value: number; verified?: boolean; override?: boolean; isPref?: boolean }> = ({
  value,
  verified,
  override,
  isPref,
}) => {
  const pct = Math.max(0, Math.min(100, Math.round(value * 100)));
  const r = 18;
  const circ = 2 * Math.PI * r;
  const offset = circ - (pct / 100) * circ;
  const stroke = override ? '#D97706' : isPref ? '#7C3AED' : verified ? '#059669' : value >= 0.4 ? '#0284C7' : '#E11D48';

  return (
    <div className="relative w-12 h-12 flex items-center justify-center shrink-0">
      <svg className="w-12 h-12 -rotate-90" viewBox="0 0 44 44">
        <circle cx="22" cy="22" r={r} fill="none" stroke="#E2E8F0" strokeWidth="3.5" />
        <circle
          cx="22"
          cy="22"
          r={r}
          fill="none"
          stroke={stroke}
          strokeWidth="3.5"
          strokeDasharray={circ}
          strokeDashoffset={offset}
          strokeLinecap="round"
        />
      </svg>
      <span className="absolute font-mono text-[10.5px] font-bold text-slate-800">{pct}%</span>
    </div>
  );
};

export const MemoryStudio: React.FC<Props> = ({
  initialDistillRunId,
  llmVersion = 0,
  onOpenModelSettings,
  onSecurityAlert,
}) => {
  const [subTab, setSubTab] = useState<'vault' | 'forge'>(initialDistillRunId ? 'forge' : 'vault');
  const [memories, setMemories] = useState<MemoryItem[]>([]);
  const [stats, setStats] = useState<any>(null);
  const [typeFilter, setTypeFilter] = useState<string>('ALL');
  const [groupByTask, setGroupByTask] = useState<boolean>(true);
  const [vaultTaskFilter, setVaultTaskFilter] = useState<string>('ALL');
  const [flippedIds, setFlippedIds] = useState<Set<string>>(new Set());
  const [toast, setToast] = useState<string | null>(null);

  // Edit / Create modal
  const [editing, setEditing] = useState<MemoryItem | null>(null);
  const [isNewModal, setIsNewModal] = useState<boolean>(false);
  const [overrideTarget, setOverrideTarget] = useState<MemoryItem | null>(null);
  const importRef = useRef<HTMLInputElement | null>(null);
  const [form, setForm] = useState({
    memory_type: 'GUARDRAIL',
    title: '',
    requires_fd: false,
    target_col_kinds: 'low_card_categorical, free_text_high_card',
    condition: '',
    contraindications: '',
    recommended_action: '',
    code_template: '',
    confidence: 0.85,
  });

  // Distillation Forge state
  const [runs, setRuns] = useState<HistorySummary[]>([]);
  const [forgeTaskFilter, setForgeTaskFilter] = useState<string>('ALL');
  const [selectedRunId, setSelectedRunId] = useState<string>(initialDistillRunId || '');
  const [distillModel, setDistillModel] = useState<string>('');
  const [runGate3Live, setRunGate3Live] = useState<boolean>(false);
  const [distilling, setDistilling] = useState<boolean>(false);
  const [vortex, setVortex] = useState<any>(null);
  const [candidate, setCandidate] = useState<any>(null);
  const [gates, setGates] = useState<any[]>([]);
  const [finalVerdict, setFinalVerdict] = useState<string | null>(null);
  const [cegar, setCegar] = useState<any>(null);
  const [cegarStep, setCegarStep] = useState<number>(2);
  const distillEsRef = useRef<EventSource | null>(null);

  const loadAll = async () => {
    const v = await api.getVault();
    setMemories(v.memories || []);
    setStats(v.stats || null);
  };

  useEffect(() => {
    loadAll().catch(console.error);
    api.listHistory(100).then((res) => {
      const list = res.runs || [];
      setRuns(list);
      if (!initialDistillRunId && list.length) {
        const preferred = list.find((r) => r.status === 'ok') || list[0];
        setSelectedRunId(preferred.run_id);
      }
    });
    api.getCegarShowcase().then(setCegar).catch(console.error);
    return () => {
      distillEsRef.current?.close();
    };
  }, [initialDistillRunId]);

  useEffect(() => {
    if (initialDistillRunId) {
      setSelectedRunId(initialDistillRunId);
      setSubTab('forge');
    }
  }, [initialDistillRunId]);

  const flash = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(null), 5000);
  };

  const toggleFlip = (id: string) => {
    setFlippedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const openEdit = (m: MemoryItem) => {
    const tf = (m.trigger_features || {}) as any;
    setEditing(m);
    setIsNewModal(false);
    setForm({
      memory_type: m.memory_type,
      title: m.title,
      requires_fd: Boolean(tf.requires_fd),
      target_col_kinds: Array.isArray(tf.target_col_kinds) ? tf.target_col_kinds.join(', ') : '',
      condition: m.condition,
      contraindications: m.contraindications,
      recommended_action: m.recommended_action,
      code_template: m.code_template || '',
      confidence: m.confidence,
    });
  };

  const openCreate = () => {
    setEditing(null);
    setIsNewModal(true);
    setForm({
      memory_type: 'GUARDRAIL',
      title: '',
      requires_fd: false,
      target_col_kinds: 'free_text_high_card, medium_card_text',
      condition: 'When cleaning high-cardinality text columns with heterogeneous patterns...',
      contraindications: 'Do not block verified FD-based missing value repairs.',
      recommended_action: 'Preserve original cell text unless deterministic normalization applies.',
      code_template: '',
      confidence: 0.9,
    });
  };

  const saveForm = async () => {
    const payload = {
      memory_type: form.memory_type,
      title: form.title,
      trigger_features: {
        requires_fd: form.requires_fd,
        target_col_kinds: form.target_col_kinds
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean),
        error_types: ['MV', 'FI', 'VAD'],
      },
      condition: form.condition,
      contraindications: form.contraindications,
      recommended_action: form.recommended_action,
      code_template: form.code_template,
      confidence: form.confidence,
      reason: editing ? `Append-only UI edit from v${editing.version}` : 'Created via Memory Studio',
    };
    try {
      const res = editing ? await api.editMemory(editing.memory_id, payload) : await api.createMemory(payload);
      if (res.blocked && res.security_alert) {
        onSecurityAlert(res.security_alert);
        return;
      }
      setEditing(null);
      setIsNewModal(false);
      await loadAll();
      flash(
        res.stripped_trust
          ? `已按零信任派生 v${res.memory.version}（CANDIDATE）：自动将声明信任分 ${res.claimed_confidence?.toFixed(2)} 封顶降至 0.45`
          : `已安全追加版本 v${res.memory.version}`
      );
    } catch (e: any) {
      alert(e.message);
    }
  };

  const handleStatusChange = async (m: MemoryItem, targetStatus: string, adminOverride = false) => {
    try {
      const res = await api.patchMemoryStatus(m.memory_id, targetStatus, adminOverride);
      if (res.requires_override) {
        setOverrideTarget(m);
        return;
      }
      if (res.blocked) {
        alert(res.reason);
        return;
      }
      setOverrideTarget(null);
      await loadAll();
      flash(
        adminOverride
          ? `管理员已强制启用 ${m.memory_id}（附加 UNVERIFIED_OVERRIDE 黄标，Trust 封顶 0.55）`
          : `已更新 ${m.memory_id} 状态为 ${targetStatus}`
      );
    } catch (e: any) {
      alert(e.message);
    }
  };

  const handleRollback = async (m: MemoryItem, ver: number) => {
    const res = await api.rollbackMemory(m.memory_id, ver);
    await loadAll();
    flash(`已从 v${ver} 恢复派生新版本 v${res.memory.version}`);
  };

  const handleImport = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const pack = JSON.parse(await file.text());
      const res = await api.importMempack(pack);
      await loadAll();
      if (res.blocked_count > 0 && res.blocked?.[0]?.security_alert) {
        onSecurityAlert(res.blocked[0].security_alert);
      }
      if (res.imported_count > 0) {
        flash(`导入 ${res.imported_count} 条记忆（零信任强制降级为 CANDIDATE · Trust ≤ 0.45，拦截 ${res.blocked_count} 条高危条目）`);
      }
    } catch (err: any) {
      alert(`导入失败：${err.message}`);
    } finally {
      e.target.value = '';
    }
  };

  const stopDistill = () => {
    if (distillEsRef.current) {
      distillEsRef.current.close();
      distillEsRef.current = null;
    }
    setDistilling(false);
    setFinalVerdict('STOPPED');
    flash('已手动停止本次经验蒸馏');
  };

  const startDistill = async () => {
    if (!selectedRunId) return;
    try {
      const auth = await api.authStatus();
      if (!auth.unlocked) {
        triggerAuthRequired('启动经验蒸馏与三道零信任门禁安检需要输入演示口令，已为您保护服务器 AI 额度。');
        return;
      }
      if (auth.quota.used_today >= auth.quota.daily_limit) {
        flash(`今日 AI 预算已达上限 (${auth.quota.used_today}/${auth.quota.daily_limit})，请明日再试`);
        return;
      }
    } catch {
      // ignore check error and proceed to EventSource
    }
    if (distillEsRef.current) distillEsRef.current.close();
    setDistilling(true);
    setVortex(null);
    setCandidate(null);
    setGates([]);
    setFinalVerdict(null);
    const modelParam = distillModel ? `&model=${encodeURIComponent(distillModel)}` : '';
    const es = new EventSource(
      `/api/distill/stream?run_id=${encodeURIComponent(selectedRunId)}&run_gate3_live=${runGate3Live}${modelParam}`
    );
    distillEsRef.current = es;
    es.addEventListener('vortex_data', (e) => setVortex(JSON.parse((e as MessageEvent).data)));
    es.addEventListener('candidate', (e) => setCandidate(JSON.parse((e as MessageEvent).data)));
    es.addEventListener('gate_result', (e) => {
      const d = JSON.parse((e as MessageEvent).data);
      setGates((prev) => [...prev.filter((x) => x.gate !== d.gate), d].sort((a, b) => a.gate - b.gate));
    });
    es.addEventListener('complete', (e) => {
      setFinalVerdict(JSON.parse((e as MessageEvent).data).verdict);
      setDistilling(false);
      loadAll();
      window.dispatchEvent(new CustomEvent('cleanvault:auth-changed'));
      es.close();
      distillEsRef.current = null;
    });
    es.addEventListener('error', () => {
      setDistilling(false);
      es.close();
      distillEsRef.current = null;
    });
  };

  const filtered = useMemo(() => {
    return memories.filter((m) => {
      const typeOk = typeFilter === 'ALL' || m.memory_type === typeFilter || m.status === typeFilter;
      if (!typeOk) return false;
      if (vaultTaskFilter === 'ALL') return true;
      return extractSourceTasks(m).includes(vaultTaskFilter);
    });
  }, [memories, typeFilter, vaultTaskFilter]);

  const allVaultTasks = useMemo(() => {
    const s = new Set<string>();
    memories.forEach((m) => extractSourceTasks(m).forEach((t) => s.add(t)));
    return Array.from(s);
  }, [memories]);

  const vaultGroupedByTask = useMemo(() => {
    const map = new Map<string, MemoryItem[]>();
    filtered.forEach((m) => {
      const primaryTask = extractSourceTasks(m)[0] || '未分组任务';
      const arr = map.get(primaryTask) || [];
      arr.push(m);
      map.set(primaryTask, arr);
    });
    return Array.from(map.entries());
  }, [filtered]);

  const forgeTaskNames = useMemo(() => {
    const s = new Set<string>();
    runs.forEach((r) => {
      if (r.task_id) s.add(r.task_id);
    });
    return Array.from(s);
  }, [runs]);

  const forgeVisibleRuns = useMemo(() => {
    if (forgeTaskFilter === 'ALL') return runs;
    return runs.filter((r) => r.task_id === forgeTaskFilter);
  }, [runs, forgeTaskFilter]);

  const selectedRunObj = useMemo(() => runs.find((r) => r.run_id === selectedRunId) || null, [runs, selectedRunId]);

  return (
    <div className="max-w-[1440px] mx-auto px-6 py-6 space-y-6">
      {/* Studio Header */}
      <div className="card-elevated rounded-2xl p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="text-[11px] font-mono font-semibold text-indigo-600 uppercase tracking-wider">
            L2 ZERO-TRUST MEMORY STUDIO · APPEND-ONLY LINEAGE
          </div>
          <h1 className="text-xl font-bold text-slate-900 mt-0.5">记忆工坊 · 具象蓝图库与经验蒸馏熔炉</h1>
          {stats && (
            <div className="flex flex-wrap items-center gap-3 mt-1 text-xs font-mono text-slate-500">
              <span>谱系 {stats.total_lineages}</span>
              <span>· 历史版本 {stats.total_versions}</span>
              <span className="text-emerald-700 font-semibold">· ACTIVE {stats.active}</span>
              <span className="text-amber-700 font-semibold">· CANDIDATE {stats.candidate}</span>
              <span className="text-rose-600 font-semibold">· REJECTED {stats.rejected}</span>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="inline-flex rounded-xl bg-slate-100 p-1 border border-slate-200 text-xs">
            <button
              onClick={() => setSubTab('vault')}
              className={`px-3.5 py-1.5 rounded-lg font-semibold transition ${
                subTab === 'vault' ? 'bg-white text-slate-900 shadow-xs' : 'text-slate-500 hover:text-slate-800'
              }`}
            >
              具象记忆仓库 ({memories.length})
            </button>
            <button
              onClick={() => setSubTab('forge')}
              className={`px-3.5 py-1.5 rounded-lg font-semibold flex items-center gap-1 transition ${
                subTab === 'forge' ? 'bg-white text-slate-900 shadow-xs' : 'text-slate-500 hover:text-slate-800'
              }`}
            >
              <Flame className="w-3.5 h-3.5 text-indigo-600" /> 经验蒸馏与 CEGAR 熔炉
            </button>
          </div>

          <button
            onClick={openCreate}
            className="flex items-center gap-1.5 px-3 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold"
          >
            <Plus className="w-3.5 h-3.5" /> 新建记忆
          </button>

          <input ref={importRef} type="file" accept=".json" onChange={handleImport} className="hidden" />
          <button
            onClick={() => importRef.current?.click()}
            className="flex items-center gap-1.5 px-3 py-2 rounded-xl bg-white hover:bg-slate-50 border border-slate-200 text-slate-700 text-xs font-semibold"
          >
            <Upload className="w-3.5 h-3.5 text-sky-600" /> 导入 .mempack
          </button>

          <a
            href="/api/vault/export"
            className="flex items-center gap-1.5 px-3 py-2 rounded-xl bg-white hover:bg-slate-50 border border-slate-200 text-slate-700 text-xs font-semibold"
          >
            <Download className="w-3.5 h-3.5 text-slate-500" /> 导出分享包
          </a>
        </div>
      </div>

      {toast && (
        <div className="px-4 py-3 rounded-xl bg-sky-50 border border-sky-200 text-xs font-medium text-sky-900 flex items-center justify-between">
          <span>{toast}</span>
          <button onClick={() => setToast(null)} className="text-sky-600 hover:text-sky-900">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* SUB-TAB 1: TANGIBLE MEMORY VAULT */}
      {subTab === 'vault' && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2 text-xs font-semibold">
              {[
                { id: 'ALL', lbl: '全部记忆' },
                { id: 'GUARDRAIL', lbl: '🛡️ GUARDRAIL 护栏' },
                { id: 'SKILL', lbl: '⚙️ SKILL 技能' },
                { id: 'PREFERENCE', lbl: '💜 PREFERENCE 个人喜好' },
                { id: 'ACTIVE', lbl: '活跃 ACTIVE' },
                { id: 'CANDIDATE', lbl: '待核验 CANDIDATE' },
              ].map((f) => (
                <button
                  key={f.id}
                  onClick={() => setTypeFilter(f.id)}
                  className={`px-3 py-1.5 rounded-full border transition ${
                    typeFilter === f.id
                      ? 'bg-slate-900 text-white border-slate-900'
                      : 'bg-white text-slate-600 border-slate-200 hover:border-slate-300'
                  }`}
                >
                  {f.lbl}
                </button>
              ))}
            </div>

            <div className="inline-flex rounded-xl bg-slate-100 p-1 border border-slate-200 text-xs">
              <button
                onClick={() => setGroupByTask(true)}
                className={`px-3 py-1 rounded-lg font-semibold flex items-center gap-1 transition ${
                  groupByTask ? 'bg-white text-slate-900 shadow-xs' : 'text-slate-500 hover:text-slate-800'
                }`}
              >
                <FolderKanban className="w-3.5 h-3.5 text-sky-600" /> 按清洗任务分组
              </button>
              <button
                onClick={() => setGroupByTask(false)}
                className={`px-3 py-1 rounded-lg font-semibold flex items-center gap-1 transition ${
                  !groupByTask ? 'bg-white text-slate-900 shadow-xs' : 'text-slate-500 hover:text-slate-800'
                }`}
              >
                <Layers className="w-3.5 h-3.5 text-slate-500" /> 平铺视图
              </button>
            </div>
          </div>

          {/* Task Filter Strip */}
          {allVaultTasks.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              <span className="text-slate-400 font-mono mr-1">来源任务筛选:</span>
              <button
                onClick={() => setVaultTaskFilter('ALL')}
                className={`px-2.5 py-1 rounded-lg border font-mono ${
                  vaultTaskFilter === 'ALL'
                    ? 'bg-sky-600 text-white border-sky-600'
                    : 'bg-white text-slate-600 border-slate-200 hover:border-slate-300'
                }`}
              >
                全部任务
              </button>
              {allVaultTasks.map((tk) => (
                <button
                  key={tk}
                  onClick={() => setVaultTaskFilter(tk)}
                  className={`px-2.5 py-1 rounded-lg border font-mono ${
                    vaultTaskFilter === tk
                      ? 'bg-sky-600 text-white border-sky-600'
                      : 'bg-white text-slate-600 border-slate-200 hover:border-slate-300'
                  }`}
                >
                  {tk}
                </button>
              ))}
            </div>
          )}

          {(() => {
            const renderCard = (m: MemoryItem) => {
              const isFlipped = flippedIds.has(m.memory_id);
              const isSkill = m.memory_type === 'SKILL';
              const isPref = m.memory_type === 'PREFERENCE';
              const tf = (m.trigger_features || {}) as any;
              const isOverride = Boolean((m.validation_evidence as any)?.admin_override);
              const srcTasks = extractSourceTasks(m);

              const headerBg =
                m.status === 'REJECTED'
                  ? 'bg-rose-50/70 border-rose-200'
                  : isPref
                  ? 'bg-violet-50/70 border-violet-200'
                  : isSkill
                  ? 'bg-emerald-50/70 border-emerald-200'
                  : 'bg-amber-50/70 border-amber-200';

              return (
                <motion.div
                  key={`${m.memory_id}@v${m.version}`}
                  layout
                  className="card-elevated rounded-2xl overflow-hidden flex flex-col justify-between"
                >
                  <div className={`px-4 py-3.5 border-b flex items-center justify-between gap-2 ${headerBg}`}>
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span
                          className={`text-[10px] font-mono font-bold px-2 py-0.5 rounded-full flex items-center gap-1 ${
                            isPref
                              ? 'bg-violet-600 text-white'
                              : isSkill
                              ? 'bg-emerald-600 text-white'
                              : 'bg-amber-600 text-white'
                          }`}
                        >
                          {isPref ? <Heart className="w-2.5 h-2.5" /> : isSkill ? <Sparkles className="w-2.5 h-2.5" /> : <Shield className="w-2.5 h-2.5" />}
                          {m.memory_type}
                        </span>
                        <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-white border border-slate-200 text-slate-600">
                          v{m.version}
                        </span>
                        <span
                          className={`text-[10px] font-mono font-bold px-2 py-0.5 rounded-full ${
                            m.status === 'ACTIVE'
                              ? 'bg-emerald-100 text-emerald-800'
                              : m.status === 'CANDIDATE'
                              ? 'bg-amber-100 text-amber-800'
                              : m.status === 'REJECTED'
                              ? 'bg-rose-100 text-rose-800'
                              : 'bg-slate-200 text-slate-600'
                          }`}
                        >
                          {m.status}
                        </span>
                      </div>
                      <h3 className="text-sm font-bold text-slate-900 truncate mt-1.5" title={m.title}>
                        {m.title}
                      </h3>
                      <div className="text-[10.5px] font-mono text-slate-500 mt-0.5">
                        {m.memory_id} · {m.trust_meta?.label || m.status}
                      </div>
                    </div>
                    <TrustRing value={m.confidence} verified={m.trust_meta?.verified} override={isOverride} isPref={isPref} />
                  </div>

                  <div className="p-4 flex-1 space-y-3 text-xs">
                    {!isFlipped ? (
                      <>
                        {/* Explicit Task Provenance Pills */}
                        <div className="flex flex-wrap items-center gap-1 text-[10px] font-mono">
                          <span className="text-slate-400">来源任务:</span>
                          {srcTasks.map((tk) => (
                            <span key={tk} className="px-2 py-0.5 rounded-md bg-indigo-50 text-indigo-700 border border-indigo-200 font-semibold">
                              {tk}
                            </span>
                          ))}
                        </div>

                        <div className="flex flex-wrap gap-1.5 font-mono text-[10px]">
                          <span
                            className={`px-2 py-0.5 rounded-full border ${
                              tf.requires_fd
                                ? 'bg-sky-50 border-sky-200 text-sky-700 font-semibold'
                                : 'bg-slate-50 border-slate-200 text-slate-500'
                            }`}
                          >
                            requires_fd={String(Boolean(tf.requires_fd))}
                          </span>
                          {(tf.target_col_kinds || []).slice(0, 3).map((k: string) => (
                            <span key={k} className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-600">
                              {k}
                            </span>
                          ))}
                        </div>

                        <div>
                          <div className="text-[10px] font-mono font-semibold text-slate-400 uppercase mb-0.5">适用条件</div>
                          <p className="text-slate-700 leading-relaxed line-clamp-3">{m.condition}</p>
                        </div>

                        <div className="p-2.5 rounded-xl bg-rose-50/70 border border-rose-200/80">
                          <div className="text-[10px] font-mono font-semibold text-rose-600 uppercase mb-0.5">禁忌边界</div>
                          <p className="text-rose-900/85 leading-relaxed line-clamp-2">{m.contraindications}</p>
                        </div>

                        {m.code_template && (
                          <details className="rounded-xl border border-slate-200 bg-slate-50">
                            <summary className="px-3 py-1.5 text-[11px] font-mono font-semibold text-emerald-700 cursor-pointer flex items-center gap-1.5">
                              <Code2 className="w-3.5 h-3.5" /> 展开可复用代码模板
                            </summary>
                            <pre className="p-3 text-[10.5px] font-mono text-slate-100 bg-[#0F172A] overflow-x-auto rounded-b-xl">
                              {m.code_template}
                            </pre>
                          </details>
                        )}

                        <div className="flex items-center justify-between pt-2 border-t border-slate-100 text-[10.5px] font-mono text-slate-500">
                          <span>召回 {m.retrieved_count} 次</span>
                          <span className="text-emerald-700 font-semibold">AST 实证 {m.adopted_count} 次</span>
                          <span>SHA {m.checksum}</span>
                        </div>
                      </>
                    ) : (
                      <div className="space-y-3">
                        <div className="text-[10.5px] font-mono font-bold text-slate-500 uppercase flex items-center gap-1">
                          <GitBranch className="w-3.5 h-3.5 text-sky-600" /> Append-Only 版本谱系
                        </div>
                        <div className="space-y-1.5">
                          {(m.versions || []).map((v) => (
                            <div
                              key={v.version}
                              className="flex items-center justify-between px-3 py-1.5 rounded-lg bg-slate-50 border border-slate-200 font-mono text-[11px]"
                            >
                              <span>
                                <b className="text-slate-900">v{v.version}</b> · {v.status} · T={(v.confidence * 100).toFixed(0)}%
                              </span>
                              {v.version !== m.version && (
                                <button
                                  onClick={() => handleRollback(m, v.version)}
                                  className="flex items-center gap-1 px-2 py-0.5 rounded bg-white border border-slate-300 hover:border-amber-400 text-amber-700 text-[10px]"
                                >
                                  <RotateCcw className="w-3 h-3" /> 回滚
                                </button>
                              )}
                            </div>
                          ))}
                        </div>
                        {m.validations && m.validations.length > 0 && (
                          <div className="space-y-1">
                            <div className="text-[10px] font-mono font-bold text-emerald-700 uppercase">Gate 3 验证记录</div>
                            {m.validations.slice(0, 3).map((vl) => (
                              <div key={vl.id} className="px-3 py-1.5 rounded-lg bg-emerald-50/70 border border-emerald-200 font-mono text-[10px] text-slate-700 flex justify-between">
                                <span>
                                  v{vl.version} · {vl.decision}
                                </span>
                                {vl.delta_edr !== null && (
                                  <span className={vl.delta_edr >= 0 ? 'text-emerald-700 font-bold' : 'text-rose-600 font-bold'}>
                                    ΔEDR {vl.delta_edr >= 0 ? '+' : ''}
                                    {vl.delta_edr.toFixed(2)} / ΔFP {vl.delta_false_edits?.toFixed(0)}
                                  </span>
                                )}
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                  </div>

                  <div className="px-4 py-2.5 bg-slate-50 border-t border-slate-100 flex items-center justify-between text-[11px]">
                    <button onClick={() => toggleFlip(m.memory_id)} className="flex items-center gap-1 font-mono text-slate-500 hover:text-sky-700">
                      <GitBranch className="w-3.5 h-3.5" /> {isFlipped ? '返回正面' : `谱系 (${m.versions?.length || 1})`}
                    </button>
                    <div className="flex items-center gap-1.5">
                      <button
                        onClick={() => openEdit(m)}
                        className="flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white border border-slate-200 hover:border-slate-300 text-slate-700 font-medium"
                      >
                        <Edit3 className="w-3 h-3" /> 编辑
                      </button>
                      {m.status !== 'ACTIVE' ? (
                        <button
                          onClick={() => handleStatusChange(m, 'ACTIVE', false)}
                          className="flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 text-emerald-700 font-semibold"
                        >
                          <CheckCircle2 className="w-3 h-3" /> 启用
                        </button>
                      ) : (
                        <button
                          onClick={() => handleStatusChange(m, 'RETIRED', false)}
                          className="px-2.5 py-1 rounded-lg bg-white hover:bg-rose-50 border border-slate-200 hover:border-rose-200 text-slate-600 hover:text-rose-700 font-medium"
                        >
                          退役
                        </button>
                      )}
                    </div>
                  </div>
                </motion.div>
              );
            };

            if (!groupByTask) {
              return <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">{filtered.map(renderCard)}</div>;
            }

            return (
              <div className="space-y-6">
                {vaultGroupedByTask.map(([taskLabel, groupItems]) => (
                  <div key={taskLabel} className="space-y-3">
                    <div className="flex items-center justify-between px-4 py-2 rounded-xl bg-white border border-slate-200 shadow-2xs">
                      <div className="flex items-center gap-2 text-xs font-bold text-slate-900">
                        <FolderKanban className="w-4 h-4 text-sky-600" />
                        <span>来源清洗任务：{taskLabel}</span>
                      </div>
                      <span className="text-[11px] font-mono text-slate-500">{groupItems.length} 条记忆</span>
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
                      {groupItems.map(renderCard)}
                    </div>
                  </div>
                ))}
              </div>
            );
          })()}
        </div>
      )}

      {/* SUB-TAB 2: DISTILLATION & CEGAR FORGE */}
      {subTab === 'forge' && (
        <div className="space-y-5">
          <div className="card-elevated rounded-2xl p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h2 className="text-base font-bold text-slate-900">按任务选择清洗轨迹 · 经验蒸馏与三道门禁安检</h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  先选择具体的数据清洗任务与对应运行记录，再体验「列名脱敏涡流 → MemoryAgent 结晶 → Gate 1/2/3 安检入库」
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2.5">
                <InlineModelPicker
                  value={distillModel}
                  onChange={setDistillModel}
                  disabled={distilling}
                  label="蒸馏模型"
                  compact
                  refreshKey={llmVersion}
                  onOpenSettings={onOpenModelSettings}
                />
                <label className="flex items-center gap-1.5 text-xs text-slate-600 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={runGate3Live}
                    onChange={(e) => setRunGate3Live(e.target.checked)}
                    disabled={distilling}
                    className="accent-indigo-600"
                  />
                  实时跑 Gate 3 (~30s)
                </label>
                <button
                  onClick={startDistill}
                  disabled={distilling || !selectedRunId}
                  className="flex items-center gap-1.5 px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-xs font-bold shadow-xs"
                >
                  <Sparkles className="w-3.5 h-3.5" /> {distilling ? '蒸馏提纯中...' : '启动经验蒸馏'}
                </button>
                {distilling && (
                  <button
                    onClick={stopDistill}
                    className="flex items-center gap-1.5 px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 text-white text-xs font-bold shadow-xs"
                  >
                    <Square className="w-3.5 h-3.5 fill-current" /> 停止蒸馏
                  </button>
                )}
              </div>
            </div>

            {/* Task Filter Pills */}
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              <span className="text-slate-400 font-mono mr-1">按任务分组筛选:</span>
              <button
                onClick={() => setForgeTaskFilter('ALL')}
                disabled={distilling}
                className={`px-2.5 py-1 rounded-lg border font-mono ${
                  forgeTaskFilter === 'ALL'
                    ? 'bg-slate-900 text-white border-slate-900'
                    : 'bg-white text-slate-600 border-slate-200 hover:border-slate-300'
                }`}
              >
                全部任务 ({runs.length})
              </button>
              {forgeTaskNames.map((tn) => (
                <button
                  key={tn}
                  onClick={() => {
                    setForgeTaskFilter(tn);
                    const first = runs.find((r) => r.task_id === tn);
                    if (first && !distilling) setSelectedRunId(first.run_id);
                  }}
                  disabled={distilling}
                  title={tn}
                  className={`px-2.5 py-1 rounded-lg border ${
                    forgeTaskFilter === tn
                      ? 'bg-indigo-600 text-white border-indigo-600 font-semibold'
                      : 'bg-white text-slate-700 border-slate-200 hover:border-slate-300'
                  }`}
                >
                  {getTaskZhLabel(tn)}
                </button>
              ))}
            </div>

            {/* Clickable Task Run Cards */}
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5 max-h-48 overflow-y-auto pr-1">
              {forgeVisibleRuns.slice(0, 24).map((r) => {
                const active = r.run_id === selectedRunId;
                return (
                  <button
                    key={r.run_id}
                    type="button"
                    disabled={distilling}
                    onClick={() => setSelectedRunId(r.run_id)}
                    className={`text-left p-3 rounded-xl border transition ${
                      active
                        ? 'bg-indigo-50 border-indigo-400 ring-1 ring-indigo-300'
                        : 'bg-white border-slate-200 hover:border-slate-300'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5 min-w-0">
                        <span
                          className={`text-[9.5px] font-mono font-bold px-1.5 py-0.5 rounded shrink-0 ${
                            r.source === 'web_live' ? 'bg-emerald-100 text-emerald-800' : 'bg-sky-100 text-sky-800'
                          }`}
                        >
                          {r.source === 'web_live' ? '真跑 LIVE' : r.source.replace('benchmark_', '').toUpperCase()}
                        </span>
                        <span className="text-xs font-bold text-slate-900 truncate" title={r.task_id}>
                          {getTaskZhLabel(r.task_id)}
                        </span>
                      </div>
                      <span className="text-[10px] font-mono text-slate-500 shrink-0">改动 {r.changed_cells} 格</span>
                    </div>
                    <div className="flex items-center justify-between gap-2 mt-1 text-[10.5px] font-mono text-slate-500">
                      <span className="truncate">{r.model || r.run_id.slice(-12)}</span>
                      <span className={r.status === 'ok' ? 'text-emerald-700 font-semibold' : 'text-amber-700'}>
                        {r.status === 'ok' ? '成功' : r.status === 'stopped' ? '已停止' : '未出码'} · {r.elapsed_s}s
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>

            {selectedRunObj && (
              <div className="px-3.5 py-2 rounded-xl bg-slate-50 border border-slate-200 flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono text-slate-600">
                <span>
                  当前选中清洗任务：<b className="text-slate-900 font-sans">{getTaskZhLabel(selectedRunObj.task_id)}</b>（{selectedRunObj.run_id}）
                </span>
                <span>
                  状态 {selectedRunObj.status === 'ok' ? '成功' : selectedRunObj.status === 'stopped' ? '已停止' : selectedRunObj.status} · 改动 {selectedRunObj.changed_cells} 格 · 注入记忆 {selectedRunObj.memories.length} 条
                </span>
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
            {/* Stage 1 */}
            <div className="card-elevated rounded-2xl p-5 space-y-3">
              <div className="flex items-center justify-between text-xs font-mono font-bold text-sky-700">
                <span>STAGE 1 · 列名脱敏与 AST 涡流</span>
                <EyeOff className="w-4 h-4" />
              </div>
              {!vortex ? (
                <div className="h-52 flex items-center justify-center text-xs text-slate-400 border border-dashed border-slate-200 rounded-xl">
                  点击「启动经验蒸馏」查看列名匿名化映射
                </div>
              ) : (
                <div className="space-y-2">
                  {(vortex.anonymized_columns || []).slice(0, 6).map((c: any) => (
                    <div key={c.raw_col} className="flex items-center justify-between px-3 py-1.5 rounded-lg bg-slate-50 border border-slate-200 font-mono text-[11px]">
                      <span className="line-through text-slate-400 truncate max-w-[95px]">{c.raw_col}</span>
                      <ArrowRight className="w-3 h-3 text-sky-500" />
                      <span className="text-sky-700 font-semibold">{c.anonymized_kind}</span>
                      <span className="text-slate-500">Δ{c.changed}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Stage 2 */}
            <div className="card-elevated rounded-2xl p-5 space-y-3">
              <div className="text-xs font-mono font-bold text-indigo-700">STAGE 2 · 候选记忆结晶</div>
              {!candidate ? (
                <div className="h-52 flex flex-col items-center justify-center text-xs text-slate-400 border border-dashed border-slate-200 rounded-xl">
                  {distilling ? <RefreshCw className="w-5 h-5 animate-spin text-indigo-500 mb-2" /> : null}
                  {distilling ? 'MemoryAgent 正在独立抽象规律...' : '等待凝结为结构化记忆卡'}
                </div>
              ) : (
                <div className="p-4 rounded-xl bg-indigo-50/60 border border-indigo-200 space-y-2 text-xs">
                  <div className="flex justify-between font-mono text-[10.5px]">
                    <span className="font-bold text-indigo-700">{candidate.memory.memory_type} · v1</span>
                    <span className="text-slate-500">{candidate.memory.memory_id}</span>
                  </div>
                  <div className="text-sm font-bold text-slate-900">{candidate.memory.title}</div>
                  <p className="text-slate-700 leading-relaxed">{candidate.memory.condition}</p>
                  <p className="text-rose-700 bg-rose-50 p-2 rounded-lg border border-rose-200">{candidate.memory.contraindications}</p>
                </div>
              )}
            </div>

            {/* Stage 3 */}
            <div className="card-elevated rounded-2xl p-5 space-y-3">
              <div className="flex items-center justify-between text-xs font-mono font-bold text-emerald-700">
                <span>STAGE 3 · 三道门禁安检</span>
                {finalVerdict && <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800">{finalVerdict}</span>}
              </div>
              <div className="space-y-2">
                {[1, 2, 3].map((gn) => {
                  const g = gates.find((x) => x.gate === gn);
                  return (
                    <div
                      key={gn}
                      className={`p-3 rounded-xl border text-xs ${
                        !g
                          ? 'bg-slate-50 border-slate-200 text-slate-400'
                          : g.passed === true
                          ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
                          : g.passed === false
                          ? 'bg-rose-50 border-rose-200 text-rose-900'
                          : 'bg-amber-50 border-amber-200 text-amber-900'
                      }`}
                    >
                      <div className="flex items-center justify-between font-semibold">
                        <span>{g?.name || `Gate ${gn} 等待扫描`}</span>
                        {g?.passed === true && <CheckCircle2 className="w-4 h-4 text-emerald-600" />}
                        {g?.passed === false && <XCircle className="w-4 h-4 text-rose-600" />}
                      </div>
                      {g && <div className="text-[11px] font-mono mt-1 opacity-85">{g.detail}</div>}
                    </div>
                  );
                })}
              </div>
            </div>
          </div>

          {/* Real CEGAR Showcase */}
          {cegar && (
            <div className="card-elevated rounded-2xl p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="text-[11px] font-mono font-bold text-rose-600 uppercase">REAL CEGAR SELF-REFINEMENT REPLAY</div>
                  <h3 className="text-base font-bold text-slate-900">真实实验案例：{cegar.title}（{cegar.memory_id}）</h3>
                </div>
                <div className="flex gap-1.5 text-xs font-medium">
                  {['1. v1 冲突触发', '2. CEGAR 诊断', '3. v2 自主收敛'].map((lbl, idx) => (
                    <button
                      key={lbl}
                      onClick={() => setCegarStep(idx)}
                      className={`px-3 py-1.5 rounded-lg border ${
                        cegarStep === idx ? 'bg-rose-600 text-white border-rose-600' : 'bg-white text-slate-600 border-slate-200'
                      }`}
                    >
                      {lbl}
                    </button>
                  ))}
                </div>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4 font-mono">
                <div className="p-4 rounded-xl bg-slate-50 border border-slate-200">
                  <div className="text-xs text-slate-500">验证集平均 ΔEDR</div>
                  <div className="text-lg font-bold mt-1 flex items-center gap-2">
                    <span className="text-rose-600">{cegar.highlights.v1_delta_edr.toFixed(2)}</span>
                    <ArrowRight className="w-4 h-4 text-slate-400" />
                    <span className="text-emerald-700">{cegarStep >= 2 ? cegar.highlights.v2_delta_edr.toFixed(2) : '...'}</span>
                  </div>
                </div>
                <div className="p-4 rounded-xl bg-slate-50 border border-slate-200">
                  <div className="text-xs text-slate-500">验证集额外误改 ΔFP</div>
                  <div className="text-lg font-bold mt-1 flex items-center gap-2">
                    <span className="text-rose-600">+{cegar.highlights.v1_delta_fp.toFixed(1)}</span>
                    <ArrowRight className="w-4 h-4 text-slate-400" />
                    <span className="text-emerald-700">{cegarStep >= 2 ? `+${cegar.highlights.v2_delta_fp.toFixed(1)}` : '...'}</span>
                  </div>
                </div>
                <div className="p-4 rounded-xl bg-slate-50 border border-slate-200">
                  <div className="text-xs text-slate-500">flights_0.5 坏例收敛</div>
                  <div className="text-lg font-bold mt-1 flex items-center gap-2">
                    <span className="text-rose-600">{cegar.highlights.flights_bad_case_v1_fp} 格</span>
                    <ArrowRight className="w-4 h-4 text-slate-400" />
                    <span className="text-emerald-700">{cegarStep >= 2 ? `${cegar.highlights.flights_bad_case_v2_fp} 格 (↓97%)` : '...'}</span>
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Edit / Create Modal */}
      {(editing || isNewModal) && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="w-full max-w-2xl rounded-2xl bg-white border border-slate-200 shadow-2xl overflow-hidden">
            <div className="px-5 py-4 bg-slate-50 border-b border-slate-200 flex justify-between items-center">
              <div>
                <h3 className="text-sm font-bold text-slate-900">
                  {editing ? `编辑记忆（将仅追加派生 v${editing.version + 1}）` : '新建自定义记忆'}
                </h3>
                <p className="text-[11px] text-amber-700 mt-0.5">零信任原则：保存过 Gate 1 安检，自动重置为 CANDIDATE 且 Trust 封顶 0.45</p>
              </div>
              <button onClick={() => { setEditing(null); setIsNewModal(false); }} className="text-slate-400 hover:text-slate-700">
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="p-5 space-y-3 text-xs max-h-[70vh] overflow-y-auto">
              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="text-slate-600 font-medium block mb-1">类型</label>
                  <select
                    value={form.memory_type}
                    onChange={(e) => setForm({ ...form, memory_type: e.target.value })}
                    className="w-full px-2.5 py-2 rounded-xl border border-slate-200"
                  >
                    <option value="GUARDRAIL">GUARDRAIL 护栏</option>
                    <option value="SKILL">SKILL 技能</option>
                    <option value="PREFERENCE">PREFERENCE 偏好</option>
                  </select>
                </div>
                <div className="col-span-2">
                  <label className="text-slate-600 font-medium block mb-1">标题</label>
                  <input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} className="w-full px-3 py-2 rounded-xl border border-slate-200" />
                </div>
              </div>
              <div>
                <label className="text-slate-600 font-medium block mb-1">适用条件</label>
                <textarea rows={2} value={form.condition} onChange={(e) => setForm({ ...form, condition: e.target.value })} className="w-full px-3 py-2 rounded-xl border border-slate-200" />
              </div>
              <div>
                <label className="text-rose-700 font-medium block mb-1">禁忌边界（必填）</label>
                <textarea rows={2} value={form.contraindications} onChange={(e) => setForm({ ...form, contraindications: e.target.value })} className="w-full px-3 py-2 rounded-xl border border-rose-200" />
              </div>
              <div>
                <label className="text-slate-600 font-medium block mb-1">推荐动作</label>
                <textarea rows={2} value={form.recommended_action} onChange={(e) => setForm({ ...form, recommended_action: e.target.value })} className="w-full px-3 py-2 rounded-xl border border-slate-200" />
              </div>
              <div>
                <label className="text-emerald-700 font-medium block mb-1">可选 Python 模板（严禁 drop / os / 硬编码列名）</label>
                <textarea rows={4} value={form.code_template} onChange={(e) => setForm({ ...form, code_template: e.target.value })} className="w-full px-3 py-2 rounded-xl border border-slate-200 font-mono bg-slate-50" />
              </div>
            </div>
            <div className="px-5 py-3 bg-slate-50 border-t border-slate-200 flex justify-end gap-2">
              <button onClick={() => { setEditing(null); setIsNewModal(false); }} className="px-3.5 py-1.5 rounded-xl border border-slate-200 bg-white text-slate-600 text-xs">
                取消
              </button>
              <button onClick={saveForm} className="px-4 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold">
                过 Gate 1 安检并追加保存
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Admin Override Modal */}
      {overrideTarget && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="w-full max-w-md rounded-2xl bg-white border border-amber-300 shadow-2xl p-5 space-y-4">
            <div className="flex items-start gap-3">
              <AlertTriangle className="w-6 h-6 text-amber-600 shrink-0" />
              <div>
                <h3 className="text-sm font-bold text-slate-900">零信任门禁提醒：该记忆尚未过 Gate 3 校验</h3>
                <p className="text-xs text-slate-600 mt-1 leading-relaxed">
                  开启「管理员强制启用」后，系统会附加 <b className="font-mono text-amber-700">UNVERIFIED_OVERRIDE</b>{' '}
                  审计黄标，并将检索信任权重封顶在 <b className="font-mono">Trust ≤ 0.55</b>。
                </p>
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button onClick={() => setOverrideTarget(null)} className="px-3.5 py-1.5 rounded-xl border border-slate-200 text-xs text-slate-600">
                取消
              </button>
              <button
                onClick={() => handleStatusChange(overrideTarget, 'ACTIVE', true)}
                className="px-4 py-1.5 rounded-xl bg-amber-600 hover:bg-amber-500 text-white text-xs font-semibold flex items-center gap-1"
              >
                <ShieldAlert className="w-3.5 h-3.5" /> 管理员强制启用 (Trust ≤ 0.55)
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
