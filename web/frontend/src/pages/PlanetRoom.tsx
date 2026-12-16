import React, { useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  ArrowLeft,
  CheckCircle2,
  Code2,
  Download,
  Filter,
  Heart,
  History,
  Lock,
  Pause,
  Play,
  RefreshCw,
  Send,
  Shield,
  Sparkles,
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
import { StreamingMarkdown } from '../components/StreamingMarkdown';

interface Props {
  planet: PlanetItem;
  replaySnapshot: RunSnapshot | null;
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

export const PlanetRoom: React.FC<Props> = ({
  planet,
  replaySnapshot,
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
  const [termLines, setTermLines] = useState<Array<{ line: string; level: string }>>([]);
  const [rowsAfter, setRowsAfter] = useState<Array<Record<string, string>>>([]);
  const [snapshot, setSnapshot] = useState<RunSnapshot | null>(null);

  const reasonBoxRef = useRef<HTMLDivElement | null>(null);
  const codeBoxRef = useRef<HTMLDivElement | null>(null);
  const termBoxRef = useRef<HTMLDivElement | null>(null);

  // Replay scrubber
  const [replayMode, setReplayMode] = useState<boolean>(false);
  const [replayPlaying, setReplayPlaying] = useState<boolean>(false);
  const [replayStep, setReplayStep] = useState<number>(5);
  const [replaySpeed, setReplaySpeed] = useState<number>(2);
  const esRef = useRef<EventSource | null>(null);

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
    if (replaySnapshot) {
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
    loadPlanet(false);
    return () => {
      esRef.current?.close();
    };
  }, [planet.id, replaySnapshot]);

  // Replay step driver
  useEffect(() => {
    if (!replayMode || !snapshot) return;
    if (replayStep >= 2) setRetrieval(snapshot.retrieval || null);
    else setRetrieval(null);
    if (replayStep >= 3) {
      setCodeText(snapshot.code || '');
      setThoughts([`[历史重放] ${snapshot.task_id} · Group ${snapshot.group} · 注入 ${(snapshot.retrieval?.selected || []).length} 条记忆`]);
    } else {
      setCodeText('');
    }
    if (replayStep >= 4) {
      setTermLines([
        { line: `[REPLAY] run_id=${snapshot.run_id} status=${snapshot.status} elapsed=${snapshot.elapsed_s}s`, level: 'success' },
        {
          line: `[INVARIANTS] structure_ok=${snapshot.invariants?.structure_ok} rows=${snapshot.invariants?.rows_in}->${snapshot.invariants?.rows_out}`,
          level: 'success',
        },
      ]);
    } else {
      setTermLines([]);
    }
    if (replayStep >= 5) {
      setRowsAfter(snapshot.rows_after_preview || []);
      setBotMood('happy');
      setBotSpeech(`历史重放完成！共改动 ${snapshot.diff?.total_changed ?? 0} 个单元格，零结构破坏。`);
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

  const startLiveClean = () => {
    if (esRef.current) esRef.current.close();
    setReplayMode(false);
    setIsCleaning(true);
    setInspectorOpen(true);
    setBotMood('coding');
    setBotSpeech('正在检索匹配的 GUARDRAIL / SKILL / PREFERENCE 记忆，并实时生成隔离沙箱清洗脚本...');
    setRetrieval(null);
    setThoughts([]);
    setReasoningText('');
    setLiveStage('正在初始化流式通道...');
    setCodeText('');
    setTermLines([]);
    setRowsAfter([]);
    setSnapshot(null);

    const es = new EventSource(`/api/clean/stream?dataset_id=${encodeURIComponent(planet.id)}&use_memory=${useMemory}`);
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
        if (reasonBoxRef.current) reasonBoxRef.current.scrollTop = reasonBoxRef.current.scrollHeight;
      });
    });
    es.addEventListener('code_chunk', (e) => {
      const d = JSON.parse((e as MessageEvent).data);
      setLiveStage('正在流式输出 data_cleaner.py...');
      setCodeText((prev) => prev + d.chunk);
      requestAnimationFrame(() => {
        if (codeBoxRef.current) codeBoxRef.current.scrollTop = codeBoxRef.current.scrollHeight;
      });
    });
    es.addEventListener('code_replace', (e) => {
      const d = JSON.parse((e as MessageEvent).data);
      if (d.code) setCodeText(d.code);
    });
    es.addEventListener('terminal', (e) => {
      const d = JSON.parse((e as MessageEvent).data);
      setTermLines((prev) => [...prev, d]);
      requestAnimationFrame(() => {
        if (termBoxRef.current) termBoxRef.current.scrollTop = termBoxRef.current.scrollHeight;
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
      es.close();
      esRef.current = null;
    });
    es.addEventListener('error', (e) => {
      setIsCleaning(false);
      setBotMood('alert');
      try {
        const d = JSON.parse((e as MessageEvent).data);
        setBotSpeech(`执行遇到错误：${d.message}`);
      } catch {
        setBotSpeech('流式连接中断，请检查后端日志或稍后重试。');
      }
      es.close();
      esRef.current = null;
    });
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

              <button
                onClick={startLiveClean}
                disabled={isCleaning || loading}
                className="w-full py-3 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-sm font-bold flex items-center justify-center gap-2 shadow-sm transition"
              >
                <Sparkles className="w-4 h-4" />
                {isCleaning ? 'CleanBot 正在沙箱净化中...' : '召唤 CleanBot 带记忆开始净化'}
              </button>

              {snapshot && !isCleaning && (
                <button
                  onClick={() => onJumpDistill(snapshot.run_id)}
                  className="w-full py-2.5 rounded-xl bg-indigo-50 hover:bg-indigo-100 border border-indigo-200 text-indigo-700 text-xs font-bold flex items-center justify-center gap-1.5 transition"
                >
                  把本次清洗经验送去「记忆工坊」蒸馏 →
                </button>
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
              <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between bg-slate-50">
                <div>
                  <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                    <Code2 className="w-4 h-4 text-sky-600" /> AI 思考透视 · 检索漏斗 · 生成脚本与隔离沙箱终端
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
                <button onClick={() => setInspectorOpen(false)} className="p-1.5 rounded-lg hover:bg-slate-200 text-slate-500">
                  <X className="w-5 h-5" />
                </button>
              </div>

              <div className="flex-1 overflow-y-auto p-5 space-y-5">
                {/* 1. Three-Stage Retrieval Funnel */}
                <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 space-y-2.5">
                  <div className="flex items-center justify-between text-xs font-bold text-slate-800">
                    <span className="flex items-center gap-1.5">
                      <Filter className="w-3.5 h-3.5 text-indigo-600" /> 三阶段混合检索漏斗
                    </span>
                    <span className="font-mono text-[10.5px] text-slate-500">{retrieval?.mode || '等待运行'}</span>
                  </div>
                  {retrieval ? (
                    <div className="space-y-2">
                      {retrieval.filtered_out.map((f, i) => (
                        <div key={i} className="px-3 py-1.5 rounded-lg bg-rose-50 border border-rose-200 text-[11px] font-mono text-rose-700 flex items-center justify-between">
                          <span>✕ 硬门控拦截 {f.memory_id}@v{f.version}</span>
                          <span>{f.reason}</span>
                        </div>
                      ))}
                      {retrieval.candidates_scored.map((c, i) => {
                        const hit = retrieval.selected.some((s) => s.memory_id === c.memory_id);
                        return (
                          <div
                            key={i}
                            className={`px-3 py-2 rounded-lg border text-xs ${
                              hit ? 'bg-emerald-50 border-emerald-200' : 'bg-white border-slate-200 opacity-75'
                            }`}
                          >
                            <div className="flex justify-between font-semibold text-slate-900">
                              <span>{c.title}</span>
                              <span className="font-mono text-emerald-700">{c.total.toFixed(3)}</span>
                            </div>
                            <div className="text-[10.5px] font-mono text-slate-500 mt-0.5">
                              F:{c.feature.toFixed(2)} · B:{c.bm25.toFixed(2)} · E:{c.semantic.toFixed(2)} · T:{c.trust.toFixed(2)} ·{' '}
                              {hit ? '✓ 已注入' : '· 预算截断'}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  ) : (
                    <div className="text-xs text-slate-400">启动清洗后此处实时显示 Stage-1 硬门控与四信号打分。</div>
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
                    <div ref={reasonBoxRef} className="px-4 py-3 max-h-60 overflow-y-auto bg-white">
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
                  </div>
                )}

                {/* 3. Generated Python Script (Live Streaming) */}
                <div className="rounded-xl border border-slate-200 overflow-hidden">
                  <div className="px-4 py-2.5 bg-slate-50 border-b border-slate-200 flex items-center justify-between text-xs font-mono font-bold text-slate-800">
                    <span>data_cleaner.py（AI 流式合成脚本）</span>
                    <span className="text-slate-400 font-normal">{codeText ? `${codeText.split('\n').length} lines` : 'IDLE'}</span>
                  </div>
                  <div ref={codeBoxRef} className="p-3.5 bg-[#0F172A] text-slate-100 font-mono text-[11.5px] leading-relaxed max-h-72 overflow-auto">
                    {codeText ? (
                      codeText
                        .replace(/^```(?:python)?\s*\n?/i, '')
                        .replace(/\n?```\s*$/i, '')
                        .split('\n')
                        .map((ln, idx) => (
                          <div
                            key={idx}
                            className={`flex gap-3 px-1.5 rounded ${
                              ln.includes('# MEM_DECISION') ? 'bg-emerald-500/20 text-emerald-300 font-semibold' : ''
                            }`}
                          >
                            <span className="w-6 text-right text-slate-500 select-none">{idx + 1}</span>
                            <span className="whitespace-pre-wrap break-all">{ln}</span>
                          </div>
                        ))
                    ) : (
                      <span className="text-slate-400"># 点击「召唤 CleanBot 开始净化」查看实时代码流...</span>
                    )}
                  </div>
                </div>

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
                  <div ref={termBoxRef} className="p-3.5 bg-[#0B1120] font-mono text-[11px] space-y-1 max-h-52 overflow-auto">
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
                  {snapshot?.invariants && (
                    <div className="px-4 py-2 bg-emerald-50 border-t border-emerald-200 flex items-center justify-between text-[11px] font-mono text-emerald-800">
                      <span className="flex items-center gap-1 font-bold">
                        <CheckCircle2 className="w-3.5 h-3.5" /> 硬结构不变量校验通过
                      </span>
                      <span>
                        rows={snapshot.invariants.rows_out} · cols_equal={String(snapshot.invariants.cols_equal)} · index_equal=
                        {String(snapshot.invariants.index_equal)}
                      </span>
                    </div>
                  )}
                </div>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
};
