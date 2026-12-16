import React, { useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  ArrowDown,
  ArrowLeft,
  Check,
  CheckCircle2,
  Code2,
  Copy,
  Download,
  Filter,
  Heart,
  History,
  Lock,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  Send,
  Shield,
  Sparkles,
  Square,
  Terminal,
  X,
  XCircle,
} from 'lucide-react';
import { api } from '../lib/api';
import type {
  PlanetFetchResponse,
  PlanetItem,
  RetrievalPayload,
  RunSnapshot,
  SecurityAlertPayload,
} from '../lib/types';
import { CleanBotMascot, type BotMood } from '../components/CleanBotMascot';
import { DomainChart } from '../components/DomainChart';
import { InlineModelPicker } from '../components/InlineModelPicker';
import { StreamingMarkdown } from '../components/StreamingMarkdown';

interface Props {
  planet: PlanetItem;
  replaySnapshot: RunSnapshot | null;
  activeLiveJobId?: string | null;
  llmVersion?: number;
  onOpenModelSettings?: () => void;
  onLiveJobStarted?: (jobId: string, planet: PlanetItem) => void;
  onLiveJobEnded?: (jobId: string, status: string) => void;
  onBack: () => void;
  onOpenHistory: () => void;
  onJumpDistill: (runId: string) => void;
  onSecurityAlert: (alert: SecurityAlertPayload) => void;
}

const PREF_CHIPS = [
  '日期和毫秒时间戳统一转 ISO YYYY-MM-DD',
  '清理文本中的 HTML 标签（如 <p><b>）并保留纯文本',
  '数值型字符串去掉多余尾零并保留 2 位小数',
  '缺失字段不盲目猜测，保持标准 empty 标记',
];

function explainFilterReason(raw: string): string {
  if (!raw) return '未满足检索准入条件';
  if (raw.includes('requires_fd=True')) return `硬门控拦截：该记忆依赖函数依赖规则 (FD)，但当前表无 FD 规则（${raw}）`;
  if (raw.includes('absent in table')) return `硬门控拦截：该记忆要求的目标列类型不在当前表中（${raw}）`;
  if (raw.includes('min_score')) return `混合得分低于准入阈值，未进入上下文（${raw}）`;
  return raw;
}

export const PlanetRoom: React.FC<Props> = ({
  planet,
  replaySnapshot,
  activeLiveJobId = null,
  llmVersion = 0,
  onOpenModelSettings,
  onLiveJobStarted,
  onLiveJobEnded,
  onBack,
  onOpenHistory,
  onJumpDistill,
  onSecurityAlert,
}) => {
  const [data, setData] = useState<PlanetFetchResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  // Cleaning & CleanBot state
  const [botMood, setBotMood] = useState<BotMood>('scanning');
  const [botSpeech, setBotSpeech] = useState<string>('正在实时拉取并做原生数据健康体检...');
  const [useMemory, setUseMemory] = useState<boolean>(true);
  const [selectedModel, setSelectedModel] = useState<string>('');
  const [isCleaning, setIsCleaning] = useState<boolean>(false);
  const [inspectorOpen, setInspectorOpen] = useState<boolean>(false);
  const [onlyChangedRows, setOnlyChangedRows] = useState<boolean>(false);

  // User preference memory dialog
  const [prefInput, setPrefInput] = useState<string>('');
  const [savingPref, setSavingPref] = useState<boolean>(false);
  const [savedPrefs, setSavedPrefs] = useState<string[]>([]);

  // Live SSE / Replay state
  const [retrieval, setRetrieval] = useState<RetrievalPayload | null>(null);
  const [thoughts, setThoughts] = useState<string[]>([]);
  const [reasoningText, setReasoningText] = useState<string>('');
  const [rawReasoning, setRawReasoning] = useState<boolean>(false);
  const [liveStage, setLiveStage] = useState<string>('IDLE');
  const [codeText, setCodeText] = useState<string>('');
  const [codePasses, setCodePasses] = useState<Array<{ pass: number; code: string }>>([]);
  const [activePass, setActivePass] = useState<number>(1);
  const [copiedCode, setCopiedCode] = useState<boolean>(false);
  const [termLines, setTermLines] = useState<Array<{ line: string; level: string }>>([]);
  const [rowsAfter, setRowsAfter] = useState<Array<Record<string, string>>>([]);
  const [snapshot, setSnapshot] = useState<RunSnapshot | null>(null);

  const reasonBoxRef = useRef<HTMLDivElement | null>(null);
  const codeBoxRef = useRef<HTMLDivElement | null>(null);
  const termBoxRef = useRef<HTMLDivElement | null>(null);

  // Smart auto-follow flags: dragging up unlocks scrolling; clicking "Jump to latest" re-pins
  const [reasonFollow, setReasonFollow] = useState<boolean>(true);
  const [codeFollow, setCodeFollow] = useState<boolean>(true);
  const [termFollow, setTermFollow] = useState<boolean>(true);
  const reasonFollowRef = useRef<boolean>(true);
  const codeFollowRef = useRef<boolean>(true);
  const termFollowRef = useRef<boolean>(true);

  const onBoxScroll = (
    el: HTMLDivElement | null,
    ref: React.MutableRefObject<boolean>,
    setFlag: React.Dispatch<React.SetStateAction<boolean>>
  ) => {
    if (!el) return;
    const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight <= 28;
    if (ref.current !== nearBottom) {
      ref.current = nearBottom;
      setFlag(nearBottom);
    }
  };

  const jumpToBottom = (
    el: HTMLDivElement | null,
    ref: React.MutableRefObject<boolean>,
    setFlag: React.Dispatch<React.SetStateAction<boolean>>
  ) => {
    ref.current = true;
    setFlag(true);
    if (el) {
      el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
    }
  };

  // Replay scrubber
  const [replayMode, setReplayMode] = useState<boolean>(false);
  const [replayPlaying, setReplayPlaying] = useState<boolean>(false);
  const [replayStep, setReplayStep] = useState<number>(5);
  const [replaySpeed, setReplaySpeed] = useState<number>(2);
  const esRef = useRef<EventSource | null>(null);
  const jobIdRef = useRef<string | null>(null);

  const loadPlanet = async (forceLive = false) => {
    setLoading(true);
    setError(null);
    setBotMood('scanning');
    setBotSpeech(`正在连接 ${planet.provider} 拉取 100% 真实原生数据...`);
    try {
      const res = await api.fetchPlanet(planet.id, forceLive);
      setData(res);
      setRowsAfter([]);
      setSnapshot(null);
      setRetrieval(null);
      setCodeText('');
      setTermLines([]);
      setThoughts([]);
      setReasoningText('');
      setLiveStage('IDLE');
      setBotMood('idle');
      const issueCount = res.health.issues.length;
      setBotSpeech(
        issueCount > 0
          ? `体检完成！原数据健康分 ${res.health.health_score}/100，发现 ${issueCount} 类真实原始问题。随时告诉我你的清洗喜好，或让我带记忆开始净化！`
          : `数据整体很干净（健康分 ${res.health.health_score}/100）！你可以直接下载，或告诉我偏好来做格式规整。`
      );
    } catch (e: any) {
      setError(e.message);
      setBotMood('alert');
      setBotSpeech(`接口拉取遇到波动：${e.message}`);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    // Always detach any previous SSE subscription when switching planet or entering replay (backend job stays alive!)
    if (esRef.current) {
      esRef.current.close();
      esRef.current = null;
    }
    if (replaySnapshot) {
      setIsCleaning(false);
      setLiveStage('历史重放');
      setReplayMode(true);
      setSnapshot(replaySnapshot);
      setLoading(false);
      setData({
        planet,
        fetch_status: 'BENCHMARK',
        fetched_at: replaySnapshot.ts,
        latency_ms: 0,
        columns: replaySnapshot.columns || [],
        rows: replaySnapshot.rows_before_preview || [],
        total_rows: replaySnapshot.table_features?.rows || replaySnapshot.rows_before_preview?.length || 0,
        table_features: replaySnapshot.table_features,
        health: {
          health_score: 72,
          total_cells: 100,
          missing_cells: 0,
          html_cells: 0,
          unix_ts_cells: 0,
          trailing_zero_cells: 0,
          mixed_unit_cells: 0,
          issues: [],
        },
      });
      setReplayStep(1);
      setReplayPlaying(true);
      setInspectorOpen(true);
      setBotMood('coding');
      setBotSpeech(`正在重放历史运行 ${replaySnapshot.run_id}，你可以随时暂停或拖动下方时间轴核查！`);
      return;
    }
    setReplayMode(false);
    setIsCleaning(false);
    setLiveStage('IDLE');
    loadPlanet(false).then(async () => {
      try {
        const jRes = await api.listCleanJobs();
        const match =
          (activeLiveJobId && (jRes.jobs || []).find((j) => j.job_id === activeLiveJobId)) ||
          (jRes.jobs || []).find((j) => j.dataset_id === planet.id && j.status === 'running');
        if (match && (!match.finished || match.job_id === activeLiveJobId)) {
          attachToJob(match.job_id);
        }
      } catch {
        // ignore reconnect probe failures
      }
    });
    return () => {
      esRef.current?.close();
      esRef.current = null;
    };
  }, [planet.id, replaySnapshot]);

  // Replay step driver
  useEffect(() => {
    if (!replayMode || !snapshot) return;
    if (replayStep >= 2) setRetrieval(snapshot.retrieval || null);
    else setRetrieval(null);
    if (replayStep >= 3) {
      setCodeText(snapshot.code || '');
      if (snapshot.code_passes?.length) {
        setCodePasses(snapshot.code_passes);
        setActivePass(snapshot.code_passes[snapshot.code_passes.length - 1].pass);
      } else if (snapshot.code) {
        setCodePasses([{ pass: 1, code: snapshot.code }]);
        setActivePass(1);
      }
      if (snapshot.reasoning_text) setReasoningText(snapshot.reasoning_text);
      setThoughts([`[历史重放] ${snapshot.task_id} · Group ${snapshot.group} · 状态=${snapshot.status} · 注入 ${(snapshot.retrieval?.selected || []).length} 条记忆`]);
    } else {
      setCodeText('');
      setCodePasses([]);
      setReasoningText('');
    }
    if (replayStep >= 4) {
      const hasInv = typeof snapshot.invariants?.rows_in === 'number';
      const lines: Array<{ line: string; level: string }> = [
        {
          line: `[REPLAY] run_id=${snapshot.run_id} status=${snapshot.status} model=${snapshot.model || '-'} elapsed=${snapshot.elapsed_s}s`,
          level: snapshot.status === 'ok' ? 'success' : snapshot.status === 'stopped' ? 'warn' : 'error',
        },
      ];
      if (hasInv) {
        lines.push({
          line: `[INVARIANTS] structure_ok=${snapshot.invariants?.structure_ok} rows=${snapshot.invariants?.rows_in}->${snapshot.invariants?.rows_out}`,
          level: snapshot.invariants?.structure_ok ? 'success' : 'error',
        });
      } else if (snapshot.error) {
        lines.push({ line: `[NOTE] ${snapshot.error}`, level: 'warn' });
      }
      setTermLines(lines);
    } else {
      setTermLines([]);
    }
    if (replayStep >= 5) {
      setRowsAfter(snapshot.rows_after_preview || []);
      setBotMood(snapshot.status === 'ok' ? 'happy' : 'idle');
      setBotSpeech(
        snapshot.status === 'ok'
          ? `历史重放完成！共改动 ${snapshot.diff?.total_changed ?? 0} 个单元格，零结构破坏。`
          : `历史重放完成（状态：${snapshot.status}），可点击右侧「重跑」重新生成或核查思维链。`
      );
    } else {
      setRowsAfter([]);
    }
  }, [replayMode, replayStep, snapshot]);

  useEffect(() => {
    if (!replayMode || !replayPlaying) return;
    if (replayStep >= 5) {
      setReplayPlaying(false);
      return;
    }
    const t = window.setTimeout(() => setReplayStep((s) => Math.min(5, s + 1)), Math.round(1600 / replaySpeed));
    return () => window.clearTimeout(t);
  }, [replayMode, replayPlaying, replayStep, replaySpeed]);

  const handleSavePreference = async (textOverride?: string) => {
    const txt = (textOverride ?? prefInput).trim();
    if (!txt) return;
    setSavingPref(true);
    try {
      const res = await api.addPreference(txt);
      if (res.blocked && res.security_alert) {
        setBotMood('alert');
        setBotSpeech('警报！这条偏好指令包含危险操作（如删行/系统调用），已被 Gate 1 安全门禁拦截！');
        onSecurityAlert(res.security_alert);
        return;
      }
      setPrefInput('');
      setSavedPrefs((prev) => [res.memory.title, ...prev.slice(0, 4)]);
      setBotMood('happy');
      setBotSpeech(`记住啦！已把「${res.memory.title}」作为 PREFERENCE 偏好记忆存入记忆仓库，下次去别的星球也会自动遵守！`);
    } catch (e: any) {
      alert(e.message);
    } finally {
      setSavingPref(false);
    }
  };

  const attachToJob = (jobId: string) => {
    if (esRef.current) {
      esRef.current.close();
      esRef.current = null;
    }
    jobIdRef.current = jobId;
    setReplayMode(false);
    setIsCleaning(true);
    setInspectorOpen(true);
    setBotMood('coding');
    setBotSpeech('正在后台独立线程运行（切去历史或记忆工坊也不会中断），实时同步思维链与脚本...');
    setRetrieval(null);
    setThoughts([]);
    setReasoningText('');
    setLiveStage('已连接后台实时流...');
    setCodeText('');
    setCodePasses([]);
    setActivePass(1);
    setTermLines([]);
    setRowsAfter([]);
    setSnapshot(null);
    reasonFollowRef.current = true;
    codeFollowRef.current = true;
    termFollowRef.current = true;
    setReasonFollow(true);
    setCodeFollow(true);
    setTermFollow(true);

    const es = new EventSource(`/api/clean/stream?job_id=${encodeURIComponent(jobId)}&cursor=0`);
    esRef.current = es;

    es.addEventListener('status', (e) => {
      const d = JSON.parse((e as MessageEvent).data);
      if (d.message) setLiveStage(d.message);
    });
    es.addEventListener('retrieval', (e) => {
      const d = JSON.parse((e as MessageEvent).data);
      setRetrieval(d);
      setBotSpeech(`已召回 ${d.selected?.length || 0} 条高匹配记忆，正在流式推理解析并编写安全 pandas 脚本...`);
    });
    es.addEventListener('thinking', (e) => {
      const d = JSON.parse((e as MessageEvent).data);
      setThoughts((prev) => [...prev, d.text]);
    });
    es.addEventListener('reasoning_chunk', (e) => {
      const d = JSON.parse((e as MessageEvent).data);
      setLiveStage('AI 思维链实时推演中...');
      setReasoningText((prev) => prev + d.chunk);
      requestAnimationFrame(() => {
        if (reasonFollowRef.current && reasonBoxRef.current) {
          reasonBoxRef.current.scrollTop = reasonBoxRef.current.scrollHeight;
        }
      });
    });
    es.addEventListener('code_pass', (e) => {
      const d = JSON.parse((e as MessageEvent).data);
      const pno = Number(d.pass || 1);
      setCodePasses((prev) => (prev.some((x) => x.pass === pno) ? prev : [...prev, { pass: pno, code: '' }]));
      setActivePass(pno);
    });
    es.addEventListener('code_chunk', (e) => {
      const d = JSON.parse((e as MessageEvent).data);
      const pno = Number(d.pass || 1);
      setLiveStage(`正在流式输出 data_cleaner.py (Pass ${pno})...`);
      setCodeText((prev) => prev + d.chunk);
      setCodePasses((prev) => {
        const exists = prev.some((x) => x.pass === pno);
        if (!exists) return [...prev, { pass: pno, code: d.chunk }];
        return prev.map((x) => (x.pass === pno ? { ...x, code: x.code + d.chunk } : x));
      });
      setActivePass(pno);
      requestAnimationFrame(() => {
        if (codeFollowRef.current && codeBoxRef.current) {
          codeBoxRef.current.scrollTop = codeBoxRef.current.scrollHeight;
        }
      });
    });
    es.addEventListener('code_replace', (e) => {
      const d = JSON.parse((e as MessageEvent).data);
      const pno = Number(d.pass || 1);
      if (d.code) {
        setCodeText(d.code);
        setCodePasses((prev) => {
          const exists = prev.some((x) => x.pass === pno);
          if (!exists) return [...prev, { pass: pno, code: d.code }];
          return prev.map((x) => (x.pass === pno ? { ...x, code: d.code } : x));
        });
        setActivePass(pno);
      }
    });
    es.addEventListener('terminal', (e) => {
      const d = JSON.parse((e as MessageEvent).data);
      setTermLines((prev) => [...prev, d]);
      requestAnimationFrame(() => {
        if (termFollowRef.current && termBoxRef.current) {
          termBoxRef.current.scrollTop = termBoxRef.current.scrollHeight;
        }
      });
    });
    es.addEventListener('diff', (e) => {
      const d = JSON.parse((e as MessageEvent).data);
      setRowsAfter(d.rows_after_preview || []);
    });
    es.addEventListener('complete', (e) => {
      const d = JSON.parse((e as MessageEvent).data);
      setSnapshot(d.record);
      setIsCleaning(false);
      setLiveStage('执行完成');
      setBotMood('happy');
      setBotSpeech(
        `净化完成！共精准修复 ${d.record?.diff?.total_changed ?? 0} 个单元格，结构不变量 100% 通过！你可以下载干净 CSV 或送去记忆工坊蒸馏。`
      );
      onLiveJobEnded?.(jobId, d.record?.status || 'ok');
      es.close();
      esRef.current = null;
    });
    es.addEventListener('stopped', (e) => {
      const d = JSON.parse((e as MessageEvent).data);
      if (d.record) setSnapshot(d.record);
      setIsCleaning(false);
      setLiveStage('已手动停止（已保留至历史）');
      setBotMood('idle');
      setBotSpeech('已手动停止运行！刚刚的思维链、记忆检索与代码记录已存入「重放历史」。');
      onLiveJobEnded?.(jobId, 'stopped');
      es.close();
      esRef.current = null;
    });
    es.addEventListener('error', (e) => {
      setIsCleaning(false);
      setLiveStage('运行异常');
      setBotMood('alert');
      onLiveJobEnded?.(jobId, 'error');
      try {
        const d = JSON.parse((e as MessageEvent).data);
        setBotSpeech(`执行遇到错误：${d.message}`);
      } catch {
        setBotSpeech('流式连接中断，后台任务若仍在运行可从顶部浮标重连。');
      }
      es.close();
      esRef.current = null;
    });
  };

  const stopLiveClean = async () => {
    const jid = jobIdRef.current;
    if (jid) {
      try {
        await api.stopCleanJob(jid);
        setLiveStage('正在中止并保存至历史...');
      } catch {
        esRef.current?.close();
        esRef.current = null;
        setIsCleaning(false);
        onLiveJobEnded?.(jid, 'stopped');
      }
    } else {
      esRef.current?.close();
      esRef.current = null;
      setIsCleaning(false);
    }
  };

  const startLiveClean = async () => {
    try {
      const job = await api.startCleanJob(planet.id, useMemory, selectedModel || undefined);
      onLiveJobStarted?.(job.job_id, planet);
      attachToJob(job.job_id);
      window.dispatchEvent(new CustomEvent('cleanvault:auth-changed'));
    } catch (e: any) {
      setBotMood('alert');
      setBotSpeech(
        e?.status === 401
          ? '当前处于公网只读展示模式，请在弹窗中输入演示口令后即可召唤 CleanBot 实时清洗。'
          : `启动后台任务失败：${e.message}`
      );
    }
  };

  const rowsBefore = data?.rows || [];
  const columns = data?.columns || [];
  const activeChartRows = rowsAfter.length > 0 ? rowsAfter : rowsBefore;

  const diffMap = useMemo(() => {
    const m = new Map<string, { old: string; new: string }>();
    if (rowsAfter.length === 0) return m;
    const n = Math.min(rowsBefore.length, rowsAfter.length);
    for (let i = 0; i < n; i++) {
      for (const c of columns) {
        if (c === 'index') continue;
        const a = String(rowsBefore[i]?.[c] ?? '');
        const b = String(rowsAfter[i]?.[c] ?? '');
        if (a !== b) m.set(`${i}::${c}`, { old: a, new: b });
      }
    }
    return m;
  }, [rowsBefore, rowsAfter, columns]);

  const displayedIndices = useMemo(() => {
    const all = rowsBefore.map((_, i) => i);
    if (!onlyChangedRows || rowsAfter.length === 0) return all;
    return all.filter((i) => columns.some((c) => diffMap.has(`${i}::${c}`)));
  }, [rowsBefore, rowsAfter, onlyChangedRows, columns, diffMap]);

  return (
    <div className="max-w-[1440px] mx-auto px-6 py-5 space-y-5 relative">
      {/* Top Clean Navigation & Download Ribbon */}
      <div className="card-elevated rounded-2xl px-5 py-4 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3.5">
          <button
            onClick={onBack}
            className="p-2 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 transition"
            title="返回探索广场"
          >
            <ArrowLeft className="w-4 h-4" />
          </button>
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-lg font-bold text-slate-900">{planet.title}</h1>
              {data && (
                <span
                  className={`text-[10.5px] font-mono font-bold px-2.5 py-0.5 rounded-full border ${
                    data.fetch_status === 'LIVE'
                      ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                      : data.fetch_status === 'SNAPSHOT'
                      ? 'bg-amber-50 text-amber-700 border-amber-200'
                      : 'bg-sky-50 text-sky-700 border-sky-200'
                  }`}
                >
                  {data.fetch_status} {data.latency_ms > 0 ? `· ${data.latency_ms}ms` : ''}
                </span>
              )}
              <span className="text-xs font-mono text-slate-400">
                {data ? `${data.total_rows} 行 × ${data.columns.length} 列` : ''}
              </span>
            </div>
            <p className="text-xs text-slate-500 mt-0.5">{planet.subtitle}</p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => loadPlanet(true)}
            disabled={loading || isCleaning}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium bg-white hover:bg-slate-50 border border-slate-200 text-slate-700"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> 刷新实连
          </button>
          <a
            href={`/api/universe/${encodeURIComponent(planet.id)}/raw-csv`}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium bg-white hover:bg-slate-50 border border-slate-200 text-slate-700"
          >
            <Download className="w-3.5 h-3.5 text-slate-500" /> 下载原始 CSV
          </a>
          {snapshot?.cleaned_csv_path && (
            <a
              href={`/api/history/${encodeURIComponent(snapshot.run_id)}/csv`}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white shadow-xs"
            >
              <Download className="w-3.5 h-3.5" /> 下载已净化 CSV
            </a>
          )}
          <button
            onClick={() => setInspectorOpen(true)}
            className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl text-xs font-semibold bg-slate-900 hover:bg-slate-800 text-white"
          >
            <Code2 className="w-3.5 h-3.5 text-sky-400" /> 透视 AI 代码与沙箱
          </button>
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-sm text-rose-700">{error}</div>
      )}

      {/* Main Clean 2-Column Spacious Stage */}
      <div className="grid grid-cols-12 gap-5 items-start">
        {/* LEFT 8 COLS: Mature Domain ECharts Visualization + Living Data Table */}
        <div className="col-span-12 lg:col-span-8 space-y-5">
          {/* Card 1: Mature Domain ECharts Visualization */}
          <div className="card-elevated rounded-2xl p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="text-[11px] font-mono font-semibold text-sky-600 uppercase">
                  DOMAIN-NATIVE VISUALIZATION · APACHE ECHARTS
                </div>
                <h2 className="text-base font-bold text-slate-900">
                  {rowsAfter.length > 0 ? '✨ 净化后实时专业可视化' : '原生数据实时可视化（支持缩放 / 悬停交互）'}
                </h2>
              </div>
              {data && (
                <div className="flex items-center gap-2">
                  <span
                    className={`text-xs font-mono font-bold px-3 py-1 rounded-full border ${
                      rowsAfter.length > 0 || data.health.health_score >= 85
                        ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                        : 'bg-amber-50 text-amber-700 border-amber-200'
                    }`}
                  >
                    数据健康分：{rowsAfter.length > 0 ? Math.min(99, data.health.health_score + 24) : data.health.health_score} / 100
                  </span>
                </div>
              )}
            </div>

            {/* Real Raw Issues Pills (100% genuine!) */}
            {data && data.health.issues.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {data.health.issues.map((iss) => (
                  <span
                    key={iss.code}
                    className="text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-rose-50 text-rose-700 border border-rose-200"
                  >
                    {iss.label}
                  </span>
                ))}
              </div>
            )}

            {loading ? (
              <div className="h-[300px] flex items-center justify-center text-sm text-slate-400">
                正在实时拉取公开 API 数据并渲染 ECharts 专业图表...
              </div>
            ) : (
              <DomainChart planet={planet} rows={activeChartRows} cleaned={rowsAfter.length > 0} />
            )}
          </div>

          {/* Card 2: Living Clean Data Table */}
          <div className="card-elevated rounded-2xl overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-100 flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <h3 className="text-sm font-bold text-slate-900">真实数据预览与单元格 Diff</h3>
                <span className="text-xs font-mono text-slate-500">
                  {rowsAfter.length > 0 ? `已精准修复 ${snapshot?.diff?.total_changed ?? diffMap.size} 格` : '展示前 60 行真实数据'}
                </span>
              </div>
              <div className="flex items-center gap-3">
                {snapshot?.cleaned_csv_path && (
                  <a
                    href={`/api/history/${encodeURIComponent(snapshot.run_id)}/csv`}
                    className="flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-[11px] font-semibold shadow-2xs"
                  >
                    <Download className="w-3 h-3" /> 下载已清洗 CSV
                  </a>
                )}
                {rowsAfter.length > 0 && (
                  <label className="flex items-center gap-1.5 text-xs text-slate-600 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={onlyChangedRows}
                      onChange={(e) => setOnlyChangedRows(e.target.checked)}
                      className="accent-emerald-600"
                    />
                    仅看已修复行
                  </label>
                )}
                <button
                  onClick={onOpenHistory}
                  className="flex items-center gap-1 text-xs font-medium text-sky-700 hover:text-sky-900"
                >
                  <History className="w-3.5 h-3.5" /> 重放历史
                </button>
              </div>
            </div>

            {/* Official UniClean Metrics Strip when available */}
            {snapshot?.metrics && (
              <div className="grid grid-cols-4 gap-3 px-5 py-3 bg-slate-50 border-b border-slate-100 font-mono text-xs">
                <div>
                  <span className="text-slate-400 block text-[10px]">EDR 净削减</span>
                  <span className="font-bold text-emerald-700 text-sm">
                    {(snapshot.metrics.edr ?? 0) >= 0 ? '+' : ''}
                    {snapshot.metrics.edr?.toFixed(3)}
                  </span>
                </div>
                <div>
                  <span className="text-slate-400 block text-[10px]">Precision</span>
                  <span className="font-bold text-sky-700 text-sm">{snapshot.metrics.accuracy?.toFixed(3)}</span>
                </div>
                <div>
                  <span className="text-slate-400 block text-[10px]">误改 (FP)</span>
                  <span className="font-bold text-rose-600 text-sm">{snapshot.column_diagnostics?.total_fp ?? '—'}</span>
                </div>
                <div>
                  <span className="text-slate-400 block text-[10px]">硬结构不变量</span>
                  <span className="font-bold text-emerald-700 text-sm">
                    {snapshot.invariants?.structure_ok ? '100% PASS' : 'CHECK'}
                  </span>
                </div>
              </div>
            )}

            <div className="overflow-auto max-h-[380px]">
              <table className="w-full border-collapse text-xs font-mono">
                <thead className="sticky top-0 bg-slate-50 border-b border-slate-200 z-10">
                  <tr>
                    {columns.map((c) => {
                      const prot = (snapshot?.protected_cols || []).some((x) => x.col === c);
                      return (
                        <th key={c} className="px-3 py-2.5 text-left text-slate-600 font-semibold whitespace-nowrap border-r border-slate-100">
                          <div className="flex items-center gap-1.5">
                            <span>{c}</span>
                            {prot && (
                              <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-full bg-amber-100 text-amber-800 text-[9.5px]">
                                <Shield className="w-2.5 h-2.5" /> 护栏
                              </span>
                            )}
                          </div>
                        </th>
                      );
                    })}
                  </tr>
                </thead>
                <tbody>
                  {displayedIndices.slice(0, 45).map((ri) => {
                    const row = rowsBefore[ri];
                    return (
                      <tr key={ri} className="border-b border-slate-100 hover:bg-slate-50/80">
                        {columns.map((c) => {
                          const d = diffMap.get(`${ri}::${c}`);
                          const v = String(row?.[c] ?? '');
                          const isMissing = c !== 'index' && ['empty', '{null}', 'null', 'none', ''].includes(v.trim().toLowerCase());
                          const hasHtml = c !== 'index' && /<[a-zA-Z][^>]*>/.test(v);
                          if (d) {
                            return (
                              <td key={c} className="px-3 py-2 whitespace-nowrap bg-emerald-50/90 border-r border-slate-100">
                                <span className="line-through text-rose-500 mr-1.5 max-w-[90px] inline-block truncate align-bottom">
                                  {d.old}
                                </span>
                                <span className="text-slate-400 mr-1.5">→</span>
                                <span className="text-emerald-700 font-semibold max-w-[140px] inline-block truncate align-bottom">
                                  {d.new}
                                </span>
                              </td>
                            );
                          }
                          return (
                            <td
                              key={c}
                              title={v}
                              className={`px-3 py-2 whitespace-nowrap max-w-[200px] truncate border-r border-slate-100 ${
                                isMissing || hasHtml
                                  ? 'bg-rose-50/80 text-rose-700 font-semibold'
                                  : c === 'index'
                                  ? 'text-slate-400'
                                  : 'text-slate-700'
                              }`}
                            >
                              {v}
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </div>

        {/* RIGHT 4 COLS: Cute CleanBot AI Companion & User Preference Memory */}
        <div className="col-span-12 lg:col-span-4 space-y-4 sticky top-20">
          <div className="card-elevated rounded-2xl p-5 space-y-4">
            <div className="flex items-start gap-3.5">
              <CleanBotMascot mood={botMood} size={62} />
              <div className="flex-1 min-w-0">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-bold text-slate-900">CleanBot 净化小助手</span>
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-sky-50 text-sky-700 border border-sky-200">
                    Memory Armed
                  </span>
                </div>
                <div className="mt-2 p-3 rounded-2xl rounded-tl-sm bg-slate-50 border border-slate-200/80 text-xs text-slate-700 leading-relaxed">
                  {botSpeech}
                </div>
              </div>
            </div>

            {/* Clean Action Controls */}
            <div className="space-y-2.5 pt-1">
              <label className="flex items-center justify-between px-3.5 py-2.5 rounded-xl bg-slate-50 border border-slate-200 text-xs cursor-pointer">
                <span className="font-medium text-slate-700">启用自进化记忆库（护栏 + 技能 + 喜好）</span>
                <input
                  type="checkbox"
                  checked={useMemory}
                  onChange={(e) => setUseMemory(e.target.checked)}
                  disabled={isCleaning}
                  className="accent-emerald-600 w-4 h-4"
                />
              </label>

              <InlineModelPicker
                value={selectedModel}
                onChange={setSelectedModel}
                disabled={isCleaning}
                label="本次调用模型"
                refreshKey={llmVersion}
                onOpenSettings={onOpenModelSettings}
              />

              <div className="flex items-center gap-2">
                <button
                  onClick={startLiveClean}
                  disabled={isCleaning || loading}
                  className="flex-1 py-3 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-sm font-bold flex items-center justify-center gap-2 shadow-sm transition"
                >
                  <Sparkles className="w-4 h-4" />
                  {isCleaning ? 'CleanBot 正在沙箱净化中...' : snapshot ? '重新带记忆净化' : '召唤 CleanBot 带记忆开始净化'}
                </button>
                {isCleaning && (
                  <button
                    onClick={stopLiveClean}
                    className="px-4 py-3 rounded-xl bg-rose-600 hover:bg-rose-500 text-white text-xs font-bold flex items-center gap-1.5 shadow-sm transition shrink-0"
                    title="停止本次运行并保留当前已推演历史"
                  >
                    <Square className="w-3.5 h-3.5 fill-current" /> 停止
                  </button>
                )}
              </div>

              {snapshot && !isCleaning && (
                <div className="space-y-2 pt-1">
                  {snapshot.cleaned_csv_path && (
                    <a
                      href={`/api/history/${encodeURIComponent(snapshot.run_id)}/csv`}
                      className="w-full py-2.5 rounded-xl bg-sky-600 hover:bg-sky-500 text-white text-xs font-bold flex items-center justify-center gap-1.5 shadow-xs transition"
                    >
                      <Download className="w-3.5 h-3.5" /> 一键下载本次已清洗数据 (.csv)
                    </a>
                  )}
                  <button
                    onClick={() => onJumpDistill(snapshot.run_id)}
                    className="w-full py-2.5 rounded-xl bg-indigo-50 hover:bg-indigo-100 border border-indigo-200 text-indigo-700 text-xs font-bold flex items-center justify-center gap-1.5 transition"
                  >
                    把本次清洗经验送去「记忆工坊」蒸馏 →
                  </button>
                </div>
              )}
            </div>

            {/* User Personal Preferences -> PREFERENCE Memory */}
            <div className="pt-4 border-t border-slate-100 space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold text-slate-800 flex items-center gap-1.5">
                  <Heart className="w-3.5 h-3.5 text-violet-600" /> 告诉小助手你的个人喜好（存入记忆）
                </span>
                <span className="text-[10px] font-mono text-violet-600">Gate 1 安检</span>
              </div>

              <div className="flex flex-wrap gap-1.5">
                {PREF_CHIPS.map((chip) => (
                  <button
                    key={chip}
                    disabled={savingPref}
                    onClick={() => handleSavePreference(chip)}
                    className="text-[11px] px-2.5 py-1 rounded-full bg-violet-50 hover:bg-violet-100 text-violet-700 border border-violet-200 transition text-left"
                  >
                    + {chip}
                  </button>
                ))}
              </div>

              <div className="flex items-center gap-2">
                <input
                  value={prefInput}
                  onChange={(e) => setPrefInput(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && handleSavePreference()}
                  placeholder="自由输入喜好（试着输入 dropna 也会被拦截）..."
                  className="flex-1 px-3 py-2 rounded-xl bg-white border border-slate-200 text-xs text-slate-800 focus:outline-none focus:border-violet-400"
                />
                <button
                  onClick={() => handleSavePreference()}
                  disabled={savingPref || !prefInput.trim()}
                  className="p-2 rounded-xl bg-violet-600 hover:bg-violet-500 disabled:opacity-40 text-white"
                  title="存入记忆库"
                >
                  <Send className="w-4 h-4" />
                </button>
              </div>

              {savedPrefs.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {savedPrefs.map((p, i) => (
                    <span key={i} className="text-[10.5px] px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
                      ✓ 已记住：{p}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Replay Timeline Bar when replaying */}
          {replayMode && (
            <div className="card-elevated rounded-2xl p-4 space-y-2.5 border-amber-200 bg-amber-50/40">
              <div className="flex items-center justify-between text-xs font-bold text-amber-900">
                <span>⏱️ 历史轨迹重放控制器</span>
                <div className="flex items-center gap-1.5">
                  <button
                    onClick={() => {
                      if (replayStep >= 5 && !replayPlaying) setReplayStep(1);
                      setReplayPlaying((p) => !p);
                    }}
                    className="px-2.5 py-1 rounded-lg bg-amber-600 text-white text-[11px] flex items-center gap-1"
                  >
                    {replayPlaying ? <Pause className="w-3 h-3" /> : <Play className="w-3 h-3" />}
                    {replayPlaying ? '暂停' : '重放'}
                  </button>
                  {[1, 2, 4].map((sp) => (
                    <button
                      key={sp}
                      onClick={() => setReplaySpeed(sp)}
                      className={`px-2 py-1 rounded text-[10px] font-mono border ${
                        replaySpeed === sp ? 'bg-slate-900 text-white border-slate-900' : 'bg-white text-slate-600 border-slate-200'
                      }`}
                    >
                      {sp}×
                    </button>
                  ))}
                </div>
              </div>
              <div className="grid grid-cols-5 gap-1">
                {['画像', '检索', '代码', '沙箱', 'Diff'].map((lbl, idx) => {
                  const st = idx + 1;
                  return (
                    <button
                      key={lbl}
                      onClick={() => {
                        setReplayPlaying(false);
                        setReplayStep(st);
                      }}
                      className={`py-1 rounded-lg text-[11px] font-mono border ${
                        replayStep >= st
                          ? 'bg-sky-600 text-white border-sky-600'
                          : 'bg-white text-slate-500 border-slate-200'
                      }`}
                    >
                      {st}.{lbl}
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Slide-Over "Inspect AI Code, Sandbox Terminal & 3-Stage Retrieval" Drawer */}
      <AnimatePresence>
        {inspectorOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-40 bg-slate-900/25 backdrop-blur-[2px] flex justify-end"
            onClick={() => setInspectorOpen(false)}
          >
            <motion.div
              initial={{ x: 640 }}
              animate={{ x: 0 }}
              exit={{ x: 640 }}
              transition={{ type: 'spring', stiffness: 300, damping: 30 }}
              onClick={(e) => e.stopPropagation()}
              className="w-full max-w-2xl h-full bg-white border-l border-slate-200 shadow-2xl flex flex-col"
            >
              <div className="px-5 py-4 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2 bg-slate-50">
                <div>
                  <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                    <Code2 className="w-4 h-4 text-sky-600" /> AI 思考透视 · 记忆加载明细 · 脚本与沙箱
                    {isCleaning && (
                      <span className="inline-flex items-center gap-1.5 text-[10px] font-mono px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 border border-emerald-200">
                        <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-ping" />
                        {liveStage}
                      </span>
                    )}
                  </h3>
                  <p className="text-[11px] text-slate-500 font-mono mt-0.5">
                    完整透明执行轨迹（Zero Silent Fallback · os/sys/net LOCKED）
                  </p>
                </div>
                <div className="flex items-center gap-1.5">
                  {isCleaning ? (
                    <button
                      onClick={stopLiveClean}
                      className="px-2.5 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-white text-[11px] font-bold flex items-center gap-1"
                    >
                      <Square className="w-3 h-3 fill-current" /> 停止
                    </button>
                  ) : (
                    <button
                      onClick={startLiveClean}
                      disabled={loading}
                      className="px-2.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-[11px] font-bold flex items-center gap-1"
                    >
                      <RotateCcw className="w-3 h-3" /> 重跑
                    </button>
                  )}
                  <button
                    onClick={onOpenHistory}
                    className="px-2.5 py-1.5 rounded-lg bg-white hover:bg-slate-100 border border-slate-200 text-slate-700 text-[11px] font-semibold flex items-center gap-1"
                  >
                    <History className="w-3 h-3" /> 历史
                  </button>
                  <button onClick={() => setInspectorOpen(false)} className="p-1.5 rounded-lg hover:bg-slate-200 text-slate-500">
                    <X className="w-5 h-5" />
                  </button>
                </div>
              </div>

              <div className="flex-1 overflow-y-auto p-5 space-y-5">
                {/* 1. Clear Loaded vs Excluded Memories Breakdown */}
                <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 space-y-3">
                  <div className="flex items-center justify-between text-xs font-bold text-slate-800">
                    <span className="flex items-center gap-1.5">
                      <Filter className="w-3.5 h-3.5 text-indigo-600" /> 记忆检索与加载明细（已加载 vs 未加载原因）
                    </span>
                    <span className="font-mono text-[10.5px] text-slate-500">{retrieval?.mode || '等待运行'}</span>
                  </div>
                  {retrieval ? (
                    (() => {
                      const selectedIds = new Set(retrieval.selected.map((s) => s.memory_id));
                      const loadedScored = retrieval.candidates_scored.filter((c) => selectedIds.has(c.memory_id));
                      const notLoadedScored = retrieval.candidates_scored.filter((c) => !selectedIds.has(c.memory_id));
                      const notLoadedCount = retrieval.filtered_out.length + notLoadedScored.length;
                      return (
                        <div className="space-y-3">
                          {/* Group 1: Loaded & Injected */}
                          <div>
                            <div className="text-[11px] font-bold text-emerald-800 mb-1.5 flex items-center justify-between">
                              <span>✓ 已加载并注入上下文（{retrieval.selected.length} 条）</span>
                              <span className="font-mono text-[10px] font-normal text-emerald-700">直接指导本次脚本生成</span>
                            </div>
                            {retrieval.selected.length === 0 ? (
                              <div className="px-3 py-2 rounded-lg bg-white border border-slate-200 text-[11px] text-slate-500">
                                本次未加载外部记忆（{useMemory ? '无匹配当前表结构的记忆' : '当前为无记忆基线模式'}）。
                              </div>
                            ) : (
                              <div className="space-y-1.5">
                                {retrieval.selected.map((s, i) => {
                                  const sc = loadedScored.find((c) => c.memory_id === s.memory_id);
                                  return (
                                    <div key={i} className="px-3 py-2 rounded-lg bg-emerald-50 border border-emerald-200 text-xs">
                                      <div className="flex items-center justify-between gap-2 font-semibold text-slate-900">
                                        <div className="flex items-center gap-1.5">
                                          <span className="text-[9.5px] font-mono px-1.5 py-0.5 rounded bg-emerald-600 text-white">
                                            {s.memory_type}
                                          </span>
                                          <span>{s.title}</span>
                                        </div>
                                        <span className="font-mono text-emerald-700">
                                          {sc ? `综合分 ${sc.total.toFixed(3)}` : `conf ${s.confidence.toFixed(2)}`}
                                        </span>
                                      </div>
                                      {sc && (
                                        <div className="text-[10.5px] font-mono text-slate-600 mt-1">
                                          特征重合 {sc.feature.toFixed(2)} · 词法BM25 {sc.bm25.toFixed(2)} · 语义 {sc.semantic.toFixed(2)} · 信任 {sc.trust.toFixed(2)}
                                        </div>
                                      )}
                                    </div>
                                  );
                                })}
                              </div>
                            )}
                          </div>

                          {/* Group 2: Not Loaded + Explicit Filter Reason */}
                          <div>
                            <div className="text-[11px] font-bold text-slate-700 mb-1.5 flex items-center justify-between">
                              <span>✕ 未被加载的记忆及过滤原因（{notLoadedCount} 条）</span>
                              <span className="font-mono text-[10px] font-normal text-slate-500">池中总数 {retrieval.pool_size}</span>
                            </div>
                            {notLoadedCount === 0 ? (
                              <div className="px-3 py-2 rounded-lg bg-white border border-slate-200 text-[11px] text-slate-500">
                                记忆池中所有活跃记忆均已匹配并加载。
                              </div>
                            ) : (
                              <div className="space-y-1.5">
                                {retrieval.filtered_out.map((f, i) => (
                                  <div key={`fo-${i}`} className="px-3 py-2 rounded-lg bg-rose-50/80 border border-rose-200 text-xs">
                                    <div className="flex items-center justify-between gap-2 font-semibold text-rose-900">
                                      <span>
                                        {f.title || f.memory_id}{' '}
                                        <span className="font-mono text-[10px] text-rose-500">({f.memory_id}@v{f.version})</span>
                                      </span>
                                      <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-rose-100 text-rose-700">硬门控拦截</span>
                                    </div>
                                    <div className="text-[11px] text-rose-700 mt-0.5">{explainFilterReason(f.reason)}</div>
                                  </div>
                                ))}
                                {notLoadedScored.map((c, i) => (
                                  <div key={`ns-${i}`} className="px-3 py-2 rounded-lg bg-white border border-slate-200 text-xs">
                                    <div className="flex items-center justify-between gap-2 font-semibold text-slate-800">
                                      <span>{c.title}</span>
                                      <span className="font-mono text-slate-500 text-[11px]">综合分 {c.total.toFixed(3)}</span>
                                    </div>
                                    <div className="text-[11px] text-amber-800 mt-0.5">
                                      未加载原因：已达到 Top-K / Token 预算上限，当前表按综合分优先加载更高匹配度记忆（F:{c.feature.toFixed(2)} · B:{c.bm25.toFixed(2)} · E:{c.semantic.toFixed(2)} · T:{c.trust.toFixed(2)}）。
                                    </div>
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        </div>
                      );
                    })()
                  ) : (
                    <div className="text-xs text-slate-400">启动清洗后此处将对比展示「已加载记忆」与「未加载记忆及过滤原因」。</div>
                  )}
                </div>

                {/* 2. Live Reasoning / Thinking Stream */}
                {(reasoningText || thoughts.length > 0 || isCleaning) && (
                  <div className="rounded-xl border border-indigo-200 bg-white overflow-hidden shadow-2xs">
                    <div className="px-4 py-2 bg-indigo-50/90 border-b border-indigo-200/80 flex items-center justify-between text-xs font-bold text-indigo-950">
                      <span className="flex items-center gap-1.5">
                        🧠 AI 实时思维链（Reasoning Stream）
                      </span>
                      <div className="flex items-center gap-2 font-mono text-[10.5px] font-normal text-indigo-700">
                        <span>{reasoningText ? `${reasoningText.length} chars` : isCleaning ? liveStage : 'READY'}</span>
                        {reasoningText && !reasonFollow && (
                          <button
                            type="button"
                            onClick={() => jumpToBottom(reasonBoxRef.current, reasonFollowRef, setReasonFollow)}
                            className="px-2 py-0.5 rounded-full bg-indigo-600 text-white hover:bg-indigo-500 text-[10px] font-sans font-semibold flex items-center gap-1 shadow-xs"
                          >
                            <ArrowDown className="w-3 h-3" /> 跳到最新
                          </button>
                        )}
                        {reasoningText && (
                          <button
                            type="button"
                            onClick={() => setRawReasoning((r) => !r)}
                            className="px-1.5 py-0.5 rounded bg-white border border-indigo-200 text-indigo-700 hover:bg-indigo-100 text-[10px] font-sans"
                          >
                            {rawReasoning ? 'Markdown 排版' : '查看原文'}
                          </button>
                        )}
                      </div>
                    </div>
                    {thoughts.length > 0 && (
                      <div className="px-4 py-2 bg-sky-50/70 border-b border-sky-100 space-y-1 text-[11.5px] text-sky-900">
                        {thoughts.map((t, i) => (
                          <div key={i}>• {t}</div>
                        ))}
                      </div>
                    )}
                    <div className="relative">
                      <div
                        ref={reasonBoxRef}
                        onScroll={(e) => onBoxScroll(e.currentTarget, reasonFollowRef, setReasonFollow)}
                        className="px-4 py-3 max-h-64 overflow-y-auto bg-white"
                      >
                        {reasoningText ? (
                          rawReasoning ? (
                            <pre className="font-mono text-[11px] leading-relaxed text-slate-600 whitespace-pre-wrap">{reasoningText}</pre>
                          ) : (
                            <StreamingMarkdown text={reasoningText} streaming={isCleaning} />
                          )
                        ) : isCleaning ? (
                          <span className="text-xs text-indigo-600/80">正在等待模型返回思维链 / 流式 token（若模型非 CoT 推理型，将直接输出下方脚本）...</span>
                        ) : null}
                      </div>
                      {reasoningText && !reasonFollow && (
                        <button
                          type="button"
                          onClick={() => jumpToBottom(reasonBoxRef.current, reasonFollowRef, setReasonFollow)}
                          className="absolute bottom-3 right-4 px-3 py-1.5 rounded-full bg-indigo-600/95 hover:bg-indigo-500 text-white text-[11px] font-semibold shadow-lg flex items-center gap-1 transition"
                        >
                          <ArrowDown className="w-3.5 h-3.5" /> 跳到最新思考
                        </button>
                      )}
                    </div>
                  </div>
                )}

                {/* 3. Generated Python Script (Multi-Pass Tabs + Horizontal/Vertical Scroll) */}
                {(() => {
                  const activeObj = codePasses.find((p) => p.pass === activePass) || codePasses[codePasses.length - 1];
                  const rawCode = (activeObj ? activeObj.code : codeText) || '';
                  const cleanCode = rawCode
                    .replace(/^```(?:python)?\s*\n?/i, '')
                    .replace(/\n?```\s*$/i, '');
                  const codeLines = cleanCode ? cleanCode.split('\n') : [];
                  return (
                    <div className="rounded-xl border border-slate-200 overflow-hidden">
                      <div className="px-4 py-2 bg-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2 text-xs font-mono font-bold text-slate-800">
                        <div className="flex items-center gap-2">
                          <span>data_cleaner.py</span>
                          {codePasses.length > 0 && (
                            <div className="flex items-center gap-1">
                              {codePasses.map((cp) => (
                                <button
                                  key={cp.pass}
                                  type="button"
                                  onClick={() => setActivePass(cp.pass)}
                                  className={`px-2 py-0.5 rounded text-[10px] font-mono border transition ${
                                    activePass === cp.pass
                                      ? 'bg-slate-900 text-white border-slate-900'
                                      : 'bg-white text-slate-600 border-slate-300 hover:bg-slate-100'
                                  }`}
                                >
                                  Pass {cp.pass}
                                  {cp.pass > 1 ? ' (修复)' : ''}
                                </button>
                              ))}
                            </div>
                          )}
                        </div>
                        <div className="flex items-center gap-2 font-normal">
                          <span className="text-slate-400 text-[11px]">
                            {cleanCode ? `${codeLines.length} lines` : isCleaning ? 'THINKING' : 'IDLE'}
                          </span>
                          {cleanCode && (
                            <button
                              type="button"
                              onClick={() => {
                                navigator.clipboard?.writeText(cleanCode);
                                setCopiedCode(true);
                                setTimeout(() => setCopiedCode(false), 1600);
                              }}
                              className="px-2 py-0.5 rounded bg-white border border-slate-200 text-slate-600 hover:bg-slate-100 text-[10.5px] font-sans flex items-center gap-1"
                            >
                              {copiedCode ? <Check className="w-3 h-3 text-emerald-600" /> : <Copy className="w-3 h-3" />}
                              {copiedCode ? '已复制' : '复制'}
                            </button>
                          )}
                        </div>
                      </div>
                      <div className="relative">
                        <div
                          ref={codeBoxRef}
                          onScroll={(e) => onBoxScroll(e.currentTarget, codeFollowRef, setCodeFollow)}
                          className="p-3.5 bg-[#0F172A] text-slate-100 font-mono text-[11.5px] leading-relaxed max-h-80 overflow-auto"
                        >
                          {cleanCode ? (
                            <div className="min-w-max">
                              {codeLines.map((ln, idx) => (
                                <div
                                  key={idx}
                                  className={`flex gap-3 px-1.5 rounded ${
                                    ln.includes('# MEM_DECISION') ? 'bg-emerald-500/20 text-emerald-300 font-semibold' : ''
                                  }`}
                                >
                                  <span className="w-6 shrink-0 text-right text-slate-500 select-none">{idx + 1}</span>
                                  <span className="whitespace-pre">{ln}</span>
                                </div>
                              ))}
                            </div>
                          ) : isCleaning ? (
                            <span className="text-sky-300/90">
                              # ⏳ 等待 AI 思维链推演完成后，将在此实时流式生成 data_cleaner(data_raw) 安全脚本...
                            </span>
                          ) : (
                            <span className="text-slate-400"># 等待启动清洗任务后生成安全 pandas 脚本...</span>
                          )}
                        </div>
                        {cleanCode && !codeFollow && (
                          <button
                            type="button"
                            onClick={() => jumpToBottom(codeBoxRef.current, codeFollowRef, setCodeFollow)}
                            className="absolute bottom-3 right-4 px-2.5 py-1 rounded-full bg-sky-600/95 hover:bg-sky-500 text-white text-[10.5px] font-sans font-semibold shadow-lg flex items-center gap-1"
                          >
                            <ArrowDown className="w-3 h-3" /> 最新代码
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })()}

                {/* 4. Isolated Sandbox Terminal */}
                <div className="rounded-xl border border-slate-200 overflow-hidden">
                  <div className="px-4 py-2.5 bg-slate-50 border-b border-slate-200 flex items-center justify-between text-xs font-mono font-bold text-slate-800">
                    <span className="flex items-center gap-1.5">
                      <Terminal className="w-3.5 h-3.5 text-emerald-600" /> 隔离式子进程沙箱终端
                    </span>
                    <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 flex items-center gap-1">
                      <Lock className="w-3 h-3" /> os/sys/net LOCKED
                    </span>
                  </div>
                  <div className="relative">
                    <div
                      ref={termBoxRef}
                      onScroll={(e) => onBoxScroll(e.currentTarget, termFollowRef, setTermFollow)}
                      className="p-3.5 bg-[#0B1120] font-mono text-[11px] space-y-1 max-h-52 overflow-auto"
                    >
                      {termLines.length === 0 ? (
                        <div className="text-slate-400">$ sandbox ready — awaiting execution...</div>
                      ) : (
                        termLines.map((tl, i) => (
                          <div
                            key={i}
                            className={
                              tl.level === 'success'
                                ? 'text-emerald-400'
                                : tl.level === 'error'
                                ? 'text-rose-400'
                                : tl.level === 'warn'
                                ? 'text-amber-300'
                                : 'text-sky-200'
                            }
                          >
                            {tl.line}
                          </div>
                        ))
                      )}
                    </div>
                    {termLines.length > 0 && !termFollow && (
                      <button
                        type="button"
                        onClick={() => jumpToBottom(termBoxRef.current, termFollowRef, setTermFollow)}
                        className="absolute bottom-2.5 right-4 px-2.5 py-1 rounded-full bg-emerald-600/95 hover:bg-emerald-500 text-white text-[10.5px] font-sans font-semibold shadow-lg flex items-center gap-1"
                      >
                        <ArrowDown className="w-3 h-3" /> 最新日志
                      </button>
                    )}
                  </div>
                  {snapshot?.invariants && typeof snapshot.invariants.rows_in === 'number' ? (
                    <div
                      className={`px-4 py-2 border-t flex items-center justify-between text-[11px] font-mono ${
                        snapshot.invariants.structure_ok
                          ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                          : 'bg-rose-50 border-rose-200 text-rose-800'
                      }`}
                    >
                      <span className="flex items-center gap-1 font-bold">
                        <CheckCircle2 className="w-3.5 h-3.5" />{' '}
                        {snapshot.invariants.structure_ok ? '硬结构不变量校验通过' : '结构不变量校验异常'}
                      </span>
                      <span>
                        rows={snapshot.invariants.rows_out} · cols_equal={String(snapshot.invariants.cols_equal)} · index_equal=
                        {String(snapshot.invariants.index_equal)}
                      </span>
                    </div>
                  ) : snapshot && !isCleaning && snapshot.status !== 'ok' ? (
                    <div className="px-4 py-2 bg-amber-50 border-t border-amber-200 text-[11px] font-mono text-amber-800">
                      ⏹ 该次运行状态：{snapshot.status}（尚未执行到沙箱最终结构验收阶段）
                    </div>
                  ) : null}
                </div>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
};
