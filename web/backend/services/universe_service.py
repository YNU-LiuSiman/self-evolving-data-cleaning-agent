"""Public-APIs Resource Universe service: 18 verified free no-key APIs + 7 UniClean planets + arbitrary URL fetch.

Strictly 100% authentic raw data (ZERO fake dirty noise injected!). Automatically audits genuine raw issues
(nulls, HTML tags, Unix ms timestamps, stringified numbers, nested structures) and prepares ECharts specs.
"""
from __future__ import annotations

import json
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import pandas as pd

from project.benchmark import adapter
from project.memory.schemas import utc_now_iso
from web.backend.security_guard import safe_urlopen, validate_public_http_url
from web.backend.workspace import UPLOADS_DIR, WEB_DATA_DIR, ensure_workspace

API_CACHE_DIR = WEB_DATA_DIR / "api_cache"
BUNDLED_SNAPSHOT_DIR = Path(__file__).resolve().parents[1] / "snapshots"

# 18 verified live no-key public-apis + 7 UniClean benchmark planets = 25 planets (+ Custom URL/CSV wormhole!)
PLANET_CATALOG: list[dict[str, Any]] = [
    # ---- Constellation 1: 金融市场星域 (Finance & Markets) ----
    {
        "id": "api_binance_btc",
        "kind": "public_api",
        "constellation": "finance",
        "constellation_label": "金融市场星域",
        "title": "Binance BTC/USDT 实时 K 线",
        "subtitle": "最近 45 天真实日 K 线 OHLCV 与成交量",
        "provider": "Binance Public API",
        "url": "https://api.binance.com/api/v3/klines?symbol=BTCUSDT&interval=1d&limit=45",
        "chart_type": "kline",
        "accent": "amber",
        "orbit": {"ring": 1, "angle": 18},
        "raw_traps": ["毫秒级 Unix 时间戳", "高精度字符串数值 (8位尾零)"],
        "shared_memory_tags": ["numeric_format", "timestamp"],
    },
    {
        "id": "api_coingecko_markets",
        "kind": "public_api",
        "constellation": "finance",
        "constellation_label": "金融市场星域",
        "title": "CoinGecko 全球币市排行",
        "subtitle": "Top 25 加密资产实时市值、24h 涨跌幅与流通量",
        "provider": "CoinGecko API",
        "url": "https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&order=market_cap_desc&per_page=25&page=1",
        "chart_type": "finance_bar",
        "accent": "amber",
        "orbit": {"ring": 2, "angle": 42},
        "raw_traps": ["部分币种 max_supply 为 null", "极值大数与小数混排"],
        "shared_memory_tags": ["missing_null", "numeric_format"],
    },
    {
        "id": "api_frankfurter_fx",
        "kind": "public_api",
        "constellation": "finance",
        "constellation_label": "金融市场星域",
        "title": "Frankfurter 全球外汇走势",
        "subtitle": "欧洲央行近 30 天 USD 兑 CNY/EUR/JPY 汇率",
        "provider": "Frankfurter ECB",
        "url": "https://api.frankfurter.app/2025-11-10..2025-12-10?from=USD&to=CNY,EUR,JPY,GBP",
        "chart_type": "timeseries",
        "accent": "amber",
        "orbit": {"ring": 3, "angle": 64},
        "raw_traps": ["双层嵌套日期字典结构", "节假日交易日缺失断档"],
        "shared_memory_tags": ["timestamp", "numeric_format"],
    },
    {
        "id": "api_worldbank_gdp",
        "kind": "public_api",
        "constellation": "finance",
        "constellation_label": "金融市场星域",
        "title": "世界银行大国 GDP 脉搏",
        "subtitle": "中/美/日/德/英历年宏观 GDP 指标",
        "provider": "World Bank Open Data",
        "url": "https://data360api.worldbank.org/data360/data?DATABASE_ID=WB_WDI&INDICATOR=WB_WDI_NY_GDP_MKTP_CD&REF_AREA=CHN,USA,JPN,DEU,GBR&TIME_PERIOD=2017,2018,2019,2020,2021,2022,2023,2024,2025",
        "chart_type": "trend_scatter",
        "accent": "amber",
        "orbit": {"ring": 3, "angle": 25},
        "raw_traps": ["双元素非标准 JSON 数组", "最新年份指标为 null"],
        "shared_memory_tags": ["missing_null", "numeric_format"],
    },

    # ---- Constellation 2: 地球气候星域 (Earth & Climate) ----
    {
        "id": "api_openmeteo_weather",
        "kind": "public_api",
        "constellation": "earth",
        "constellation_label": "地球气候星域",
        "title": "Open-Meteo 实时逐小时天气",
        "subtitle": "昆明未来 72h 温度、湿度、风速可拖动跳动曲线",
        "provider": "Open-Meteo",
        "url": "https://api.open-meteo.com/v1/forecast?latitude=25.04&longitude=102.71&hourly=temperature_2m,relative_humidity_2m,wind_speed_10m&forecast_days=3",
        "chart_type": "timeseries",
        "accent": "sky",
        "orbit": {"ring": 1, "angle": 92},
        "raw_traps": ["列式平行数组需转置", "ISO 时间串含 T 分隔符"],
        "shared_memory_tags": ["timestamp", "numeric_format"],
    },
    {
        "id": "api_openmeteo_aqi",
        "kind": "public_api",
        "constellation": "earth",
        "constellation_label": "地球气候星域",
        "title": "全球空气质量 AQI 实时监测",
        "subtitle": "48 小时 PM2.5 / PM10 / 美标 AQI 实时波动",
        "provider": "Open-Meteo Air Quality",
        "url": "https://air-quality-api.open-meteo.com/v1/air-quality?latitude=25.04&longitude=102.71&hourly=pm10,pm2_5,us_aqi&forecast_days=2",
        "chart_type": "timeseries",
        "accent": "sky",
        "orbit": {"ring": 2, "angle": 116},
        "raw_traps": ["部分时段监测读数为 null", "多单位指标需对齐"],
        "shared_memory_tags": ["missing_null", "timestamp"],
    },
    {
        "id": "api_usgs_earthquakes",
        "kind": "public_api",
        "constellation": "earth",
        "constellation_label": "地球气候星域",
        "title": "USGS 全球 24h 实时地震",
        "subtitle": "全球最新真实地震经纬度、震级与震源深度气泡图",
        "provider": "USGS GeoJSON",
        "url": "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson",
        "chart_type": "geo_bubble",
        "accent": "sky",
        "orbit": {"ring": 1, "angle": 138},
        "raw_traps": ["毫秒时间戳", "felt/cdi/mmi 大量 null", "非结构化地名距离串"],
        "shared_memory_tags": ["missing_null", "timestamp", "free_text"],
    },
    {
        "id": "api_restcountries",
        "kind": "public_api",
        "constellation": "earth",
        "constellation_label": "地球气候星域",
        "title": "REST Countries 亚洲国家画像",
        "subtitle": "人口规模、国土面积与首都地理分布",
        "provider": "REST Countries",
        "url": "https://www.apicountries.com/region/asia",
        "chart_type": "trend_scatter",
        "accent": "sky",
        "orbit": {"ring": 3, "angle": 154},
        "raw_traps": ["深层嵌套 name/capital 列表", "少数地区缺失首都字段"],
        "shared_memory_tags": ["missing_null", "free_text"],
    },

    # ---- Constellation 3: 开放科学星域 (Open Science & Tech) ----
    {
        "id": "api_openalex_papers",
        "kind": "public_api",
        "constellation": "science",
        "constellation_label": "开放科学星域",
        "title": "OpenAlex 开放学术论文库",
        "subtitle": "Data Cleaning & AI Agent 真实论文被引排行与年份分布",
        "provider": "OpenAlex",
        "url": "https://api.openalex.org/works?search=data+cleaning+agent&per-page=25",
        "chart_type": "trend_scatter",
        "accent": "indigo",
        "orbit": {"ring": 1, "angle": 184},
        "raw_traps": ["部分论文 DOI/期刊名为 null", "标题偶含 HTML 实体/标签"],
        "shared_memory_tags": ["missing_null", "free_text", "html_tags"],
    },
    {
        "id": "api_arxiv_llm",
        "kind": "public_api",
        "constellation": "science",
        "constellation_label": "开放科学星域",
        "title": "arXiv 最新大模型预印本",
        "subtitle": "实时拉取 Atom XML 论文流（LLM Agent 最新投稿）",
        "provider": "arXiv API",
        "url": "https://export.arxiv.org/api/query?search_query=all:llm+agent&max_results=20",
        "chart_type": "trend_scatter",
        "accent": "indigo",
        "orbit": {"ring": 2, "angle": 204},
        "raw_traps": ["原始 XML 换行符与多余空白", "UTC ISO 时间戳"],
        "shared_memory_tags": ["free_text", "timestamp"],
    },
    {
        "id": "api_github_repos",
        "kind": "public_api",
        "constellation": "science",
        "constellation_label": "开放科学星域",
        "title": "GitHub 数据清洗开源热仓",
        "subtitle": "Stars vs Forks 散点图与编程语言生态分布",
        "provider": "GitHub Search API",
        "url": "https://api.github.com/search/repositories?q=data+cleaning+stars:>300&per_page=20",
        "chart_type": "trend_scatter",
        "accent": "indigo",
        "orbit": {"ring": 2, "angle": 226},
        "raw_traps": ["language/license 为 null", "简介含 Emoji 与自由文本"],
        "shared_memory_tags": ["missing_null", "free_text"],
    },
    {
        "id": "api_hackernews_top",
        "kind": "public_api",
        "constellation": "science",
        "constellation_label": "开放科学星域",
        "title": "HackerNews 实时极客热榜",
        "subtitle": "当前全球科技热点得分与评论热度对比",
        "provider": "HackerNews Firebase",
        "url": "https://hacker-news.firebaseio.com/v0/topstories.json",
        "chart_type": "trend_scatter",
        "accent": "indigo",
        "orbit": {"ring": 3, "angle": 196},
        "raw_traps": ["Unix 秒级时间戳", "Ask HN 帖子无外链 url (null)"],
        "shared_memory_tags": ["missing_null", "timestamp"],
    },
    {
        "id": "api_nobel_prizes",
        "kind": "public_api",
        "constellation": "science",
        "constellation_label": "开放科学星域",
        "title": "诺贝尔奖百年档案库",
        "subtitle": "历届获奖学科、奖金数额与获奖年份趋势",
        "provider": "Nobel Prize API",
        "url": "https://api.nobelprize.org/2.1/nobelPrizes?limit=30",
        "chart_type": "radar_media",
        "accent": "indigo",
        "orbit": {"ring": 3, "angle": 244},
        "raw_traps": ["多语言嵌套字典", "部分年份缺失获奖者记录"],
        "shared_memory_tags": ["missing_null", "free_text"],
    },

    # ---- Constellation 4: 文娱生活星域 (Culture & Fun) ----
    {
        "id": "api_pokeapi_dex",
        "kind": "public_api",
        "constellation": "culture",
        "constellation_label": "文娱生活星域",
        "title": "PokeAPI 宝可梦六维图鉴",
        "subtitle": "经典宝可梦 HP/攻击/防御/速度六维雷达与属性分析",
        "provider": "PokéAPI",
        "url": "https://pokeapi.co/api/v2/pokemon?limit=12",
        "chart_type": "radar_media",
        "accent": "violet",
        "orbit": {"ring": 1, "angle": 272},
        "raw_traps": ["身高/体重采用十分米/百克非标准单位", "第二属性为空 null"],
        "shared_memory_tags": ["missing_null", "numeric_format"],
    },
    {
        "id": "api_tvmaze_shows",
        "kind": "public_api",
        "constellation": "culture",
        "constellation_label": "文娱生活星域",
        "title": "TVMaze 全球热门剧集库",
        "subtitle": "剧集评分分布、类型玫瑰图与真实 HTML 简介清洗",
        "provider": "TVMaze API",
        "url": "https://api.tvmaze.com/shows?page=0",
        "chart_type": "radar_media",
        "accent": "violet",
        "orbit": {"ring": 2, "angle": 292},
        "raw_traps": ["summary 字段原生混杂 <p><b> HTML 标签", "部分剧集评分/频道为 null"],
        "shared_memory_tags": ["html_tags", "missing_null", "free_text"],
    },
    {
        "id": "api_openbrewery",
        "kind": "public_api",
        "constellation": "culture",
        "constellation_label": "文娱生活星域",
        "title": "OpenBreweryDB 全球精酿酒厂",
        "subtitle": "真实酒厂经纬度、类型与邮编（呼应 Beers 基准！）",
        "provider": "Open Brewery DB",
        "url": "https://api.openbrewerydb.org/v1/breweries?per_page=30",
        "chart_type": "geo_bubble",
        "accent": "violet",
        "orbit": {"ring": 2, "angle": 314},
        "raw_traps": ["大量 phone/website/经纬度原生 null", "邮编格式长短不一"],
        "shared_memory_tags": ["missing_null", "free_text"],
    },
    {
        "id": "api_themealdb",
        "kind": "public_api",
        "constellation": "culture",
        "constellation_label": "文娱生活星域",
        "title": "TheMealDB 全球美食食谱",
        "subtitle": "各国菜系分布与原生混乱计量单位字段",
        "provider": "TheMealDB",
        "url": "https://www.themealdb.com/api/json/v1/1/search.php?s=chicken",
        "chart_type": "radar_media",
        "accent": "violet",
        "orbit": {"ring": 3, "angle": 284},
        "raw_traps": ["配料计量混杂 '1 cup' / '200g' / 'to taste'", "空串 '' 与 null 混用"],
        "shared_memory_tags": ["missing_null", "numeric_format", "free_text"],
    },
    {
        "id": "api_wikipedia_featured",
        "kind": "public_api",
        "constellation": "culture",
        "constellation_label": "文娱生活星域",
        "title": "Wikipedia 百科热点流",
        "subtitle": "维基百科精选阅读榜与知识摘要字段",
        "provider": "Wikimedia REST",
        "url": "https://en.wikipedia.org/api/rest_v1/feed/featured/2025/12/01",
        "chart_type": "trend_scatter",
        "accent": "violet",
        "orbit": {"ring": 3, "angle": 328},
        "raw_traps": ["长自由文本摘要", "部分条目缺少缩略图/描述字段"],
        "shared_memory_tags": ["missing_null", "free_text"],
    },

    # ---- Constellation 5: 学术清洗基准星域 (UniClean Benchmarks) ----
    {
        "id": "flights_2",
        "kind": "benchmark",
        "constellation": "benchmark",
        "constellation_label": "UniClean 学术基准",
        "title": "Flights 2%（无 FD · 硬门控代表）",
        "subtitle": "2,376 行航班时刻表，验证 Stage-1 自动拦截 FD 技能（P=0.830）",
        "provider": "UniClean Benchmark",
        "chart_type": "benchmark_bar",
        "accent": "emerald",
        "orbit": {"ring": 1, "angle": 344},
        "raw_traps": ["empty 缺失哨兵", "时间格式混杂"],
        "shared_memory_tags": ["timestamp", "missing_null"],
    },
    {
        "id": "beers_2",
        "kind": "benchmark",
        "constellation": "benchmark",
        "constellation_label": "UniClean 学术基准",
        "title": "Beers 2%（有 FD · 异构单位列）",
        "subtitle": "含 brewery_id→brewery_name FD 与 abv/ibu/ounces 单位列",
        "provider": "UniClean Benchmark",
        "chart_type": "benchmark_bar",
        "accent": "emerald",
        "orbit": {"ring": 2, "angle": 354},
        "raw_traps": ["单位混杂 (12 oz.)", "FD 冲突与缺失"],
        "shared_memory_tags": ["numeric_format", "missing_null"],
    },
    {
        "id": "hospital_0.5",
        "kind": "benchmark",
        "constellation": "benchmark",
        "constellation_label": "UniClean 学术基准",
        "title": "Hospital 0.5%（多 FD 验证基准）",
        "subtitle": "医院记录表，4 条零提示记忆验证集 ΔEDR +2.07~+4.53",
        "provider": "UniClean Benchmark",
        "chart_type": "benchmark_bar",
        "accent": "emerald",
        "orbit": {"ring": 2, "angle": 12},
        "raw_traps": ["拼写错字 (x 替换)", "多 FD 依赖缺失"],
        "shared_memory_tags": ["missing_null", "free_text"],
    },
    {
        "id": "tax1k_2",
        "kind": "benchmark",
        "constellation": "benchmark",
        "constellation_label": "UniClean 学术基准",
        "title": "Tax 1k 2%（高收益正 EDR）",
        "subtitle": "税务表，记忆组取得 EDR +0.550 / Precision 0.905",
        "provider": "UniClean Benchmark",
        "chart_type": "benchmark_bar",
        "accent": "emerald",
        "orbit": {"ring": 3, "angle": 340},
        "raw_traps": ["州/邮编 FD 依赖", "高错率混合脏值"],
        "shared_memory_tags": ["missing_null", "numeric_format"],
    },
    {
        "id": "soccer1k_2",
        "kind": "benchmark",
        "constellation": "benchmark",
        "constellation_label": "UniClean 学术基准",
        "title": "Soccer 1k 2%（高精度仅 3 误改）",
        "subtitle": "球员表，记忆组取得 Precision 0.973 / 仅 3 误改",
        "provider": "UniClean Benchmark",
        "chart_type": "benchmark_bar",
        "accent": "emerald",
        "orbit": {"ring": 3, "angle": 356},
        "raw_traps": ["俱乐部/场馆 FD 映射", "类别拼写变体"],
        "shared_memory_tags": ["missing_null", "free_text"],
    },
    {
        "id": "rayyan_2",
        "kind": "benchmark",
        "constellation": "benchmark",
        "constellation_label": "UniClean 学术基准",
        "title": "Rayyan 2%（零接触跨域留出域）",
        "subtitle": "学术文献表，journal_title 误改 ↓99.4%（35.5 → 0.2）",
        "provider": "UniClean Benchmark",
        "chart_type": "benchmark_bar",
        "accent": "emerald",
        "orbit": {"ring": 2, "angle": 334},
        "raw_traps": ["自由文本期刊名", "异构 ISSN 与时间列"],
        "shared_memory_tags": ["free_text", "timestamp"],
    },
    {
        "id": "beers_1.5",
        "kind": "benchmark",
        "constellation": "benchmark",
        "constellation_label": "UniClean 学术基准",
        "title": "Beers 1.5%（零误改标杆）",
        "subtitle": "未见错率表，记忆 B 组达成 Precision 1.000（0 误改）",
        "provider": "UniClean Benchmark",
        "chart_type": "benchmark_bar",
        "accent": "emerald",
        "orbit": {"ring": 3, "angle": 6},
        "raw_traps": ["异构单位列保护", "FD 众数仅补缺失"],
        "shared_memory_tags": ["numeric_format", "missing_null"],
    },
]

PLANET_BY_ID = {p["id"]: p for p in PLANET_CATALOG}


def _http_get_json(url: str, timeout: int = 8) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "CleanVault-DataVerse/2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _http_get_text(url: str, timeout: int = 8) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "CleanVault-DataVerse/2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _extract_rows_for_planet(planet: dict[str, Any]) -> list[dict[str, Any]]:
    pid = planet["id"]
    url = planet["url"]

    if pid == "api_binance_btc":
        raw = _http_get_json(url)
        return [
            {
                "index": str(i),
                "open_time_ms": str(r[0]),
                "open": str(r[1]),
                "high": str(r[2]),
                "low": str(r[3]),
                "close": str(r[4]),
                "volume": str(r[5]),
                "trades_count": str(r[8]),
            }
            for i, r in enumerate(raw)
        ]

    if pid == "api_coingecko_markets":
        raw = _http_get_json(url)
        return [
            {
                "index": str(i),
                "symbol": str(r.get("symbol", "")).upper(),
                "name": str(r.get("name", "")),
                "current_price": str(r.get("current_price", "")),
                "market_cap": str(r.get("market_cap", "")),
                "price_change_24h_pct": str(r.get("price_change_percentage_24h")),
                "max_supply": "empty" if r.get("max_supply") is None else str(r.get("max_supply")),
                "last_updated": str(r.get("last_updated", "")),
            }
            for i, r in enumerate(raw)
        ]

    if pid == "api_frankfurter_fx":
        raw = _http_get_json(url)
        rates = raw.get("rates") or {}
        rows = []
        for i, (dt, vals) in enumerate(sorted(rates.items())):
            rows.append(
                {
                    "index": str(i),
                    "date": dt,
                    "CNY": str(vals.get("CNY", "empty")),
                    "EUR": str(vals.get("EUR", "empty")),
                    "JPY": str(vals.get("JPY", "empty")),
                    "GBP": str(vals.get("GBP", "empty")),
                }
            )
        return rows

    if pid == "api_worldbank_gdp":
        raw = _http_get_json(url, timeout=12)
        if isinstance(raw, dict) and isinstance(raw.get("value"), list):
            name_map = {
                "CHN": "China",
                "USA": "United States",
                "JPN": "Japan",
                "DEU": "Germany",
                "GBR": "United Kingdom",
            }
            entries = sorted(
                raw["value"],
                key=lambda r: (str(r.get("TIME_PERIOD") or ""), str(r.get("REF_AREA") or "")),
                reverse=True,
            )
            return [
                {
                    "index": str(i),
                    "country": name_map.get(str(r.get("REF_AREA") or ""), str(r.get("REF_AREA") or "")),
                    "iso3": str(r.get("REF_AREA") or ""),
                    "year": str(r.get("TIME_PERIOD") or ""),
                    "gdp_usd": "empty" if r.get("OBS_VALUE") in (None, "") else str(r.get("OBS_VALUE")),
                }
                for i, r in enumerate(entries)
            ]
        entries = raw[1] if isinstance(raw, list) and len(raw) > 1 else []
        return [
            {
                "index": str(i),
                "country": str((r.get("country") or {}).get("value", "")),
                "iso3": str(r.get("countryiso3code", "")),
                "year": str(r.get("date", "")),
                "gdp_usd": "empty" if r.get("value") is None else str(r.get("value")),
            }
            for i, r in enumerate(entries)
        ]

    if pid == "api_openmeteo_weather":
        raw = _http_get_json(url)
        h = raw.get("hourly") or {}
        ts = h.get("time") or []
        temps = h.get("temperature_2m") or []
        hums = h.get("relative_humidity_2m") or []
        winds = h.get("wind_speed_10m") or []
        return [
            {
                "index": str(i),
                "time": str(ts[i]),
                "temperature_c": "empty" if i >= len(temps) or temps[i] is None else str(temps[i]),
                "humidity_pct": "empty" if i >= len(hums) or hums[i] is None else str(hums[i]),
                "wind_kmh": "empty" if i >= len(winds) or winds[i] is None else str(winds[i]),
            }
            for i in range(len(ts))
        ]

    if pid == "api_openmeteo_aqi":
        raw = _http_get_json(url)
        h = raw.get("hourly") or {}
        ts = h.get("time") or []
        pm10 = h.get("pm10") or []
        pm25 = h.get("pm2_5") or []
        aqi = h.get("us_aqi") or []
        return [
            {
                "index": str(i),
                "time": str(ts[i]),
                "pm2_5": "empty" if i >= len(pm25) or pm25[i] is None else str(pm25[i]),
                "pm10": "empty" if i >= len(pm10) or pm10[i] is None else str(pm10[i]),
                "us_aqi": "empty" if i >= len(aqi) or aqi[i] is None else str(aqi[i]),
            }
            for i in range(len(ts))
        ]

    if pid == "api_usgs_earthquakes":
        raw = _http_get_json(url)
        feats = (raw.get("features") or [])[:40]
        rows = []
        for i, f in enumerate(feats):
            p = f.get("properties") or {}
            coords = (f.get("geometry") or {}).get("coordinates") or [None, None, None]
            rows.append(
                {
                    "index": str(i),
                    "place": str(p.get("place") or "empty"),
                    "mag": "empty" if p.get("mag") is None else str(p.get("mag")),
                    "time_ms": str(p.get("time") or "empty"),
                    "longitude": "empty" if coords[0] is None else str(coords[0]),
                    "latitude": "empty" if coords[1] is None else str(coords[1]),
                    "depth_km": "empty" if coords[2] is None else str(coords[2]),
                    "felt_reports": "empty" if p.get("felt") is None else str(p.get("felt")),
                }
            )
        return rows

    if pid == "api_restcountries":
        raw = _http_get_json(url, timeout=12)
        if not isinstance(raw, list):
            raise ValueError("Unexpected REST Countries payload")
        rows = []
        for i, c in enumerate(raw[:35]):
            raw_cap = c.get("capital")
            if isinstance(raw_cap, list):
                cap = str(raw_cap[0]) if raw_cap else "empty"
            else:
                cap = str(raw_cap) if raw_cap else "empty"
            raw_name = c.get("name")
            cname = str((raw_name or {}).get("common", "")) if isinstance(raw_name, dict) else str(raw_name or "")
            rows.append(
                {
                    "index": str(i),
                    "code": str(c.get("alpha2Code") or c.get("cca2") or ""),
                    "name": cname,
                    "capital": cap,
                    "subregion": str(c.get("subregion") or "empty"),
                    "population": "empty" if c.get("population") is None else str(c.get("population")),
                    "area_km2": "empty" if c.get("area") is None else str(c.get("area")),
                }
            )
        return rows

    if pid == "api_openalex_papers":
        raw = _http_get_json(url)
        works = raw.get("results") or []
        return [
            {
                "index": str(i),
                "title": str(w.get("title") or "empty"),
                "year": str(w.get("publication_year") or "empty"),
                "cited_by_count": str(w.get("cited_by_count", 0)),
                "doi": str(w.get("doi") or "empty"),
                "venue": str((((w.get("primary_location") or {}).get("source") or {}).get("display_name")) or "empty"),
                "type": str(w.get("type") or "empty"),
            }
            for i, w in enumerate(works)
        ]

    if pid == "api_arxiv_llm":
        xml_txt = _http_get_text(url)
        root = ET.fromstring(xml_txt)
        ns = {"a": "http://www.w3.org/2005/Atom"}
        rows = []
        for i, entry in enumerate(root.findall("a:entry", ns)):
            title = (entry.findtext("a:title", default="", namespaces=ns) or "").strip()
            pub = (entry.findtext("a:published", default="", namespaces=ns) or "").strip()
            cat_el = entry.find("a:category", ns)
            cat = cat_el.attrib.get("term", "empty") if cat_el is not None else "empty"
            authors = [a.findtext("a:name", default="", namespaces=ns) for a in entry.findall("a:author", ns)]
            rows.append(
                {
                    "index": str(i),
                    "title": title,
                    "published": pub,
                    "primary_category": cat,
                    "author_count": str(len(authors)),
                    "first_author": authors[0] if authors else "empty",
                }
            )
        return rows

    if pid == "api_github_repos":
        raw = _http_get_json(url)
        items = raw.get("items") or []
        return [
            {
                "index": str(i),
                "full_name": str(r.get("full_name", "")),
                "language": str(r.get("language") or "empty"),
                "stars": str(r.get("stargazers_count", 0)),
                "forks": str(r.get("forks_count", 0)),
                "open_issues": str(r.get("open_issues_count", 0)),
                "updated_at": str(r.get("updated_at", "")),
                "description": str((r.get("description") or "empty"))[:140],
            }
            for i, r in enumerate(items)
        ]

    if pid == "api_hackernews_top":
        ids = (_http_get_json(url) or [])[:14]
        rows = []
        for i, sid in enumerate(ids):
            try:
                it = _http_get_json(f"https://hacker-news.firebaseio.com/v0/item/{sid}.json", timeout=4)
                rows.append(
                    {
                        "index": str(i),
                        "title": str(it.get("title") or "empty"),
                        "by": str(it.get("by") or "empty"),
                        "score": str(it.get("score", 0)),
                        "comments": str(it.get("descendants", 0)),
                        "time_unix": str(it.get("time", "empty")),
                        "url": str(it.get("url") or "empty"),
                    }
                )
            except Exception:
                continue
        return rows

    if pid == "api_nobel_prizes":
        raw = _http_get_json(url)
        prizes = raw.get("nobelPrizes") or []
        rows = []
        for i, p in enumerate(prizes):
            laur = p.get("laureates") or []
            first_name = "empty"
            if laur:
                first_name = (laur[0].get("knownName") or laur[0].get("orgName") or {}).get("en", "empty")
            rows.append(
                {
                    "index": str(i),
                    "year": str(p.get("awardYear", "")),
                    "category": str((p.get("category") or {}).get("en", "")),
                    "prize_amount": str(p.get("prizeAmount", "empty")),
                    "prize_adjusted": str(p.get("prizeAmountAdjusted", "empty")),
                    "laureate_count": str(len(laur)),
                    "lead_laureate": str(first_name),
                }
            )
        return rows

    if pid == "api_pokeapi_dex":
        raw = _http_get_json(url)
        results = (raw.get("results") or [])[:12]
        rows = []
        for i, item in enumerate(results):
            try:
                d = _http_get_json(item["url"], timeout=5)
                stats_map = {s["stat"]["name"]: s["base_stat"] for s in (d.get("stats") or [])}
                types = [t["type"]["name"] for t in (d.get("types") or [])]
                rows.append(
                    {
                        "index": str(i),
                        "name": str(d.get("name", "")),
                        "type_1": types[0] if len(types) > 0 else "empty",
                        "type_2": types[1] if len(types) > 1 else "empty",
                        "hp": str(stats_map.get("hp", 0)),
                        "attack": str(stats_map.get("attack", 0)),
                        "defense": str(stats_map.get("defense", 0)),
                        "sp_atk": str(stats_map.get("special-attack", 0)),
                        "sp_def": str(stats_map.get("special-defense", 0)),
                        "speed": str(stats_map.get("speed", 0)),
                        "height_dm": str(d.get("height", "")),
                        "weight_hg": str(d.get("weight", "")),
                    }
                )
            except Exception:
                continue
        return rows

    if pid == "api_tvmaze_shows":
        raw = _http_get_json(url)
        return [
            {
                "index": str(i),
                "name": str(s.get("name", "")),
                "language": str(s.get("language") or "empty"),
                "genre_1": (s.get("genres") or ["empty"])[0],
                "rating": "empty" if (s.get("rating") or {}).get("average") is None else str(s["rating"]["average"]),
                "runtime_min": "empty" if s.get("runtime") is None else str(s.get("runtime")),
                "premiered": str(s.get("premiered") or "empty"),
                "summary_raw": str(s.get("summary") or "empty")[:160],
            }
            for i, s in enumerate((raw or [])[:30])
        ]

    if pid == "api_openbrewery":
        raw = _http_get_json(url)
        return [
            {
                "index": str(i),
                "name": str(b.get("name", "")),
                "brewery_type": str(b.get("brewery_type") or "empty"),
                "city": str(b.get("city") or "empty"),
                "state": str(b.get("state_province") or b.get("state") or "empty"),
                "postal_code": str(b.get("postal_code") or "empty"),
                "phone": str(b.get("phone") or "empty"),
                "longitude": str(b.get("longitude") or "empty"),
                "latitude": str(b.get("latitude") or "empty"),
            }
            for i, b in enumerate(raw or [])
        ]

    if pid == "api_themealdb":
        raw = _http_get_json(url)
        meals = raw.get("meals") or []
        return [
            {
                "index": str(i),
                "meal": str(m.get("strMeal", "")),
                "category": str(m.get("strCategory") or "empty"),
                "area": str(m.get("strArea") or "empty"),
                "tags": str(m.get("strTags") or "empty"),
                "ingredient_1": str(m.get("strIngredient1") or "empty"),
                "measure_1": str(m.get("strMeasure1") or "empty"),
                "measure_2": str(m.get("strMeasure2") or "empty"),
                "measure_3": str(m.get("strMeasure3") or "empty"),
            }
            for i, m in enumerate(meals)
        ]

    if pid == "api_wikipedia_featured":
        raw = _http_get_json(url)
        articles = ((raw.get("mostread") or {}).get("articles") or [])[:25]
        return [
            {
                "index": str(i),
                "title": str(a.get("normalizedtitle") or a.get("title") or "empty"),
                "views": str(a.get("views", 0)),
                "rank": str(a.get("rank", i + 1)),
                "description": str(a.get("description") or "empty"),
                "timestamp": str(a.get("timestamp") or "empty"),
            }
            for i, a in enumerate(articles)
        ]

    raise ValueError(f"Unsupported public API planet: {pid}")


def audit_raw_data_health(df: pd.DataFrame) -> dict[str, Any]:
    """100% genuine raw data health diagnostics (zero synthetic/fake errors)."""
    total_cells = max(1, len(df) * max(1, len(df.columns) - (1 if "index" in df.columns else 0)))
    missing_cells = 0
    html_cells = 0
    unix_ts_cells = 0
    trailing_zero_cells = 0
    mixed_unit_cells = 0

    html_pat = re.compile(r"<[a-zA-Z][^>]*>")
    unix_pat = re.compile(r"^\d{10}(\d{3})?$")
    zero_pat = re.compile(r"^\d+\.\d*000$")
    unit_pat = re.compile(r"^\d+(\.\d+)?\s*[a-zA-Z%/°]+")

    issues: list[dict[str, Any]] = []
    for col in df.columns:
        if col == "index":
            continue
        s = df[col].astype(str)
        m_cnt = int(s.str.strip().str.lower().isin(["", "empty", "null", "none", "nan", "{null}", "n/a"]).sum())
        h_cnt = int(s.str.contains(html_pat, regex=True).sum())
        u_cnt = int(s.str.fullmatch(unix_pat).sum())
        z_cnt = int(s.str.fullmatch(zero_pat).sum())
        mu_cnt = int(s.str.match(unit_pat).sum())
        missing_cells += m_cnt
        html_cells += h_cnt
        unix_ts_cells += u_cnt
        trailing_zero_cells += z_cnt
        mixed_unit_cells += mu_cnt

    if missing_cells > 0:
        issues.append({"code": "MISSING_NULL", "label": f"真实空值 / 缺失字段：{missing_cells} 格", "count": missing_cells, "severity": "amber"})
    if html_cells > 0:
        issues.append({"code": "HTML_POLLUTION", "label": f"原始 HTML 标签污染：{html_cells} 格", "count": html_cells, "severity": "rose"})
    if unix_ts_cells > 0:
        issues.append({"code": "UNIX_TIMESTAMP", "label": f"未格式化 Unix 时间戳：{unix_ts_cells} 格", "count": unix_ts_cells, "severity": "indigo"})
    if trailing_zero_cells > 0:
        issues.append({"code": "STRING_PRECISION", "label": f"字符串冗余尾零数值：{trailing_zero_cells} 格", "count": trailing_zero_cells, "severity": "sky"})
    if mixed_unit_cells > 0:
        issues.append({"code": "MIXED_UNITS", "label": f"数值与单位混杂字段：{mixed_unit_cells} 格", "count": mixed_unit_cells, "severity": "amber"})

    problem_ratio = (missing_cells + html_cells * 2 + unix_ts_cells * 0.5 + trailing_zero_cells * 0.3 + mixed_unit_cells) / total_cells
    score = max(38, min(98, int(round(100 - problem_ratio * 115))))
    return {
        "health_score": score,
        "total_cells": total_cells,
        "missing_cells": missing_cells,
        "html_cells": html_cells,
        "unix_ts_cells": unix_ts_cells,
        "trailing_zero_cells": trailing_zero_cells,
        "mixed_unit_cells": mixed_unit_cells,
        "issues": issues,
    }


def _persist_planet_as_cleanable_dataset(planet: dict[str, Any], df: pd.DataFrame) -> None:
    """Register the fetched public API DataFrame under uploads/<planet_id> so CleaningAgent can clean it directly."""
    udir = UPLOADS_DIR / planet["id"]
    udir.mkdir(parents=True, exist_ok=True)
    dirty_path = udir / "dirty.csv"
    df.to_csv(dirty_path, index=False)
    meta = {
        "id": planet["id"],
        "source": "public_api",
        "title": planet["title"],
        "description": planet["subtitle"],
        "rows": int(len(df)),
        "cols": int(df.shape[1]),
        "has_fd": False,
        "fd_count": 0,
        "has_ground_truth": False,
        "dirty_path": str(dirty_path),
        "clean_path": None,
        "fd_rule_path": None,
        "created_at": utc_now_iso(),
    }
    (udir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def list_universe() -> dict[str, Any]:
    ensure_workspace()
    API_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    constellations = [
        {"id": "finance", "label": "金融市场星域", "accent": "amber", "desc": "K 线蜡烛图 · 涨跌排行 · 全球汇率与 GDP"},
        {"id": "earth", "label": "地球气候星域", "accent": "sky", "desc": "可拖动时序跳动曲线 · 实时地震经纬度气泡"},
        {"id": "science", "label": "开放科学星域", "accent": "indigo", "desc": "OpenAlex / arXiv 论文 · GitHub / HN 科技脉搏"},
        {"id": "culture", "label": "文娱生活星域", "accent": "violet", "desc": "宝可梦六维雷达 · 剧集 HTML 清洗 · 全球精酿与美食"},
        {"id": "benchmark", "label": "UniClean 学术基准", "accent": "emerald", "desc": "7 套标准脏数据基准 · 官方 EDR / Precision 评测"},
    ]
    # Also include user-uploaded custom datasets as planets!
    custom_planets = []
    for meta_p in sorted(UPLOADS_DIR.glob("upload_*/meta.json"), reverse=True):
        try:
            m = json.loads(meta_p.read_text(encoding="utf-8"))
            custom_planets.append(
                {
                    "id": m["id"],
                    "kind": "uploaded",
                    "constellation": "benchmark",
                    "constellation_label": "自定义数据源",
                    "title": m.get("title", m["id"]),
                    "subtitle": m.get("description", "用户上传 CSV"),
                    "provider": "User Upload",
                    "chart_type": "benchmark_bar",
                    "accent": "rose",
                    "orbit": {"ring": 1, "angle": 310},
                    "raw_traps": ["自定义真实数据"],
                    "shared_memory_tags": ["missing_null"],
                }
            )
        except Exception:
            continue

    return {
        "constellations": constellations,
        "planets": PLANET_CATALOG + custom_planets,
        "total_planets": len(PLANET_CATALOG) + len(custom_planets),
    }


def fetch_planet_data(planet_id: str, force_live: bool = False) -> dict[str, Any]:
    """Fetch 100% genuine data for any public API planet, benchmark planet, or uploaded CSV."""
    ensure_workspace()
    API_CACHE_DIR.mkdir(parents=True, exist_ok=True)

    planet = PLANET_BY_ID.get(planet_id)
    if planet is None:
        # Check custom upload
        meta_p = UPLOADS_DIR / planet_id / "meta.json"
        if meta_p.exists():
            meta = json.loads(meta_p.read_text(encoding="utf-8"))
            df = adapter.load_csv_raw(Path(meta["dirty_path"]))
            task = adapter.Task(
                task_id=planet_id,
                dataset="custom_upload",
                variant="user",
                dirty_path=Path(meta["dirty_path"]),
                clean_path=Path(meta["clean_path"]) if meta.get("clean_path") else Path(meta["dirty_path"]),
                fd_rule_path=Path(meta["fd_rule_path"]) if meta.get("fd_rule_path") else None,
                error_types=["MV", "FI", "VAD", "T"],
            )
            feats = adapter.extract_table_features(df, task)
            return {
                "planet": {
                    "id": planet_id,
                    "kind": "uploaded",
                    "title": meta.get("title", planet_id),
                    "subtitle": meta.get("description", ""),
                    "provider": "User Upload",
                    "chart_type": "benchmark_bar",
                    "accent": "rose",
                },
                "fetch_status": "UPLOADED",
                "fetched_at": meta.get("created_at", utc_now_iso()),
                "latency_ms": 0,
                "columns": list(df.columns),
                "rows": df.head(60).to_dict(orient="records"),
                "total_rows": int(len(df)),
                "table_features": feats,
                "health": audit_raw_data_health(df),
            }
        raise KeyError(f"Unknown planet: {planet_id}")

    if planet["kind"] == "benchmark":
        t0 = time.time()
        task = adapter.get_task(planet_id)
        df = adapter.load_dirty(task)
        feats = adapter.extract_table_features(df, task)
        return {
            "planet": planet,
            "fetch_status": "BENCHMARK",
            "fetched_at": utc_now_iso(),
            "latency_ms": int((time.time() - t0) * 1000),
            "columns": list(df.columns),
            "rows": df.head(60).to_dict(orient="records"),
            "total_rows": int(len(df)),
            "table_features": feats,
            "health": audit_raw_data_health(df),
        }

    # Public API live fetch + honest snapshot fallback
    cache_path = API_CACHE_DIR / f"{planet_id}.json"
    t0 = time.time()
    fetch_status = "LIVE"
    rows: list[dict[str, Any]] = []
    fetched_at = utc_now_iso()
    try:
        rows = _extract_rows_for_planet(planet)
        if not rows:
            raise ValueError("Empty response from API")
        cache_path.write_text(
            json.dumps({"fetched_at": fetched_at, "rows": rows}, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception as exc:
        bundled_path = BUNDLED_SNAPSHOT_DIR / f"{planet_id}.json"
        fallback_path = cache_path if cache_path.exists() else (bundled_path if bundled_path.exists() else None)
        if fallback_path is not None:
            cached = json.loads(fallback_path.read_text(encoding="utf-8"))
            rows = cached.get("rows") or []
            fetched_at = cached.get("fetched_at", fetched_at)
            fetch_status = "SNAPSHOT"
        else:
            raise RuntimeError(f"Live API fetch failed ({planet['provider']}): {exc}")

    latency_ms = int((time.time() - t0) * 1000)
    df = pd.DataFrame(rows).astype(str)
    _persist_planet_as_cleanable_dataset(planet, df)

    task = adapter.Task(
        task_id=planet_id,
        dataset=planet["constellation"],
        variant="live_api",
        dirty_path=UPLOADS_DIR / planet_id / "dirty.csv",
        clean_path=UPLOADS_DIR / planet_id / "dirty.csv",
        fd_rule_path=None,
        error_types=["MV", "FI", "T"],
    )
    feats = adapter.extract_table_features(df, task)

    return {
        "planet": planet,
        "fetch_status": fetch_status,
        "fetched_at": fetched_at,
        "latency_ms": latency_ms,
        "columns": list(df.columns),
        "rows": rows[:60],
        "total_rows": len(rows),
        "table_features": feats,
        "health": audit_raw_data_health(df),
    }


def fetch_arbitrary_public_url(url: str, title: str = "") -> dict[str, Any]:
    """Fetch any user-pasted public JSON API URL (with strict SSRF IP firewall & 2MB cap)."""
    clean_url = validate_public_http_url(url, allow_local_freellmapi=False)
    req = urllib.request.Request(clean_url, headers={"User-Agent": "CleanVault-DataVerse/2.0"})
    with safe_urlopen(req, timeout=10, allow_local_freellmapi=False) as resp:
        raw_bytes = resp.read(2 * 1024 * 1024)
    raw = json.loads(raw_bytes.decode("utf-8", errors="replace"))
    records: list[dict[str, Any]] = []
    if isinstance(raw, list):
        records = [r for r in raw if isinstance(r, dict)][:50]
    elif isinstance(raw, dict):
        # Find first list of dicts inside JSON object
        for v in raw.values():
            if isinstance(v, list) and v and isinstance(v[0], dict):
                records = v[:50]
                break
        if not records:
            records = [raw]
    if not records:
        raise ValueError("Could not find tabular JSON records in the URL response")

    flat_rows = []
    for i, rec in enumerate(records):
        row: dict[str, str] = {"index": str(i)}
        for k, v in list(rec.items())[:12]:
            if v is None or v == "":
                row[str(k)] = "empty"
            elif isinstance(v, (dict, list)):
                row[str(k)] = json.dumps(v, ensure_ascii=False)[:120]
            else:
                row[str(k)] = str(v)
        flat_rows.append(row)

    df = pd.DataFrame(flat_rows).fillna("empty").astype(str)
    uid = f"upload_api_{int(time.time())}"
    udir = UPLOADS_DIR / uid
    udir.mkdir(parents=True, exist_ok=True)
    dirty_path = udir / "dirty.csv"
    df.to_csv(dirty_path, index=False)
    meta = {
        "id": uid,
        "source": "uploaded",
        "title": title.strip() or url.split("//", 1)[1].split("/", 1)[0],
        "description": f"自定义公开 API：{url[:80]}",
        "rows": int(len(df)),
        "cols": int(df.shape[1]),
        "has_fd": False,
        "fd_count": 0,
        "has_ground_truth": False,
        "dirty_path": str(dirty_path),
        "clean_path": None,
        "fd_rule_path": None,
        "created_at": utc_now_iso(),
    }
    (udir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta
