const TASK_ZH_MAP: Record<string, string> = {
  // 18 Public-APIs
  api_binance_btc: 'Binance 比特币 K 线',
  api_coingecko_markets: 'CoinGecko 币市排行',
  api_frankfurter_fx: 'Frankfurter 全球外汇',
  api_worldbank_gdp: '世界银行大国 GDP',
  api_openmeteo_weather: 'Open-Meteo 实时天气',
  api_openmeteo_aqi: '全球空气质量 AQI',
  api_usgs_earthquakes: 'USGS 全球地震',
  api_restcountries: '亚洲国家画像',
  api_openalex_papers: 'OpenAlex 学术论文',
  api_arxiv_llm: 'arXiv 大模型预印本',
  api_github_repos: 'GitHub 开源热仓',
  api_hackernews_top: 'HackerNews 极客热榜',
  api_nobel_prizes: '诺贝尔奖档案库',
  api_pokeapi_dex: '宝可梦六维图鉴',
  api_tvmaze_shows: 'TVMaze 热门剧集',
  api_openbrewery: '全球精酿酒厂',
  api_themealdb: '全球美食食谱',
  api_wikipedia_featured: '维基百科热点',

  // UniClean Benchmarks
  hospital_orig: '医院记录表 (原版)',
  'hospital_0.5': '医院记录表 (0.5%)',
  flights_orig: '航班时刻表 (原版)',
  'flights_0.5': '航班时刻表 (0.5%)',
  flights_2: '航班时刻表 (2%)',
  beers_orig: '精酿啤酒表 (原版)',
  'beers_0.5': '精酿啤酒表 (0.5%)',
  'beers_1.5': '精酿啤酒表 (1.5%)',
  beers_2: '精酿啤酒表 (2%)',
  'tax1k_0.5': '税务记录表 (0.5%)',
  tax1k_1: '税务记录表 (1%)',
  tax1k_2: '税务记录表 (2%)',
  'soccer1k_0.5': '球员数据表 (0.5%)',
  soccer1k_1: '球员数据表 (1%)',
  soccer1k_2: '球员数据表 (2%)',
  rayyan_orig: '学术文献表 Rayyan (原版)',
  rayyan_1: '学术文献表 Rayyan (1%)',
  rayyan_2: '学术文献表 Rayyan (2%)',
};

/** Return user-friendly Chinese label for any dataset / cleaning task ID. */
export function getTaskZhLabel(taskId: string | undefined | null): string {
  const key = (taskId || '').trim();
  if (!key) return '未知任务';
  if (TASK_ZH_MAP[key]) return TASK_ZH_MAP[key];
  if (key.startsWith('upload_')) return `用户上传 CSV (${key.slice(7, 13)})`;
  if (key.startsWith('custom_')) return `自定义公开接口 (${key.slice(7, 13)})`;
  return key;
}
