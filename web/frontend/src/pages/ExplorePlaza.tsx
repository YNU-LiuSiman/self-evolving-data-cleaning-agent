import React, { useEffect, useMemo, useState } from 'react';
import {
  Compass,
  LayoutGrid,
  Link2,
  Plus,
  Search,
  Shuffle,
  Sparkles,
  Upload,
  X,
} from 'lucide-react';
import { api } from '../lib/api';
import type { ConstellationMeta, PlanetItem } from '../lib/types';
import { CleanBotMascot } from '../components/CleanBotMascot';
import { CelestialUniverse } from '../components/CelestialUniverse';

interface Props {
  onEnterPlanet: (planet: PlanetItem) => void;
}

const ACCENT_MAP: Record<
  string,
  { bg: string; border: string; text: string; dot: string; soft: string; ring: string }
> = {
  amber: {
    bg: 'bg-amber-50',
    border: 'border-amber-200 hover:border-amber-400',
    text: 'text-amber-700',
    dot: 'bg-amber-500',
    soft: 'bg-amber-100/70 text-amber-800',
    ring: '#F59E0B',
  },
  sky: {
    bg: 'bg-sky-50',
    border: 'border-sky-200 hover:border-sky-400',
    text: 'text-sky-700',
    dot: 'bg-sky-500',
    soft: 'bg-sky-100/70 text-sky-800',
    ring: '#0284C7',
  },
  indigo: {
    bg: 'bg-indigo-50',
    border: 'border-indigo-200 hover:border-indigo-400',
    text: 'text-indigo-700',
    dot: 'bg-indigo-500',
    soft: 'bg-indigo-100/70 text-indigo-800',
    ring: '#4F46E5',
  },
  violet: {
    bg: 'bg-violet-50',
    border: 'border-violet-200 hover:border-violet-400',
    text: 'text-violet-700',
    dot: 'bg-violet-500',
    soft: 'bg-violet-100/70 text-violet-800',
    ring: '#7C3AED',
  },
  emerald: {
    bg: 'bg-emerald-50',
    border: 'border-emerald-200 hover:border-emerald-400',
    text: 'text-emerald-700',
    dot: 'bg-emerald-500',
    soft: 'bg-emerald-100/70 text-emerald-800',
    ring: '#059669',
  },
  rose: {
    bg: 'bg-rose-50',
    border: 'border-rose-200 hover:border-rose-400',
    text: 'text-rose-700',
    dot: 'bg-rose-500',
    soft: 'bg-rose-100/70 text-rose-800',
    ring: '#E11D48',
  },
};

export const ExplorePlaza: React.FC<Props> = ({ onEnterPlanet }) => {
  const [mode, setMode] = useState<'universe' | 'gallery'>('universe');
  const [constellations, setConstellations] = useState<ConstellationMeta[]>([]);
  const [planets, setPlanets] = useState<PlanetItem[]>([]);
  const [activeConstellation, setActiveConstellation] = useState<string>('all');
  const [search, setSearch] = useState<string>('');

  // Custom URL / CSV Portal Modal
  const [showPortal, setShowPortal] = useState<boolean>(false);
  const [portalTab, setPortalTab] = useState<'url' | 'csv'>('url');
  const [customUrl, setCustomUrl] = useState<string>('');
  const [customTitle, setCustomTitle] = useState<string>('');
  const [csvFile, setCsvFile] = useState<File | null>(null);
  const [fdText, setFdText] = useState<string>('');
  const [submitting, setSubmitting] = useState<boolean>(false);

  const loadUniverse = async () => {
    const res = await api.listUniverse();
    setConstellations(res.constellations || []);
    setPlanets(res.planets || []);
  };

  useEffect(() => {
    loadUniverse().catch(console.error);
  }, []);

  const filteredPlanets = useMemo(() => {
    return planets.filter((p) => {
      if (activeConstellation !== 'all' && p.constellation !== activeConstellation) return false;
      if (search.trim()) {
        const q = search.toLowerCase();
        return (
          p.title.toLowerCase().includes(q) ||
          p.subtitle.toLowerCase().includes(q) ||
          p.provider.toLowerCase().includes(q) ||
          p.constellation_label.toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [planets, activeConstellation, search]);

  const filteredIdSet = useMemo(() => new Set(filteredPlanets.map((p) => p.id)), [filteredPlanets]);

  const warpRandom = () => {
    const pool = filteredPlanets.length > 0 ? filteredPlanets : planets;
    if (pool.length === 0) return;
    const pick = pool[Math.floor(Math.random() * pool.length)];
    onEnterPlanet(pick);
  };

  const handleCustomSubmit = async () => {
    setSubmitting(true);
    try {
      if (portalTab === 'url') {
        const meta = await api.fetchCustomUrl(customUrl.trim(), customTitle.trim());
        await loadUniverse();
        setShowPortal(false);
        setCustomUrl('');
        setCustomTitle('');
        onEnterPlanet({
          id: meta.id,
          kind: 'uploaded',
          constellation: 'benchmark',
          constellation_label: '自定义 API',
          title: meta.title,
          subtitle: meta.description,
          provider: 'Custom Public API',
          chart_type: 'benchmark_bar',
          accent: 'rose',
          orbit: { ring: 1, angle: 0 },
          raw_traps: ['自定义公开 JSON'],
          shared_memory_tags: ['missing_null'],
        });
      } else if (csvFile) {
        const meta = await api.uploadDataset(csvFile, fdText, null);
        await loadUniverse();
        setShowPortal(false);
        setCsvFile(null);
        setFdText('');
        onEnterPlanet({
          id: meta.id,
          kind: 'uploaded',
          constellation: 'benchmark',
          constellation_label: '本地上传 CSV',
          title: meta.title,
          subtitle: meta.description,
          provider: 'User CSV',
          chart_type: 'benchmark_bar',
          accent: 'rose',
          orbit: { ring: 1, angle: 0 },
          raw_traps: ['用户本地 CSV'],
          shared_memory_tags: ['missing_null'],
        });
      }
    } catch (e: any) {
      alert(`接入失败：${e.message}`);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="max-w-[1440px] mx-auto px-6 py-6 space-y-6">
      {/* Editorial Hero Header */}
      <div className="card-elevated rounded-2xl p-6 flex flex-wrap items-center justify-between gap-6">
        <div className="flex items-center gap-4">
          <CleanBotMascot mood="idle" size={64} />
          <div>
            <div className="flex items-center gap-2">
              <span className="text-[11px] font-mono font-semibold px-2.5 py-0.5 rounded-full bg-sky-50 text-sky-700 border border-sky-200">
                {planets.length} 颗真实数据源 · 100% 真实原生数据零造假
              </span>
              <span className="text-[11px] font-mono text-slate-400">Powered by public-apis &amp; UniClean</span>
            </div>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900 mt-1">
              探索全网公开数据，带上会自进化的 AI 净化助手
            </h1>
            <p className="text-sm text-slate-500 mt-0.5">
              任意点进一颗星球查看领域原生可视化与真实数据健康度，一键下载原始数据或召唤 CleanBot 带记忆清洗。
            </p>
          </div>
        </div>

        {/* Mode Switcher + Warp + Custom Portal */}
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="inline-flex rounded-xl bg-slate-100 p-1 border border-slate-200">
            <button
              onClick={() => setMode('universe')}
              className={`flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition ${
                mode === 'universe' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-800'
              }`}
            >
              <Compass className="w-3.5 h-3.5 text-sky-600" /> 资源宇宙
            </button>
            <button
              onClick={() => setMode('gallery')}
              className={`flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition ${
                mode === 'gallery' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-800'
              }`}
            >
              <LayoutGrid className="w-3.5 h-3.5 text-indigo-600" /> 整齐画廊
            </button>
          </div>

          <button
            onClick={warpRandom}
            className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-slate-900 hover:bg-slate-800 text-white transition shadow-sm"
          >
            <Shuffle className="w-3.5 h-3.5" /> 随机跃迁探索
          </button>

          <button
            onClick={() => setShowPortal(true)}
            className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-white hover:bg-slate-50 border border-slate-200 text-slate-700 transition"
          >
            <Plus className="w-3.5 h-3.5 text-emerald-600" /> 接入任意 API / CSV
          </button>
        </div>
      </div>

      {/* Filter & Search Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => setActiveConstellation('all')}
            className={`px-3.5 py-1.5 rounded-full text-xs font-semibold border transition ${
              activeConstellation === 'all'
                ? 'bg-slate-900 text-white border-slate-900'
                : 'bg-white text-slate-600 border-slate-200 hover:border-slate-300'
            }`}
          >
            全部星域 ({planets.length})
          </button>
          {constellations.map((c) => {
            const st = ACCENT_MAP[c.accent] || ACCENT_MAP.sky;
            const active = activeConstellation === c.id;
            return (
              <button
                key={c.id}
                onClick={() => setActiveConstellation(c.id)}
                className={`flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-xs font-semibold border transition ${
                  active ? `${st.bg} ${st.text} border-current shadow-xs` : 'bg-white text-slate-600 border-slate-200 hover:border-slate-300'
                }`}
              >
                <span className={`w-2 h-2 rounded-full ${st.dot}`} />
                {c.label}
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-white border border-slate-200 w-64 shadow-2xs">
          <Search className="w-3.5 h-3.5 text-slate-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="搜索 K线、地震、天气、宝可梦..."
            className="text-xs text-slate-700 bg-transparent flex-1 focus:outline-none"
          />
        </div>
      </div>

      {/* MODE A: True 3D-Shaded Celestial Observatory Universe */}
      {mode === 'universe' && (
        <CelestialUniverse
          planets={planets}
          filteredIds={filteredIdSet}
          onEnterPlanet={onEnterPlanet}
        />
      )}

      {/* MODE B: Crisp Editorial Directory Grid */}
      {mode === 'gallery' && (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {filteredPlanets.map((p) => {
            const st = ACCENT_MAP[p.accent] || ACCENT_MAP.sky;
            return (
              <button
                key={p.id}
                onClick={() => onEnterPlanet(p)}
                className={`card-elevated text-left rounded-2xl p-5 transition-all hover:-translate-y-0.5 hover:shadow-md border ${st.border} flex flex-col justify-between`}
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className={`text-[10.5px] font-semibold px-2.5 py-0.5 rounded-full ${st.soft}`}>
                      {p.constellation_label}
                    </span>
                    <span className="text-[10.5px] font-mono text-slate-400">
                      {p.kind === 'benchmark' ? 'UniClean' : 'Free Public API'}
                    </span>
                  </div>
                  <h3 className="text-base font-bold text-slate-900 mt-3">{p.title}</h3>
                  <p className="text-xs text-slate-500 mt-1 leading-relaxed">{p.subtitle}</p>
                </div>

                <div className="mt-4 pt-3 border-t border-slate-100 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap gap-1">
                    {p.raw_traps.slice(0, 2).map((t) => (
                      <span
                        key={t}
                        className="text-[10px] px-2 py-0.5 rounded bg-slate-100 text-slate-600 font-medium"
                      >
                        {t}
                      </span>
                    ))}
                  </div>
                  <span className="text-xs font-semibold text-sky-600">进入星球 →</span>
                </div>
              </button>
            );
          })}
        </div>
      )}

      {/* Custom Public API URL / Local CSV Wormhole Modal */}
      {showPortal && (
        <div
          className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4"
          onClick={() => setShowPortal(false)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-lg rounded-2xl bg-white border border-slate-200 shadow-2xl overflow-hidden"
          >
            <div className="px-5 py-4 border-b border-slate-100 flex items-center justify-between">
              <div className="font-bold text-slate-900 flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-sky-600" /> 接入自定义全网 API 或本地 CSV
              </div>
              <button onClick={() => setShowPortal(false)} className="text-slate-400 hover:text-slate-700">
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="p-5 space-y-4 text-xs">
              <div className="grid grid-cols-2 gap-2 p-1 rounded-xl bg-slate-100">
                <button
                  onClick={() => setPortalTab('url')}
                  className={`py-2 rounded-lg font-semibold flex items-center justify-center gap-1.5 ${
                    portalTab === 'url' ? 'bg-white text-slate-900 shadow-xs' : 'text-slate-500'
                  }`}
                >
                  <Link2 className="w-3.5 h-3.5" /> 粘贴公开 JSON API URL
                </button>
                <button
                  onClick={() => setPortalTab('csv')}
                  className={`py-2 rounded-lg font-semibold flex items-center justify-center gap-1.5 ${
                    portalTab === 'csv' ? 'bg-white text-slate-900 shadow-xs' : 'text-slate-500'
                  }`}
                >
                  <Upload className="w-3.5 h-3.5" /> 上传本地脏 CSV
                </button>
              </div>

              {portalTab === 'url' ? (
                <div className="space-y-3">
                  <div>
                    <label className="text-slate-600 font-medium block mb-1">公开 JSON API 地址</label>
                    <input
                      value={customUrl}
                      onChange={(e) => setCustomUrl(e.target.value)}
                      placeholder="https://api.example.com/v1/items"
                      className="w-full px-3 py-2 rounded-xl border border-slate-200 font-mono text-slate-800 focus:outline-none focus:border-sky-500"
                    />
                  </div>
                  <div>
                    <label className="text-slate-600 font-medium block mb-1">自定义名称（可选）</label>
                    <input
                      value={customTitle}
                      onChange={(e) => setCustomTitle(e.target.value)}
                      placeholder="例如：我的开放数据接口"
                      className="w-full px-3 py-2 rounded-xl border border-slate-200 text-slate-800 focus:outline-none focus:border-sky-500"
                    />
                  </div>
                </div>
              ) : (
                <div className="space-y-3">
                  <div>
                    <label className="text-slate-600 font-medium block mb-1">选择本地脏 CSV 文件</label>
                    <input
                      type="file"
                      accept=".csv"
                      onChange={(e) => setCsvFile(e.target.files?.[0] || null)}
                      className="w-full text-slate-700 file:mr-3 file:px-3 file:py-1.5 file:rounded-lg file:border-0 file:bg-sky-50 file:text-sky-700 file:font-semibold"
                    />
                  </div>
                  <div>
                    <label className="text-slate-600 font-medium block mb-1">函数依赖 FD 规则（可选）</label>
                    <input
                      value={fdText}
                      onChange={(e) => setFdText(e.target.value)}
                      placeholder="例如：brewery_id -> brewery_name"
                      className="w-full px-3 py-2 rounded-xl border border-slate-200 font-mono text-slate-800"
                    />
                  </div>
                </div>
              )}

              <button
                onClick={handleCustomSubmit}
                disabled={submitting || (portalTab === 'url' ? !customUrl.trim() : !csvFile)}
                className="w-full py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-40 text-white font-semibold transition"
              >
                {submitting ? '正在实时拉取与画像体检...' : '立即接入并进入星球'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
