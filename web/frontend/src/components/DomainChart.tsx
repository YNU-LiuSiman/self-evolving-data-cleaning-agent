import React, { useEffect, useMemo, useRef, useState } from 'react';
import * as echarts from 'echarts';
import type { PlanetItem } from '../lib/types';

interface Props {
  planet: PlanetItem;
  rows: Array<Record<string, string>>;
  cleaned?: boolean;
}

function toNum(v: unknown): number | null {
  if (v === null || v === undefined) return null;
  const s = String(v).replace(/[$,%\s]/g, '').trim();
  if (!s || s.toLowerCase() === 'empty' || s.toLowerCase() === 'null' || s.toLowerCase() === 'none') return null;
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
}

function fmtTimeLabel(raw: string): string {
  const n = Number(raw);
  if (Number.isFinite(n) && n > 1e12) {
    const d = new Date(n);
    return `${d.getMonth() + 1}/${d.getDate()}`;
  }
  if (Number.isFinite(n) && n > 1e9 && n < 2e10) {
    const d = new Date(n * 1000);
    return `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, '0')}:00`;
  }
  return raw.replace('T', ' ').slice(5, 16);
}

/** Renders 5 mature domain-native Apache ECharts visualizations in crisp light-mode editorial styling. */
export const DomainChart: React.FC<Props> = ({ planet, rows, cleaned = false }) => {
  const chartRef = useRef<HTMLDivElement | null>(null);
  const instRef = useRef<echarts.ECharts | null>(null);
  const [selectedPokeIdx, setSelectedPokeIdx] = useState<number>(0);

  const option = useMemo<echarts.EChartsOption>(() => {
    const baseText = { fontFamily: 'Inter, PingFang SC, Microsoft YaHei, sans-serif', color: '#334155' };

    // 1. Finance K-Line Candlestick + Volume + DataZoom Slider (Binance BTC/USDT)
    if (planet.chart_type === 'kline' && rows.length > 0) {
      const dates = rows.map((r) => fmtTimeLabel(String(r.open_time_ms || r.date || r.index)));
      const ohlc = rows.map((r) => [
        toNum(r.open) ?? 0,
        toNum(r.close) ?? 0,
        toNum(r.low) ?? 0,
        toNum(r.high) ?? 0,
      ]);
      const vols = rows.map((r) => toNum(r.volume) ?? 0);
      return {
        textStyle: baseText,
        tooltip: { trigger: 'axis', axisPointer: { type: 'cross' } },
        grid: [
          { left: 64, right: 24, top: 26, height: '54%' },
          { left: 64, right: 24, top: '71%', height: '14%' },
        ],
        xAxis: [
          { type: 'category', data: dates, boundaryGap: true, axisLine: { lineStyle: { color: '#CBD5E1' } } },
          { type: 'category', gridIndex: 1, data: dates, axisLabel: { show: false }, axisLine: { lineStyle: { color: '#CBD5E1' } } },
        ],
        yAxis: [
          { scale: true, splitLine: { lineStyle: { color: '#F1F5F9' } } },
          { scale: true, gridIndex: 1, splitNumber: 2, axisLabel: { show: false }, splitLine: { show: false } },
        ],
        dataZoom: [
          { type: 'inside', xAxisIndex: [0, 1], start: 15, end: 100 },
          { type: 'slider', xAxisIndex: [0, 1], bottom: 4, height: 18, start: 15, end: 100, borderColor: '#E2E8F0' },
        ],
        series: [
          {
            name: 'BTC/USDT K线',
            type: 'candlestick',
            data: ohlc,
            itemStyle: {
              color: '#10B981',
              color0: '#F43F5E',
              borderColor: '#059669',
              borderColor0: '#E11D48',
            },
          },
          {
            name: '成交量',
            type: 'bar',
            xAxisIndex: 1,
            yAxisIndex: 1,
            data: vols,
            itemStyle: { color: '#94A3B8', opacity: 0.45, borderRadius: [2, 2, 0, 0] },
          },
        ],
      };
    }

    // 2. Finance 24h Gain/Loss Ranking (CoinGecko)
    if (planet.chart_type === 'finance_bar' && rows.length > 0) {
      const top = rows.slice(0, 14);
      const syms = top.map((r) => r.symbol || r.name);
      const chgs = top.map((r) => toNum(r.price_change_24h_pct) ?? 0);
      return {
        textStyle: baseText,
        tooltip: { trigger: 'axis' },
        grid: { left: 52, right: 24, top: 28, bottom: 34 },
        xAxis: { type: 'category', data: syms, axisLine: { lineStyle: { color: '#CBD5E1' } } },
        yAxis: { type: 'value', name: '24h 涨跌幅 (%)', splitLine: { lineStyle: { color: '#F1F5F9' } } },
        series: [
          {
            name: '24h 涨跌幅%',
            type: 'bar',
            barWidth: '52%',
            data: chgs.map((v) => ({
              value: Number(v.toFixed(2)),
              itemStyle: { color: v >= 0 ? '#10B981' : '#F43F5E', borderRadius: v >= 0 ? [4, 4, 0, 0] : [0, 0, 4, 4] },
            })),
          },
        ],
      };
    }

    // 3. Scrubbable Time-Series Curve with DataZoom (Weather / AQI / FX)
    if (planet.chart_type === 'timeseries' && rows.length > 0) {
      const timeCol = rows[0].time !== undefined ? 'time' : rows[0].date !== undefined ? 'date' : Object.keys(rows[0])[1];
      const numCols = Object.keys(rows[0]).filter((k) => k !== 'index' && k !== timeCol).slice(0, 3);
      const xVals = rows.map((r) => fmtTimeLabel(String(r[timeCol] || '')));
      const palette = ['#0284C7', '#10B981', '#F59E0B'];
      return {
        textStyle: baseText,
        tooltip: { trigger: 'axis' },
        legend: { top: 0, textStyle: { fontSize: 11 } },
        grid: { left: 52, right: 24, top: 36, bottom: 52 },
        xAxis: { type: 'category', data: xVals, axisLine: { lineStyle: { color: '#CBD5E1' } } },
        yAxis: { type: 'value', scale: true, splitLine: { lineStyle: { color: '#F1F5F9' } } },
        dataZoom: [
          { type: 'inside', start: 0, end: 100 },
          { type: 'slider', bottom: 6, height: 20, borderColor: '#E2E8F0', fillerColor: 'rgba(14, 165, 233, 0.12)' },
        ],
        series: numCols.map((col, idx) => ({
          name: col,
          type: 'line',
          smooth: true,
          symbolSize: 5,
          lineStyle: { width: 2.5, color: palette[idx % palette.length] },
          itemStyle: { color: palette[idx % palette.length] },
          areaStyle: idx === 0 ? { color: 'rgba(2, 132, 199, 0.10)' } : undefined,
          data: rows.map((r) => toNum(r[col])),
        })),
      };
    }

    // 4. Geographic Lat/Lon Bubble Map (USGS Earthquakes / OpenBreweryDB)
    if (planet.chart_type === 'geo_bubble' && rows.length > 0) {
      const pts = rows
        .map((r) => {
          const lon = toNum(r.longitude);
          const lat = toNum(r.latitude);
          if (lon === null || lat === null) return null;
          const mag = toNum(r.mag) ?? 2.2;
          const label = r.place || r.name || 'point';
          return { value: [lon, lat, mag], name: label, depth: r.depth_km || r.city || '' };
        })
        .filter(Boolean) as Array<{ value: number[]; name: string; depth: string }>;
      return {
        textStyle: baseText,
        tooltip: {
          trigger: 'item',
          formatter: (p: any) =>
            `<b>${p.data.name}</b><br/>经度: ${p.data.value[0].toFixed(2)} · 纬度: ${p.data.value[1].toFixed(2)}<br/>数值/震级: ${p.data.value[2]} ${p.data.depth ? '· ' + p.data.depth : ''}`,
        },
        grid: { left: 54, right: 24, top: 28, bottom: 38 },
        xAxis: { type: 'value', name: '经度 (Lon)', min: -180, max: 180, splitLine: { lineStyle: { color: '#F1F5F9' } } },
        yAxis: { type: 'value', name: '纬度 (Lat)', min: -75, max: 80, splitLine: { lineStyle: { color: '#F1F5F9' } } },
        series: [
          {
            name: planet.title,
            type: 'effectScatter',
            showEffectOn: 'emphasis',
            symbolSize: (val: number[]) => Math.max(9, Math.min(34, (val[2] || 1) * 5.2)),
            itemStyle: {
              color: (p: any) => ((p.data.value[2] || 0) >= 4.5 ? '#E11D48' : (p.data.value[2] || 0) >= 2.5 ? '#F59E0B' : '#0284C7'),
              opacity: 0.78,
            },
            data: pts,
          },
        ],
      };
    }

    // 5. Pokémon 6-Stat Radar OR Media Category Rose Chart
    if (planet.chart_type === 'radar_media' && rows.length > 0) {
      if (planet.id === 'api_pokeapi_dex') {
        const cur = rows[Math.min(selectedPokeIdx, rows.length - 1)] || rows[0];
        const avg = (k: string) => {
          const vals = rows.map((r) => toNum(r[k]) ?? 0);
          return Math.round(vals.reduce((a, b) => a + b, 0) / Math.max(1, vals.length));
        };
        const statKeys = ['hp', 'attack', 'defense', 'sp_atk', 'sp_def', 'speed'];
        return {
          textStyle: baseText,
          tooltip: {},
          legend: { top: 0, textStyle: { fontSize: 11 } },
          radar: {
            radius: '64%',
            center: ['50%', '56%'],
            indicator: [
              { name: 'HP 生命', max: 120 },
              { name: '攻击 ATK', max: 120 },
              { name: '防御 DEF', max: 120 },
              { name: '特攻 SpA', max: 120 },
              { name: '特防 SpD', max: 120 },
              { name: '速度 SPD', max: 120 },
            ],
            splitArea: { areaStyle: { color: ['#FFFFFF', '#F8FAFC'] } },
          },
          series: [
            {
              type: 'radar',
              data: [
                {
                  value: statKeys.map((k) => toNum(cur[k]) ?? 0),
                  name: (cur.name || 'Pokemon').toUpperCase(),
                  areaStyle: { color: 'rgba(99, 102, 241, 0.22)' },
                  lineStyle: { color: '#4F46E5', width: 2.4 },
                  itemStyle: { color: '#4F46E5' },
                },
                {
                  value: statKeys.map((k) => avg(k)),
                  name: '图鉴均值',
                  lineStyle: { color: '#94A3B8', type: 'dashed', width: 1.6 },
                  itemStyle: { color: '#94A3B8' },
                },
              ],
            },
          ],
        };
      }

      // Rose distribution by category/genre/area
      const catKey =
        rows[0].genre_1 !== undefined
          ? 'genre_1'
          : rows[0].area !== undefined
          ? 'area'
          : rows[0].category !== undefined
          ? 'category'
          : Object.keys(rows[0])[1];
      const counts = new Map<string, number>();
      for (const r of rows) {
        const k = String(r[catKey] || 'empty');
        counts.set(k, (counts.get(k) || 0) + 1);
      }
      const pieData = Array.from(counts.entries())
        .sort((a, b) => b[1] - a[1])
        .slice(0, 8)
        .map(([name, value]) => ({ name, value }));
      return {
        textStyle: baseText,
        tooltip: { trigger: 'item' },
        series: [
          {
            name: catKey,
            type: 'pie',
            radius: ['28%', '72%'],
            roseType: 'area',
            itemStyle: { borderRadius: 6, borderColor: '#fff', borderWidth: 2 },
            color: ['#0284C7', '#10B981', '#6366F1', '#F59E0B', '#EC4899', '#14B8A6', '#8B5CF6', '#64748B'],
            data: pieData,
          },
        ],
      };
    }

    // 6. Science / Tech / Benchmark Bar Ranking
    if (rows.length > 0) {
      const cols = Object.keys(rows[0]).filter((c) => c !== 'index');
      const numCol = cols.find((c) => rows.slice(0, 8).some((r) => toNum(r[c]) !== null && c !== 'year'));
      const lblCol = cols.find((c) => c !== numCol) || cols[0];
      if (numCol && planet.kind === 'public_api') {
        const top = rows.slice(0, 12);
        return {
          textStyle: baseText,
          tooltip: { trigger: 'axis' },
          grid: { left: 130, right: 26, top: 18, bottom: 26 },
          xAxis: { type: 'value', splitLine: { lineStyle: { color: '#F1F5F9' } } },
          yAxis: {
            type: 'category',
            inverse: true,
            data: top.map((r) => String(r[lblCol] || '').slice(0, 20)),
            axisLine: { lineStyle: { color: '#CBD5E1' } },
          },
          series: [
            {
              name: numCol,
              type: 'bar',
              barWidth: '58%',
              itemStyle: { color: cleaned ? '#10B981' : '#4F46E5', borderRadius: [0, 5, 5, 0] },
              data: top.map((r) => toNum(r[numCol]) ?? 0),
            },
          ],
        };
      }

      // Benchmark / General CSV: Per-Column Missing & Completeness Health Bar Chart
      const colNames = cols.slice(0, 10);
      const completeRates = colNames.map((c) => {
        const okCnt = rows.filter((r) => {
          const s = String(r[c] ?? '').trim().toLowerCase();
          return s !== '' && s !== 'empty' && s !== 'null' && s !== '{null}' && s !== 'nan';
        }).length;
        return Number(((okCnt / Math.max(1, rows.length)) * 100).toFixed(1));
      });
      return {
        textStyle: baseText,
        tooltip: { trigger: 'axis', valueFormatter: (v: any) => `${v}% 完整` },
        grid: { left: 50, right: 20, top: 24, bottom: 52 },
        xAxis: { type: 'category', data: colNames, axisLabel: { rotate: 24, fontSize: 10 }, axisLine: { lineStyle: { color: '#CBD5E1' } } },
        yAxis: { type: 'value', max: 100, name: '列完整度 (%)', splitLine: { lineStyle: { color: '#F1F5F9' } } },
        series: [
          {
            name: '完整度 %',
            type: 'bar',
            barWidth: '48%',
            data: completeRates.map((v) => ({
              value: v,
              itemStyle: { color: v >= 98 ? '#10B981' : v >= 85 ? '#0284C7' : '#F59E0B', borderRadius: [5, 5, 0, 0] },
            })),
          },
        ],
      };
    }

    return {};
  }, [planet, rows, cleaned, selectedPokeIdx]);

  useEffect(() => {
    if (!chartRef.current) return;
    if (!instRef.current) {
      instRef.current = echarts.init(chartRef.current);
    }
    instRef.current.setOption(option, true);
    const onResize = () => instRef.current?.resize();
    window.addEventListener('resize', onResize);
    return () => {
      window.removeEventListener('resize', onResize);
    };
  }, [option]);

  useEffect(() => {
    return () => {
      instRef.current?.dispose();
      instRef.current = null;
    };
  }, []);

  return (
    <div className="w-full">
      {planet.id === 'api_pokeapi_dex' && rows.length > 0 && (
        <div className="flex flex-wrap gap-1.5 mb-2">
          {rows.slice(0, 10).map((r, i) => (
            <button
              key={i}
              onClick={() => setSelectedPokeIdx(i)}
              className={`px-2.5 py-1 rounded-full text-xs font-medium capitalize border transition ${
                selectedPokeIdx === i
                  ? 'bg-indigo-600 text-white border-indigo-600'
                  : 'bg-white text-slate-600 border-slate-200 hover:border-indigo-300'
              }`}
            >
              {r.name}
            </button>
          ))}
        </div>
      )}
      <div ref={chartRef} className="w-full h-[300px]" />
    </div>
  );
};
