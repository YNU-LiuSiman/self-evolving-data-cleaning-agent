import React, { useEffect, useMemo, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { Compass, Pause, Play, RotateCcw, Sparkles, ZoomIn, ZoomOut } from 'lucide-react';
import type { PlanetItem } from '../lib/types';

interface Props {
  planets: PlanetItem[];
  filteredIds: Set<string>;
  onEnterPlanet: (planet: PlanetItem) => void;
}

interface BgStar {
  x: number;
  y: number;
  r: number;
  alpha: number;
  twinkleSpeed: number;
  phase: number;
  rgb: [number, number, number];
}

interface GalaxyStar {
  r: number;
  theta: number;
  z: number;
  size: number;
  alpha: number;
  rgb: [number, number, number];
}

interface NebulaPuff {
  r: number;
  theta: number;
  z: number;
  size: number;
  alpha: number;
  spriteKey: 'warm' | 'blue' | 'indigo' | 'violet' | 'jade' | 'hii';
}

interface ProjectedPlanet {
  planet: PlanetItem;
  sx: number;
  sy: number;
  depth: number;
  scaleFactor: number;
  armIdx: number;
  shortLabel: string;
}

const ARM_RGB: Record<string, [number, number, number]> = {
  finance: [252, 202, 108],  // warm gold starlight
  earth: [110, 200, 255],    // cerulean blue-white
  science: [158, 174, 255],  // periwinkle starlight
  culture: [216, 166, 255],  // soft amethyst
  benchmark: [94, 234, 196], // luminous jade-cyan
};

const BADGE_CLS: Record<string, string> = {
  amber: 'bg-amber-50 text-amber-800 border-amber-200',
  sky: 'bg-sky-50 text-sky-800 border-sky-200',
  indigo: 'bg-indigo-50 text-indigo-800 border-indigo-200',
  violet: 'bg-violet-50 text-violet-800 border-violet-200',
  emerald: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  rose: 'bg-rose-50 text-rose-800 border-rose-200',
};

const SHORT_LABELS: Record<string, string> = {
  api_binance_btc: 'BTC/USDT K线',
  api_coingecko_markets: 'CoinGecko 币市',
  api_frankfurter_fx: 'ECB 全球外汇',
  api_worldbank_gdp: '世界银行 GDP',
  api_openmeteo_weather: 'Open-Meteo 天气',
  api_openmeteo_aqi: '全球 AQI 空气',
  api_usgs_earthquakes: 'USGS 实时地震',
  api_restcountries: '亚洲国家画像',
  api_openalex_papers: 'OpenAlex 论文',
  api_arxiv_llm: 'arXiv 预印本',
  api_github_repos: 'GitHub 热仓',
  api_hackernews_top: 'HackerNews',
  api_nobel_prizes: '诺贝尔奖档案',
  api_pokeapi_dex: '宝可梦图鉴',
  api_tvmaze_shows: 'TVMaze 剧集',
  api_openbrewery: '全球精酿酒厂',
  api_themealdb: '全球美食食谱',
  api_wikipedia_featured: 'Wikipedia 热点',
  flights_2: 'Flights 2%',
  beers_2: 'Beers 2%',
  'hospital_0.5': 'Hospital 0.5%',
  tax1k_2: 'Tax 1k 2%',
  soccer1k_2: 'Soccer 1k 2%',
  rayyan_2: 'Rayyan 2%',
  'beers_1.5': 'Beers 1.5%',
};

const ARM_ORDER = ['finance', 'earth', 'science', 'culture', 'benchmark'] as const;
const SPIRAL_WIND = 3.25;
const SPIRAL_CORE = 52;

function spiralTheta(armIdx: number, r: number): number {
  return (armIdx * 2 * Math.PI) / 5 + SPIRAL_WIND * Math.log(1 + r / SPIRAL_CORE);
}

function createRng(seedInit: number) {
  let s = seedInit;
  const next = () => {
    s = (s * 16807) % 2147483647;
    return (s - 1) / 2147483646;
  };
  const gauss = () => {
    const u = Math.max(1e-6, next());
    const v = next();
    return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
  };
  return { next, gauss };
}

/** Pre-render soft Gaussian radial glow sprites on tiny offscreen canvases for buttery 60fps volumetric rendering. */
function buildGlowSprites(): Record<NebulaPuff['spriteKey'], HTMLCanvasElement> {
  const specs: Record<NebulaPuff['spriteKey'], [number, number, number]> = {
    warm: [255, 214, 148],
    blue: [116, 188, 255],
    indigo: [148, 166, 255],
    violet: [198, 152, 255],
    jade: [92, 224, 192],
    hii: [248, 126, 176], // real Hubble H-II hydrogen-alpha star-forming pink-rose knots
  };
  const out = {} as Record<NebulaPuff['spriteKey'], HTMLCanvasElement>;
  (Object.keys(specs) as Array<NebulaPuff['spriteKey']>).forEach((key) => {
    const c = document.createElement('canvas');
    c.width = 64;
    c.height = 64;
    const gctx = c.getContext('2d')!;
    const [r, g, b] = specs[key];
    const grad = gctx.createRadialGradient(32, 32, 0, 32, 32, 32);
    grad.addColorStop(0, `rgba(${r}, ${g}, ${b}, 1)`);
    grad.addColorStop(0.28, `rgba(${r}, ${g}, ${b}, 0.45)`);
    grad.addColorStop(0.62, `rgba(${r}, ${g}, ${b}, 0.12)`);
    grad.addColorStop(1, `rgba(${r}, ${g}, ${b}, 0)`);
    gctx.fillStyle = grad;
    gctx.fillRect(0, 0, 64, 64);
    out[key] = c;
  });
  return out;
}

/** Build a physically structured 5-arm logarithmic spiral galaxy (6,200 pinpoint stars + 560 volumetric nebula clouds). */
function buildPhysicalGalaxy() {
  const { next, gauss } = createRng(20261216);

  // 1. Deep-field distant background stars
  const bgStars: BgStar[] = [];
  const bgTints: Array<[number, number, number]> = [
    [255, 255, 255],
    [206, 228, 255],
    [255, 240, 214],
    [216, 210, 255],
  ];
  for (let i = 0; i < 420; i++) {
    bgStars.push({
      x: next(),
      y: next(),
      r: 0.35 + Math.pow(next(), 2.8) * 1.1,
      alpha: 0.14 + next() * 0.56,
      twinkleSpeed: 0.4 + next() * 1.5,
      phase: next() * Math.PI * 2,
      rgb: bgTints[i % bgTints.length],
    });
  }

  const stars: GalaxyStar[] = [];
  const puffs: NebulaPuff[] = [];
  const maxR = 420;
  const armSprite: Array<NebulaPuff['spriteKey']> = ['warm', 'blue', 'indigo', 'violet', 'jade'];
  const armBaseRgb: Array<[number, number, number]> = [
    [255, 218, 152],
    [156, 212, 255],
    [182, 194, 255],
    [224, 188, 255],
    [146, 238, 214],
  ];

  // 2. Continuous Volumetric Spiral Arm Star-Clouds (tight along the 5 logarithmic ridges so arms carve cleanly!)
  for (let arm = 0; arm < 5; arm++) {
    for (let step = 0; step < 96; step++) {
      const t = step / 95;
      const r = 34 + Math.pow(t, 0.92) * (maxR - 30);
      const ridgeTheta = spiralTheta(arm, r);
      const jitter = (0.045 + 0.08 * t) * gauss();
      const theta = ridgeTheta + jitter;
      const z = gauss() * (8 * Math.exp(-r / 180) + 3);
      // Inner core blends warm golden bulge gas into cool outer spiral-arm blue-white star clouds
      const spriteKey = r < 95 ? 'warm' : next() < 0.32 ? 'blue' : armSprite[arm];
      puffs.push({
        r,
        theta,
        z,
        size: (18 + t * 34) * (0.75 + next() * 0.55),
        alpha: (0.075 * Math.exp(-t * 1.15) + 0.022) * (0.7 + next() * 0.5),
        spriteKey,
      });
    }
  }

  // 3. Real Hubble H-II Star-Forming Emission Knots embedded sparsely along the spiral arm spines
  for (let i = 0; i < 48; i++) {
    const arm = i % 5;
    const t = 0.16 + next() * 0.76;
    const r = 48 + t * (maxR - 65);
    const theta = spiralTheta(arm, r) + gauss() * 0.045;
    const z = gauss() * 4;
    puffs.push({
      r,
      theta,
      z,
      size: 11 + next() * 16,
      alpha: 0.065 + next() * 0.055,
      spriteKey: 'hii',
    });
  }

  // 4. Dense Elliptical Galactic Bulge (1,150 warm golden-ivory pinpoint stars)
  for (let i = 0; i < 1150; i++) {
    const r = Math.abs(gauss()) * 56;
    const theta = next() * Math.PI * 2;
    const z = gauss() * (22 * Math.exp(-r / 78));
    const coreMix = Math.max(0, 1 - r / 90);
    stars.push({
      r,
      theta,
      z,
      size: 0.5 + Math.pow(next(), 2.2) * 1.15,
      alpha: 0.16 + coreMix * 0.52,
      rgb: [255, Math.round(230 + coreMix * 24), Math.round(182 + coreMix * 68)],
    });
  }

  // 5. 4,400 Tightly-Structured Spiral-Arm Pinpoint Stars (the unmistakable physical spiral spine!)
  for (let i = 0; i < 4400; i++) {
    const arm = i % 5;
    const t = Math.pow(next(), 0.78);
    const r = 30 + t * maxR;
    // Tight concentration along the spine (0.055 -> 0.145 rad) keeps dark interstellar lanes crisp between arms!
    const isHaloOutlier = next() > 0.84;
    const sigma = isHaloOutlier ? 0.22 + 0.26 * t : 0.048 + 0.105 * t;
    const theta = spiralTheta(arm, r) + sigma * gauss();
    const z = gauss() * (11 * Math.exp(-r / 200) + 2.8);

    // Physical stellar temperature gradient: warm yellow-white core -> luminous blue-white/arm-tinted young O/B stars
    const wCore = Math.exp(-r / 115);
    const ac = armBaseRgb[arm];
    const mixWhite = 0.35 + next() * 0.35;
    const rCh = Math.round((ac[0] * (1 - mixWhite) + 245 * mixWhite) * (1 - wCore) + 255 * wCore);
    const gCh = Math.round((ac[1] * (1 - mixWhite) + 248 * mixWhite) * (1 - wCore) + 236 * wCore);
    const bCh = Math.round((ac[2] * (1 - mixWhite) + 255 * mixWhite) * (1 - wCore) + 196 * wCore);

    const bright = next() > 0.965;
    stars.push({
      r,
      theta,
      z,
      size: bright ? 1.45 + next() * 0.75 : 0.45 + Math.pow(next(), 1.8) * 0.75,
      alpha: (isHaloOutlier ? 0.55 : 1.0) * (bright ? 0.72 + next() * 0.25 : 0.18 + next() * 0.45),
      rgb: [rCh, gCh, bCh],
    });
  }

  // 6. 650 Faint Diffuse Outer Galactic Halo Stars (soft atmospheric boundary)
  for (let i = 0; i < 650; i++) {
    const r = 70 + Math.pow(next(), 0.65) * (maxR + 75);
    const theta = next() * Math.PI * 2;
    const z = gauss() * 18;
    stars.push({
      r,
      theta,
      z,
      size: 0.45 + next() * 0.65,
      alpha: 0.1 + next() * 0.22,
      rgb: [196, 214, 248],
    });
  }

  return { bgStars, stars, puffs };
}

const GALAXY = buildPhysicalGalaxy();

/** Physically-modeled 3D-tilted 5-Arm Grand-Design Logarithmic Spiral Galaxy Observatory. */
export const CelestialUniverse: React.FC<Props> = ({ planets, filteredIds, onEnterPlanet }) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  const [rotating, setRotating] = useState<boolean>(true);
  const [zoom, setZoom] = useState<number>(1.0);
  const [tilt, setTilt] = useState<number>(0.88); // ~50 deg realistic Andromeda/M51 inclination
  const [yawOffset, setYawOffset] = useState<number>(0.22); // curated framing yaw so all 5 arms open symmetrically
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const [hoverScreen, setHoverScreen] = useState<{ x: number; y: number } | null>(null);

  const rotAngleRef = useRef<number>(0);
  const rotatingRef = useRef<boolean>(true);
  const hoveredRef = useRef<string | null>(null);
  const zoomRef = useRef<number>(1.0);
  const tiltRef = useRef<number>(0.88);
  const yawRef = useRef<number>(0.22);
  const filteredRef = useRef<Set<string>>(filteredIds);
  const projectedRef = useRef<ProjectedPlanet[]>([]);

  const dragRef = useRef<{
    active: boolean;
    moved: boolean;
    sx: number;
    sy: number;
    startYaw: number;
    startTilt: number;
  }>({ active: false, moved: false, sx: 0, sy: 0, startYaw: 0.22, startTilt: 0.88 });

  useEffect(() => {
    rotatingRef.current = rotating;
  }, [rotating]);
  useEffect(() => {
    hoveredRef.current = hoveredId;
  }, [hoveredId]);
  useEffect(() => {
    zoomRef.current = zoom;
  }, [zoom]);
  useEffect(() => {
    tiltRef.current = tilt;
  }, [tilt]);
  useEffect(() => {
    yawRef.current = yawOffset;
  }, [yawOffset]);
  useEffect(() => {
    filteredRef.current = filteredIds;
  }, [filteredIds]);

  // Distribute all 25 real data star systems cleanly along the 5 physical logarithmic spiral arms
  const planetCoords = useMemo(() => {
    const byArm: Record<string, PlanetItem[]> = {};
    for (const a of ARM_ORDER) byArm[a] = [];
    planets.forEach((p) => {
      const k = ARM_ORDER.includes(p.constellation as any) ? p.constellation : 'benchmark';
      byArm[k].push(p);
    });

    const out: Array<{ planet: PlanetItem; armIdx: number; r: number; theta: number; z: number; shortLabel: string }> = [];
    ARM_ORDER.forEach((armKey, armIdx) => {
      const list = byArm[armKey] || [];
      list.forEach((p, idx) => {
        // Keep r strictly within [118, 385] so outer stars sit comfortably inside the frame with zero edge clipping
        const frac = list.length <= 1 ? 0.5 : idx / (list.length - 1);
        const r = 118 + frac * 262;
        const ridgeOffset = (idx % 2 === 0 ? 1 : -1) * 0.085;
        const theta = spiralTheta(armIdx, r) + ridgeOffset;
        const z = ((idx % 3) - 1) * 7;
        const shortLabel =
          SHORT_LABELS[p.id] ||
          p.title.replace(/（.*?）/g, '').trim().slice(0, 14);
        out.push({ planet: p, armIdx, r, theta, z, shortLabel });
      });
    });
    return out;
  }, [planets]);

  const hoveredPlanet = useMemo(() => planets.find((p) => p.id === hoveredId) || null, [planets, hoveredId]);

  const sharedCount = useMemo(() => {
    if (!hoveredPlanet) return 0;
    const tags = new Set(hoveredPlanet.shared_memory_tags || []);
    return planets.filter((o) => o.id !== hoveredPlanet.id && (o.shared_memory_tags || []).some((t) => tags.has(t))).length;
  }, [hoveredPlanet, planets]);

  // 60FPS High-DPI Physical Galaxy Optical Renderer
  useEffect(() => {
    const canvas = canvasRef.current;
    const container = containerRef.current;
    if (!canvas || !container) return;

    const sprites = buildGlowSprites();
    let raf = 0;
    let last = performance.now();

    const drawOpticalStar = (
      ctx: CanvasRenderingContext2D,
      x: number,
      y: number,
      coreR: number,
      rgb: [number, number, number],
      alpha: number,
      isHovered: boolean
    ) => {
      const [r, g, b] = rgb;
      // Tight, refined astronomical corona (no oversized cartoon neon blobs)
      const haloR = coreR * (isHovered ? 6.2 : 4.0);
      const grad = ctx.createRadialGradient(x, y, 0, x, y, haloR);
      grad.addColorStop(0, `rgba(255, 255, 255, ${Math.min(1, alpha)})`);
      grad.addColorStop(0.2, `rgba(${r}, ${g}, ${b}, ${alpha * 0.8})`);
      grad.addColorStop(0.5, `rgba(${r}, ${g}, ${b}, ${alpha * 0.2})`);
      grad.addColorStop(1, `rgba(${r}, ${g}, ${b}, 0)`);
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(x, y, haloR, 0, Math.PI * 2);
      ctx.fill();

      // Razor-thin JWST primary 4-point + delicate 45-deg secondary optical diffraction spikes
      const spikeLen = coreR * (isHovered ? 6.4 : 3.8);
      const spikeGradH = ctx.createLinearGradient(x - spikeLen, y, x + spikeLen, y);
      spikeGradH.addColorStop(0, 'rgba(255,255,255,0)');
      spikeGradH.addColorStop(0.5, `rgba(255,255,255,${(alpha * (isHovered ? 0.95 : 0.65)).toFixed(3)})`);
      spikeGradH.addColorStop(1, 'rgba(255,255,255,0)');
      ctx.strokeStyle = spikeGradH;
      ctx.lineWidth = isHovered ? 1.15 : 0.85;
      ctx.beginPath();
      ctx.moveTo(x - spikeLen, y);
      ctx.lineTo(x + spikeLen, y);
      ctx.stroke();

      const spikeGradV = ctx.createLinearGradient(x, y - spikeLen, x, y + spikeLen);
      spikeGradV.addColorStop(0, 'rgba(255,255,255,0)');
      spikeGradV.addColorStop(0.5, `rgba(255,255,255,${(alpha * (isHovered ? 0.95 : 0.65)).toFixed(3)})`);
      spikeGradV.addColorStop(1, 'rgba(255,255,255,0)');
      ctx.strokeStyle = spikeGradV;
      ctx.beginPath();
      ctx.moveTo(x, y - spikeLen);
      ctx.lineTo(x, y + spikeLen);
      ctx.stroke();

      // Faint diagonal flare
      const diag = spikeLen * 0.45;
      ctx.strokeStyle = `rgba(${r}, ${g}, ${b}, ${(alpha * (isHovered ? 0.55 : 0.28)).toFixed(3)})`;
      ctx.lineWidth = 0.65;
      ctx.beginPath();
      ctx.moveTo(x - diag, y - diag);
      ctx.lineTo(x + diag, y + diag);
      ctx.moveTo(x + diag, y - diag);
      ctx.lineTo(x - diag, y + diag);
      ctx.stroke();

      // Pin-sharp incandescent star core
      ctx.fillStyle = `rgba(255, 255, 255, ${alpha})`;
      ctx.beginPath();
      ctx.arc(x, y, coreR * (isHovered ? 1.1 : 0.78), 0, Math.PI * 2);
      ctx.fill();
    };

    const render = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      if (rotatingRef.current && !hoveredRef.current) {
        rotAngleRef.current += dt * 0.036; // Majestic cosmic rotation
      }

      const rect = container.getBoundingClientRect();
      const W = Math.max(600, Math.floor(rect.width));
      const H = Math.max(520, Math.floor(rect.height));
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      if (canvas.width !== Math.floor(W * dpr) || canvas.height !== Math.floor(H * dpr)) {
        canvas.width = Math.floor(W * dpr);
        canvas.height = Math.floor(H * dpr);
      }

      const ctx = canvas.getContext('2d');
      if (!ctx) return;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      // 1. Deep-Space Observatory Backdrop (authentic obsidian void with faint cosmic blue-navy zenith)
      const bgGrad = ctx.createRadialGradient(W * 0.5, H * 0.52, 24, W * 0.5, H * 0.52, Math.max(W, H) * 0.72);
      bgGrad.addColorStop(0, '#0B1124');
      bgGrad.addColorStop(0.42, '#050914');
      bgGrad.addColorStop(1, '#020308');
      ctx.fillStyle = bgGrad;
      ctx.fillRect(0, 0, W, H);

      const tSec = now * 0.001;

      // 2. Deep-Field Background Stars
      for (let i = 0; i < GALAXY.bgStars.length; i++) {
        const s = GALAXY.bgStars[i];
        const tw = 0.74 + 0.26 * Math.sin(tSec * s.twinkleSpeed + s.phase);
        ctx.fillStyle = `rgba(${s.rgb[0]}, ${s.rgb[1]}, ${s.rgb[2]}, ${(s.alpha * tw).toFixed(3)})`;
        ctx.fillRect(s.x * W, s.y * H, s.r * 1.45, s.r * 1.45);
      }

      // 3D Perspective Camera Projection (lower galactic rim sweeps toward viewer, upper rim recedes into deep space)
      const baseScale = Math.min(W / 1120, H / 700) * zoomRef.current;
      const cosT = Math.cos(tiltRef.current);
      const sinT = Math.sin(tiltRef.current);
      const fov = 1120;
      const cx = W * 0.5;
      const cy = H * 0.51;
      const spin = rotAngleRef.current + yawRef.current;

      const project = (r: number, theta: number, z: number) => {
        const ang = theta + spin;
        const gx = r * Math.cos(ang);
        const gy = r * Math.sin(ang);
        const py = gy * cosT - z * sinT;
        const pz = -gy * sinT + z * cosT;
        const persp = fov / (fov + pz);
        return {
          sx: cx + gx * persp * baseScale,
          sy: cy + py * persp * baseScale,
          depth: pz,
          persp: persp * baseScale,
        };
      };

      // 3. Additive Optical Photon Blending for Volumetric Spiral Arms & Stars
      ctx.save();
      ctx.globalCompositeOperation = 'lighter';

      // 3a. Soft Continuous Volumetric Spiral-Arm Nebula Clouds + H-II Emission Knots (sprite-accelerated)
      for (let i = 0; i < GALAXY.puffs.length; i++) {
        const pf = GALAXY.puffs[i];
        const pr = project(pf.r, pf.theta, pf.z);
        const rad = pf.size * pr.persp;
        if (rad < 2 || pr.sx < -rad || pr.sx > W + rad || pr.sy < -rad || pr.sy > H + rad) continue;
        ctx.globalAlpha = pf.alpha;
        ctx.drawImage(sprites[pf.spriteKey], pr.sx - rad, pr.sy - rad, rad * 2, rad * 2);
      }
      ctx.globalAlpha = 1;

      // 3b. Elliptical Luminous Galactic Bulge Core (warm ivory -> amber-gold -> soft galactic disk corona)
      ctx.save();
      ctx.translate(cx, cy);
      ctx.scale(1.0, Math.max(0.38, cosT * 1.15));
      const bulgeR = 148 * baseScale;
      const bulgeGrad = ctx.createRadialGradient(0, 0, 0, 0, 0, bulgeR);
      bulgeGrad.addColorStop(0, 'rgba(255, 253, 245, 0.96)');
      bulgeGrad.addColorStop(0.14, 'rgba(255, 232, 178, 0.64)');
      bulgeGrad.addColorStop(0.36, 'rgba(245, 184, 98, 0.22)');
      bulgeGrad.addColorStop(0.68, 'rgba(116, 152, 245, 0.06)');
      bulgeGrad.addColorStop(1, 'rgba(0, 0, 0, 0)');
      ctx.fillStyle = bulgeGrad;
      ctx.beginPath();
      ctx.arc(0, 0, bulgeR, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();

      // 3c. 6,200 Razor-Sharp Pinpoint Stars along the 5 Logarithmic Spiral Arms & Bulge
      for (let i = 0; i < GALAXY.stars.length; i++) {
        const pt = GALAXY.stars[i];
        const pr = project(pt.r, pt.theta, pt.z);
        if (pr.sx < -4 || pr.sx > W + 4 || pr.sy < -4 || pr.sy > H + 4) continue;
        const sz = Math.max(0.65, pt.size * pr.persp);
        const depthDim = Math.max(0.48, Math.min(1.12, (fov - pr.depth * 0.42) / fov));
        ctx.fillStyle = `rgba(${pt.rgb[0]}, ${pt.rgb[1]}, ${pt.rgb[2]}, ${(pt.alpha * depthDim).toFixed(3)})`;
        if (sz <= 1.45) {
          ctx.fillRect(pr.sx - sz * 0.5, pr.sy - sz * 0.5, sz, sz);
        } else {
          ctx.beginPath();
          ctx.arc(pr.sx, pr.sy, sz * 0.68, 0, Math.PI * 2);
          ctx.fill();
        }
      }

      // 4. Project the 25 Real Data Star Systems & Sort Back-to-Front
      const projected: ProjectedPlanet[] = planetCoords.map((pc) => {
        const pr = project(pc.r, pc.theta, pc.z);
        return {
          planet: pc.planet,
          sx: pr.sx,
          sy: pr.sy,
          depth: pr.depth,
          scaleFactor: pr.persp,
          armIdx: pc.armIdx,
          shortLabel: pc.shortLabel,
        };
      });
      projected.sort((a, b) => b.depth - a.depth);
      projectedRef.current = projected;

      // Draw luminous gravity memory-sharing bridges on hover
      const hovId = hoveredRef.current;
      const hovItem = hovId ? projected.find((x) => x.planet.id === hovId) : null;
      if (hovItem) {
        const tags = new Set(hovItem.planet.shared_memory_tags || []);
        for (const other of projected) {
          if (other.planet.id === hovItem.planet.id) continue;
          if (!(other.planet.shared_memory_tags || []).some((t) => tags.has(t))) continue;
          const lineGrad = ctx.createLinearGradient(hovItem.sx, hovItem.sy, other.sx, other.sy);
          lineGrad.addColorStop(0, 'rgba(125, 211, 252, 0.78)');
          lineGrad.addColorStop(0.5, 'rgba(56, 189, 248, 0.24)');
          lineGrad.addColorStop(1, 'rgba(125, 211, 252, 0.6)');
          ctx.strokeStyle = lineGrad;
          ctx.lineWidth = 1.15;
          ctx.beginPath();
          ctx.moveTo(hovItem.sx, hovItem.sy);
          ctx.lineTo(other.sx, other.sy);
          ctx.stroke();
        }
      }

      // Draw the 25 Interactive Star Systems (Refined JWST Optical Spikes)
      const filt = filteredRef.current;
      for (const item of projected) {
        const vis = filt.has(item.planet.id);
        const isHov = item.planet.id === hovId;
        const rgb = ARM_RGB[item.planet.constellation] || [125, 211, 252];
        const coreR = Math.max(2.6, 3.8 * item.scaleFactor);
        drawOpticalStar(ctx, item.sx, item.sy, coreR, rgb, vis ? (isHov ? 1.0 : 0.92) : 0.14, isHov);
      }

      ctx.restore();

      // 5. Crisp Astronomical Star-Catalog Labels with Real-Time Screen-Space Collision Avoidance
      const placedBoxes: Array<{ x1: number; y1: number; x2: number; y2: number }> = [];

      // Reserve central galactic core badge cleanly below the bright nucleus
      const coreLabelText = 'MEMORY CORE · 银心记忆核';
      ctx.font = '600 10px "JetBrains Mono", Consolas, monospace';
      const coreTw = ctx.measureText(coreLabelText).width;
      const corePillW = coreTw + 16;
      const corePillH = 18;
      const corePillX = cx - corePillW * 0.5;
      const corePillY = cy + 32 * baseScale;
      ctx.fillStyle = 'rgba(4, 8, 20, 0.72)';
      ctx.strokeStyle = 'rgba(253, 224, 155, 0.35)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.roundRect(corePillX, corePillY, corePillW, corePillH, 9);
      ctx.fill();
      ctx.stroke();
      ctx.textAlign = 'center';
      ctx.fillStyle = 'rgba(255, 245, 218, 0.94)';
      ctx.fillText(coreLabelText, cx, corePillY + 12.5);
      placedBoxes.push({ x1: corePillX - 4, y1: corePillY - 3, x2: corePillX + corePillW + 4, y2: corePillY + corePillH + 3 });

      // Reserve top HUD bar region so no label collides with top-left/top-right floating bars
      placedBoxes.push({ x1: 0, y1: 0, x2: W, y2: 52 });

      // Sort front-to-back for label priority (hovered star always gets #1 priority!)
      const labelOrder = [...projected].reverse();
      labelOrder.sort((a, b) => (a.planet.id === hovId ? -1 : b.planet.id === hovId ? 1 : 0));

      const overlaps = (box: { x1: number; y1: number; x2: number; y2: number }) => {
        if (box.x1 < 10 || box.x2 > W - 10 || box.y1 < 54 || box.y2 > H - 12) return true;
        for (const b of placedBoxes) {
          if (box.x1 < b.x2 && box.x2 > b.x1 && box.y1 < b.y2 && box.y2 > b.y1) return true;
        }
        return false;
      };

      for (const item of labelOrder) {
        const vis = filt.has(item.planet.id);
        if (!vis) continue;
        const isHov = item.planet.id === hovId;
        const rgb = ARM_RGB[item.planet.constellation] || [148, 163, 184];

        if (isHov) {
          ctx.strokeStyle = `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, 0.92)`;
          ctx.lineWidth = 1.25;
          ctx.beginPath();
          ctx.arc(item.sx, item.sy, 15, 0, Math.PI * 2);
          ctx.stroke();
        }

        ctx.font = isHov
          ? '700 11px "Inter", "Microsoft YaHei", sans-serif'
          : '500 10px "Inter", "Microsoft YaHei", sans-serif';
        const tw = ctx.measureText(item.shortLabel).width;
        const lh = 15;

        // Candidate anchor slots around the star: right, left, below-right, above-right, below-left, above-left
        const candidates: Array<{ tx: number; ty: number; align: CanvasTextAlign; leader: boolean }> = [
          { tx: item.sx + 10, ty: item.sy + 3.5, align: 'left', leader: false },
          { tx: item.sx - 10, ty: item.sy + 3.5, align: 'right', leader: false },
          { tx: item.sx + 9, ty: item.sy + 18, align: 'left', leader: true },
          { tx: item.sx + 9, ty: item.sy - 11, align: 'left', leader: true },
          { tx: item.sx - 9, ty: item.sy + 18, align: 'right', leader: true },
          { tx: item.sx - 9, ty: item.sy - 11, align: 'right', leader: true },
          { tx: item.sx + 14, ty: item.sy + 26, align: 'left', leader: true },
          { tx: item.sx - 14, ty: item.sy - 20, align: 'right', leader: true },
        ];

        let chosen = candidates[0];
        let chosenBox = { x1: item.sx + 8, y1: item.sy - 8, x2: item.sx + 12 + tw, y2: item.sy + 7 };
        for (const cand of candidates) {
          const x1 = cand.align === 'left' ? cand.tx - 2 : cand.tx - tw - 2;
          const x2 = cand.align === 'left' ? cand.tx + tw + 3 : cand.tx + 2;
          const y1 = cand.ty - lh + 3;
          const y2 = cand.ty + 4;
          const box = { x1, y1, x2, y2 };
          if (!overlaps(box)) {
            chosen = cand;
            chosenBox = box;
            break;
          }
        }
        placedBoxes.push(chosenBox);

        if (chosen.leader) {
          ctx.strokeStyle = 'rgba(226, 232, 240, 0.24)';
          ctx.lineWidth = 0.75;
          ctx.beginPath();
          ctx.moveTo(item.sx, item.sy);
          ctx.lineTo(chosen.align === 'left' ? chosen.tx - 3 : chosen.tx + 3, chosen.ty - 3);
          ctx.stroke();
        }

        ctx.textAlign = chosen.align;
        ctx.fillStyle = isHov ? '#FFFFFF' : 'rgba(232, 238, 248, 0.88)';
        ctx.shadowColor = 'rgba(2, 4, 12, 0.96)';
        ctx.shadowBlur = 6;
        ctx.fillText(item.shortLabel, chosen.tx, chosen.ty);
        ctx.shadowBlur = 0;
      }

      raf = requestAnimationFrame(render);
    };

    raf = requestAnimationFrame(render);
    return () => cancelAnimationFrame(raf);
  }, [planetCoords]);

  const hitTest = (clientX: number, clientY: number): ProjectedPlanet | null => {
    const canvas = canvasRef.current;
    if (!canvas) return null;
    const rect = canvas.getBoundingClientRect();
    const mx = clientX - rect.left;
    const my = clientY - rect.top;
    let best: ProjectedPlanet | null = null;
    let bestDist = 26;
    for (const item of projectedRef.current) {
      if (!filteredRef.current.has(item.planet.id)) continue;
      const d = Math.hypot(item.sx - mx, item.sy - my);
      if (d < bestDist) {
        bestDist = d;
        best = item;
      }
    }
    return best;
  };

  return (
    <div className="rounded-3xl overflow-hidden border border-slate-200/90 shadow-xl bg-[#02040B] relative">
      {/* Minimalist Top-Left Astronomical HUD */}
      <div className="absolute top-4 left-4 z-20 flex items-center gap-2 bg-black/45 backdrop-blur-md px-3.5 py-1.5 rounded-full border border-white/12 text-xs text-slate-200">
        <Compass className="w-3.5 h-3.5 text-amber-300" />
        <span>拖拽自由旋转 3D 星系倾角 · 悬停定格恒星系并查看引力记忆连线 · 点击跃迁</span>
      </div>

      {/* Top-Right Observatory Controls */}
      <div className="absolute top-4 right-4 z-20 flex items-center gap-1 bg-black/45 backdrop-blur-md p-1 rounded-xl border border-white/12 text-slate-100">
        <button
          onClick={() => setRotating((r) => !r)}
          className="flex items-center gap-1 px-2.5 py-1 rounded-lg hover:bg-white/10 text-[11px] font-mono"
        >
          {rotating ? <Pause className="w-3.5 h-3.5 text-amber-300" /> : <Play className="w-3.5 h-3.5 text-emerald-300" />}
          {rotating ? '自转中' : '已定格'}
        </button>
        <div className="w-px h-4 bg-white/15" />
        <button onClick={() => setZoom((z) => Math.min(1.65, Number((z + 0.15).toFixed(2))))} className="p-1.5 rounded-lg hover:bg-white/10" title="放大">
          <ZoomIn className="w-4 h-4" />
        </button>
        <button onClick={() => setZoom((z) => Math.max(0.65, Number((z - 0.15).toFixed(2))))} className="p-1.5 rounded-lg hover:bg-white/10" title="缩小">
          <ZoomOut className="w-4 h-4" />
        </button>
        <button
          onClick={() => {
            setZoom(1.0);
            setTilt(0.88);
            setYawOffset(0.22);
          }}
          className="p-1.5 rounded-lg hover:bg-white/10"
          title="复位 3D 视角"
        >
          <RotateCcw className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* 3D Physical Spiral Galaxy Canvas */}
      <div
        ref={containerRef}
        className="relative h-[660px] w-full overflow-hidden cursor-grab active:cursor-grabbing select-none"
        onWheel={(e) => {
          e.preventDefault();
          setZoom((z) => Math.max(0.65, Math.min(1.65, Number((z - e.deltaY * 0.0008).toFixed(2)))));
        }}
        onMouseDown={(e) => {
          dragRef.current = {
            active: true,
            moved: false,
            sx: e.clientX,
            sy: e.clientY,
            startYaw: yawRef.current,
            startTilt: tiltRef.current,
          };
        }}
        onMouseMove={(e) => {
          if (dragRef.current.active) {
            const dx = e.clientX - dragRef.current.sx;
            const dy = e.clientY - dragRef.current.sy;
            if (Math.hypot(dx, dy) > 4) dragRef.current.moved = true;
            setYawOffset(dragRef.current.startYaw + dx * 0.005);
            setTilt(Math.max(0.22, Math.min(1.38, dragRef.current.startTilt + dy * 0.004)));
            return;
          }
          const hit = hitTest(e.clientX, e.clientY);
          if (hit) {
            setHoveredId(hit.planet.id);
            setHoverScreen({ x: hit.sx, y: hit.sy });
          } else if (hoveredRef.current !== null) {
            setHoveredId(null);
            setHoverScreen(null);
          }
        }}
        onMouseUp={(e) => {
          const wasMoved = dragRef.current.moved;
          dragRef.current.active = false;
          if (!wasMoved) {
            const hit = hitTest(e.clientX, e.clientY);
            if (hit) onEnterPlanet(hit.planet);
          }
        }}
        onMouseLeave={() => {
          dragRef.current.active = false;
          setHoveredId(null);
          setHoverScreen(null);
        }}
      >
        <canvas
          ref={canvasRef}
          className={`w-full h-full block ${hoveredId ? 'cursor-pointer' : ''}`}
        />

        {/* Crisp Light Telemetry Popover Card on Star Hover */}
        {hoveredPlanet && hoverScreen && (
          <motion.div
            initial={{ opacity: 0, scale: 0.94, y: 6 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            style={{
              left: Math.min((containerRef.current?.clientWidth || 1100) - 310, Math.max(20, hoverScreen.x + 22)),
              top: Math.min(475, Math.max(58, hoverScreen.y - 72)),
            }}
            className="pointer-events-none absolute z-30 w-[290px] rounded-2xl bg-white/97 border border-slate-200 shadow-2xl p-4 text-slate-900"
          >
            <div className="flex items-center justify-between gap-2">
              <span
                className={`text-[10px] font-mono font-bold px-2 py-0.5 rounded-full border ${
                  BADGE_CLS[hoveredPlanet.accent] || BADGE_CLS.sky
                }`}
              >
                {hoveredPlanet.constellation_label}
              </span>
              <span className="text-[10px] font-mono font-semibold text-sky-700">
                {hoveredPlanet.kind === 'benchmark' ? 'UniClean' : 'LIVE API'}
              </span>
            </div>
            <div className="text-sm font-bold text-slate-900 mt-2">{hoveredPlanet.title}</div>
            <p className="text-xs text-slate-500 mt-0.5 leading-relaxed">{hoveredPlanet.subtitle}</p>
            <div className="flex flex-wrap gap-1 mt-2.5">
              {hoveredPlanet.raw_traps.map((t) => (
                <span key={t} className="text-[10px] px-2 py-0.5 rounded-full bg-rose-50 text-rose-700 border border-rose-200 font-medium">
                  {t}
                </span>
              ))}
            </div>
            <div className="mt-3 pt-2 border-t border-slate-100 flex items-center justify-between text-[11px] font-semibold text-sky-700">
              <span className="flex items-center gap-1">
                <Sparkles className="w-3 h-3" /> {sharedCount} 颗恒星共享记忆
              </span>
              <span>点击跃迁进入 →</span>
            </div>
          </motion.div>
        )}
      </div>

      {/* Bottom Spiral Arm Legend */}
      <div className="px-5 py-2.5 bg-[#050814] border-t border-white/10 flex flex-wrap items-center justify-between gap-3 text-[11px] text-slate-300 font-mono">
        <div className="flex flex-wrap items-center gap-4">
          <span className="flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-amber-300 shadow-[0_0_6px_#FBBF24]" /> 旋臂 I · 金融市场
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-sky-400 shadow-[0_0_6px_#38BDF8]" /> 旋臂 II · 地球气候
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-indigo-400 shadow-[0_0_6px_#818CF8]" /> 旋臂 III · 开放科学
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-violet-400 shadow-[0_0_6px_#C084FC]" /> 旋臂 IV · 文娱生活
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-emerald-400 shadow-[0_0_6px_#34D399]" /> 旋臂 V · UniClean 基准
          </span>
        </div>
        <span className="text-slate-400">
          5-Arm Grand-Design Spiral · 6,200 Stars · Tilt {Math.round((tilt * 180) / Math.PI)}° · {Math.round(zoom * 100)}%
        </span>
      </div>
    </div>
  );
};
