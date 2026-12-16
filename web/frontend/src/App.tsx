import React, { useEffect, useState } from 'react';
import { BarChart3, CheckCircle2, Compass, History, Loader2, RotateCcw, Settings2, ShieldAlert, Sparkles } from 'lucide-react';
import { api } from './lib/api';
import { getTaskZhLabel } from './lib/taskLabels';
import type { PlanetItem, RunSnapshot, SecurityAlertPayload } from './lib/types';
import { HistoryDrawer } from './components/HistoryDrawer';
import { ModelSettingsModal } from './components/ModelSettingsModal';
import { SecurityAlertModal } from './components/SecurityAlertModal';
import { ExplorePlaza } from './pages/ExplorePlaza';
import { PlanetRoom } from './pages/PlanetRoom';
import { MemoryStudio } from './pages/MemoryStudio';
import { SecurityArena } from './pages/SecurityArena';
import { ExperimentDashboard } from './pages/ExperimentDashboard';

type TabId = 'explore' | 'memory' | 'security' | 'report';

const NAV_TABS: Array<{ id: TabId; label: string; icon: React.FC<{ className?: string }> }> = [
  { id: 'explore', label: '探索广场', icon: Compass },
  { id: 'memory', label: '记忆工坊', icon: Sparkles },
  { id: 'security', label: '安全红队测试', icon: ShieldAlert },
  { id: 'report', label: '学术实验报告', icon: BarChart3 },
];

export default function App() {
  const [activeTab, setActiveTab] = useState<TabId>('explore');
  const [activePlanet, setActivePlanet] = useState<PlanetItem | null>(null);
  const [replaySnapshot, setReplaySnapshot] = useState<RunSnapshot | null>(null);
  const [distillRunId, setDistillRunId] = useState<string | null>(null);
  const [historyOpen, setHistoryOpen] = useState<boolean>(false);
  const [settingsOpen, setSettingsOpen] = useState<boolean>(false);
  const [securityAlert, setSecurityAlert] = useState<SecurityAlertPayload | null>(null);
  const [resetting, setResetting] = useState<boolean>(false);
  const [memoryKey, setMemoryKey] = useState<number>(0);
  const [llmVersion, setLlmVersion] = useState<number>(0);

  // Detached background live-cleaning job state (survives tab switches & history browsing!)
  const [bgJob, setBgJob] = useState<{ jobId: string; planet: PlanetItem; status: string } | null>(null);

  useEffect(() => {
    if (!bgJob || bgJob.status !== 'running') return;
    const iv = window.setInterval(() => {
      api
        .listCleanJobs()
        .then((res) => {
          const found = (res.jobs || []).find((j) => j.job_id === bgJob.jobId);
          if (found && found.finished) {
            setBgJob((prev) => (prev && prev.jobId === found.job_id ? { ...prev, status: found.status } : prev));
          }
        })
        .catch(() => {});
    }, 2500);
    return () => window.clearInterval(iv);
  }, [bgJob?.jobId, bgJob?.status]);

  const handleSelectHistory = async (runId: string) => {
    try {
      const detail = await api.getHistoryDetail(runId);
      setReplaySnapshot(detail);
      setActivePlanet({
        id: detail.task_id,
        kind: detail.source === 'web_live' ? 'public_api' : 'benchmark',
        constellation: 'benchmark',
        constellation_label: '历史轨迹重放',
        title: `${detail.task_id}（历史重放 · Group ${detail.group}）`,
        subtitle: `Run ID: ${detail.run_id}`,
        provider: detail.source,
        chart_type: 'benchmark_bar',
        accent: 'sky',
        orbit: { ring: 1, angle: 0 },
        raw_traps: [],
        shared_memory_tags: [],
      });
      setHistoryOpen(false);
      setActiveTab('explore');
    } catch (e: any) {
      alert(`载入历史轨迹失败：${e.message}`);
    }
  };

  const handleResetBaseline = async () => {
    if (!window.confirm('确认将演示沙盒记忆库重置回纯净 v2 基准状态（4 条 ACTIVE 记忆）？原始实验归档文件不受影响。')) {
      return;
    }
    setResetting(true);
    try {
      await api.resetWorkspace();
      setMemoryKey((k) => k + 1);
      alert('已重置为纯净 v2 基准记忆库！');
    } catch (e: any) {
      alert(`重置失败：${e.message}`);
    } finally {
      setResetting(false);
    }
  };

  const isViewingLiveBgJob =
    !!bgJob && activeTab === 'explore' && activePlanet?.id === bgJob.planet.id && replaySnapshot === null;

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A] flex flex-col">
      {/* Crisp Apple/Notion Light Top Navigation Bar */}
      <header className="h-15 px-6 bg-white/90 backdrop-blur-md border-b border-slate-200/90 flex items-center justify-between gap-4 sticky top-0 z-30">
        {/* Brand */}
        <button
          onClick={() => {
            setActivePlanet(null);
            setReplaySnapshot(null);
            setActiveTab('explore');
          }}
          className="flex items-center gap-2.5 text-left shrink-0"
        >
          <div className="w-8 h-8 rounded-xl bg-slate-900 text-white flex items-center justify-center shadow-xs">
            <Sparkles className="w-4 h-4 text-sky-300" />
          </div>
          <div>
            <div className="text-sm font-extrabold tracking-tight text-slate-900 flex items-center gap-2">
              CleanVault DataVerse
              <span className="text-[10px] font-mono font-semibold px-2 py-0.5 rounded-full bg-sky-50 text-sky-700 border border-sky-200">
                v2 CEGAR
              </span>
            </div>
            <div className="text-[10.5px] text-slate-400 hidden sm:block">
              全网公开数据探索 × 记忆自进化 AI 净化平台
            </div>
          </div>
        </button>

        {/* Clean 4-Tab Nav */}
        <nav className="flex items-center gap-1 bg-slate-100/90 p-1 rounded-xl border border-slate-200/80">
          {NAV_TABS.map((t) => {
            const Icon = t.icon;
            const active = activeTab === t.id;
            const isSec = t.id === 'security';
            return (
              <button
                key={t.id}
                onClick={() => {
                  if (t.id === 'explore') {
                    setActivePlanet(null);
                    setReplaySnapshot(null);
                  }
                  setActiveTab(t.id);
                }}
                className={`flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition whitespace-nowrap ${
                  active
                    ? isSec
                      ? 'bg-rose-600 text-white shadow-xs'
                      : 'bg-white text-slate-900 shadow-xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <Icon className={`w-3.5 h-3.5 ${isSec && !active ? 'text-rose-500' : ''}`} />
                {t.label}
              </button>
            );
          })}
        </nav>

        {/* Right Controls */}
        <div className="flex items-center gap-2 shrink-0">
          {bgJob && !isViewingLiveBgJob && (
            <button
              onClick={() => {
                setReplaySnapshot(null);
                setActivePlanet(bgJob.planet);
                setActiveTab('explore');
              }}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold border transition shadow-2xs ${
                bgJob.status === 'running'
                  ? 'bg-emerald-50 border-emerald-300 text-emerald-800 hover:bg-emerald-100'
                  : 'bg-sky-50 border-sky-300 text-sky-800 hover:bg-sky-100'
              }`}
              title="后台清洗任务不中断，点击立刻切回实时推演界面"
            >
              {bgJob.status === 'running' ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin text-emerald-600" />
              ) : (
                <CheckCircle2 className="w-3.5 h-3.5 text-sky-600" />
              )}
              <span>
                {bgJob.status === 'running'
                  ? `后台净化中 (${getTaskZhLabel(bgJob.planet.id)})`
                  : `后台净化已完成 (${getTaskZhLabel(bgJob.planet.id)})`}
              </span>
            </button>
          )}
          <button
            onClick={() => setSettingsOpen(true)}
            title="热切换模型 API / FreeLLMAPI 本地聚合网关"
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-white hover:bg-slate-50 border border-slate-200 text-slate-700 transition"
          >
            <Settings2 className="w-3.5 h-3.5 text-indigo-600" />
            <span className="hidden md:inline">模型端点</span>
          </button>
          <button
            onClick={() => setHistoryOpen(true)}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-white hover:bg-slate-50 border border-slate-200 text-slate-700 transition"
          >
            <History className="w-3.5 h-3.5 text-sky-600" /> 重放历史
          </button>
          <button
            onClick={handleResetBaseline}
            disabled={resetting}
            title="将演示记忆库重置回纯净 v2 基准状态"
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-white hover:bg-amber-50 border border-slate-200 hover:border-amber-300 text-slate-600 hover:text-amber-800 transition"
          >
            <RotateCcw className={`w-3.5 h-3.5 ${resetting ? 'animate-spin' : ''}`} />
            <span className="hidden lg:inline">重置 v2 基准库</span>
          </button>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1">
        {activeTab === 'explore' && !activePlanet && (
          <ExplorePlaza
            onEnterPlanet={(p) => {
              setReplaySnapshot(null);
              setActivePlanet(p);
            }}
          />
        )}
        {activeTab === 'explore' && activePlanet && (
          <PlanetRoom
            planet={activePlanet}
            replaySnapshot={replaySnapshot}
            activeLiveJobId={bgJob && bgJob.planet.id === activePlanet.id ? bgJob.jobId : null}
            llmVersion={llmVersion}
            onOpenModelSettings={() => setSettingsOpen(true)}
            onLiveJobStarted={(jobId, pl) => setBgJob({ jobId, planet: pl, status: 'running' })}
            onLiveJobEnded={(jobId, status) =>
              setBgJob((prev) => (prev && prev.jobId === jobId ? { ...prev, status } : prev))
            }
            onBack={() => {
              setActivePlanet(null);
              setReplaySnapshot(null);
            }}
            onOpenHistory={() => setHistoryOpen(true)}
            onJumpDistill={(rid) => {
              setDistillRunId(rid);
              setActiveTab('memory');
            }}
            onSecurityAlert={setSecurityAlert}
          />
        )}
        {activeTab === 'memory' && (
          <MemoryStudio
            key={memoryKey}
            initialDistillRunId={distillRunId}
            llmVersion={llmVersion}
            onOpenModelSettings={() => setSettingsOpen(true)}
            onSecurityAlert={setSecurityAlert}
          />
        )}
        {activeTab === 'security' && <SecurityArena onTriggerAlert={setSecurityAlert} />}
        {activeTab === 'report' && <ExperimentDashboard />}
      </main>

      <HistoryDrawer open={historyOpen} onClose={() => setHistoryOpen(false)} onSelectRun={handleSelectHistory} />
      <ModelSettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onSaved={() => setLlmVersion((v) => v + 1)}
      />
      <SecurityAlertModal alert={securityAlert} onClose={() => setSecurityAlert(null)} />
    </div>
  );
}
