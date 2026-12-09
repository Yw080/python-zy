/* =============================================================================
   退货与履约风险驾驶舱 · 前端渲染与交互
   数据只来自 /api/*，不在浏览器里重复计算口径。
   ========================================================================== */
(function () {
  'use strict';

  const COLORS = {
    ink: '#101B2D',
    muted: '#5F7089',
    muted2: '#8A99AD',
    line: '#E3E9F2',
    grid: '#EDF1F7',
    blue900: '#0D2F5C',
    blue: '#1F5AA6',
    blue500: '#3D78BD',
    blue300: '#9BB9DA',
    blue100: '#E8F0FA',
    amber: '#B8761F',
    amberSoft: '#F6EAD7',
    rust: '#A9452F',
    teal: '#2C7A6B'
  };

  const state = {
    filters: { start: '', end: '', country: 'ALL', segment: 'ALL', bulk: 'exclude' },
    options: null,
    quality: null,
    data: null,
    charts: {},
    drawerChart: null,
    seq: 0,
    qualityRequested: false
  };

  const qs = (selector, root = document) => root.querySelector(selector);
  const qsa = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  /* ------------------------------------------------------------------ */
  /* 格式化                                                              */
  /* ------------------------------------------------------------------ */
  const intFmt = new Intl.NumberFormat('zh-CN');

  function int(value) {
    if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
    return intFmt.format(Math.round(Number(value)));
  }

  function money(value) {
    if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
    return '£' + intFmt.format(Math.round(Number(value)));
  }

  function money2(value) {
    if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
    return '£' + Number(value).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function moneyCompact(value) {
    const n = Number(value) || 0;
    const abs = Math.abs(n);
    if (abs >= 1e6) return '£' + (n / 1e6).toFixed(2) + 'M';
    if (abs >= 1e4) return '£' + (n / 1e3).toFixed(1) + 'K';
    if (abs >= 1e3) return '£' + (n / 1e3).toFixed(2) + 'K';
    return '£' + Math.round(n);
  }

  function pct(value, digits = 2) {
    if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
    return Number(value).toFixed(digits) + '%';
  }

  function esc(value) {
    return String(value === null || value === undefined ? '' : value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function truncate(text, length) {
    const value = String(text || '');
    return value.length > length ? value.slice(0, length) + '…' : value;
  }

  /* ------------------------------------------------------------------ */
  /* 日期（统一用 UTC，避免浏览器时区导致日期偏移）                      */
  /* ------------------------------------------------------------------ */
  function parseISO(value) {
    const parts = String(value).split('-').map(Number);
    return new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
  }

  function iso(date) {
    return date.toISOString().slice(0, 10);
  }

  function addDays(isoDate, days) {
    const date = parseISO(isoDate);
    date.setUTCDate(date.getUTCDate() + days);
    return iso(date);
  }

  function shortDate(isoDate) {
    return String(isoDate).slice(5).replace('-', '.');
  }

  function clampDate(value, min, max) {
    if (!value) return max;
    if (value < min) return min;
    if (value > max) return max;
    return value;
  }

  /* ------------------------------------------------------------------ */
  /* 通用 UI                                                             */
  /* ------------------------------------------------------------------ */
  let loadingTimer = null;

  function setLoading(active) {
    const bar = qs('#loading-bar');
    if (active) {
      bar.classList.add('active');
      bar.style.width = '18%';
      clearTimeout(loadingTimer);
      loadingTimer = setTimeout(() => { bar.style.width = '72%'; }, 180);
    } else {
      bar.style.width = '100%';
      clearTimeout(loadingTimer);
      loadingTimer = setTimeout(() => {
        bar.classList.remove('active');
        bar.style.width = '0';
      }, 280);
    }
  }

  let toastTimer = null;
  function toast(message, kind = 'info') {
    const el = qs('#toast');
    el.textContent = message;
    el.className = 'toast show' + (kind === 'error' ? ' error' : '');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.className = 'toast'; }, 3600);
  }

  function tooltipBox() {
    return {
      trigger: 'item',
      confine: true,
      backgroundColor: '#FFFFFF',
      borderColor: COLORS.line,
      borderWidth: 1,
      padding: [9, 12],
      textStyle: { color: COLORS.ink, fontSize: 11, lineHeight: 18 },
      extraCssText: 'box-shadow:0 8px 24px rgba(16,27,45,.12);border-radius:8px;'
    };
  }

  function axisX(data, extra = {}) {
    return {
      type: 'category',
      data,
      axisLine: { lineStyle: { color: COLORS.line } },
      axisTick: { show: false },
      axisLabel: { color: COLORS.muted, fontSize: 10, hideOverlap: true },
      ...extra
    };
  }

  function axisValue(extra = {}) {
    return {
      type: 'value',
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: COLORS.muted, fontSize: 10 },
      splitLine: { lineStyle: { color: COLORS.grid, type: 'dashed' } },
      ...extra
    };
  }

  function getChart(id) {
    const el = document.getElementById(id);
    if (!el) return null;
    if (!state.charts[id]) {
      state.charts[id] = echarts.init(el, null, { renderer: 'canvas' });
    }
    return state.charts[id];
  }

  function toggleEmpty(chartId, emptyId, isEmpty) {
    const chartEl = document.getElementById(chartId);
    const emptyEl = document.getElementById(emptyId);
    if (!chartEl || !emptyEl) return;
    chartEl.style.display = isEmpty ? 'none' : '';
    emptyEl.hidden = !isEmpty;
    if (!isEmpty) {
      const chart = getChart(chartId);
      if (chart) setTimeout(() => chart.resize(), 30);
    }
  }

  /* ------------------------------------------------------------------ */
  /* 数据请求                                                            */
  /* ------------------------------------------------------------------ */
  function queryString(extra = {}) {
    const params = new URLSearchParams({ ...state.filters, ...extra });
    return params.toString();
  }

  async function fetchJSON(url) {
    const response = await fetch(url, { headers: { Accept: 'application/json' } });
    const payload = await response.json();
    if (!response.ok || payload.ok === false) {
      throw new Error(payload.error || `请求失败（${response.status}）`);
    }
    return payload;
  }

  function writeLocation() {
    const params = new URLSearchParams(state.filters);
    history.replaceState(null, '', `${location.pathname}?${params.toString()}`);
  }

  function filtersFromLocation(options) {
    const params = new URLSearchParams(location.search);
    const defaultStart = options.default_start || options.date_min;
    const defaultEnd = options.default_end || options.date_max;
    const start = clampDate(params.get('start') || defaultStart, options.date_min, options.date_max);
    let end = clampDate(params.get('end') || defaultEnd, options.date_min, options.date_max);
    if (start > end) end = start;

    const countryValues = new Set(options.countries.map((item) => item.value));
    const segmentValues = new Set(options.segments.map((item) => item.value));
    const country = countryValues.has(params.get('country')) ? params.get('country') : 'ALL';
    const segment = segmentValues.has(params.get('segment')) ? params.get('segment') : 'ALL';
    const bulk = params.get('bulk') === 'include' ? 'include' : 'exclude';
    return { start, end, country, segment, bulk };
  }

  /* ------------------------------------------------------------------ */
  /* 初始化                                                              */
  /* ------------------------------------------------------------------ */
  async function init() {
    bindStaticEvents();
    observeReveal();
    setLoading(true);
    try {
      const [optionsPayload, qualityPayload] = await Promise.all([
        fetchJSON('/api/options'),
        fetchJSON('/api/quality').catch(() => null)
      ]);
      state.options = optionsPayload.data;
      state.quality = qualityPayload ? qualityPayload.data : null;
      state.filters = filtersFromLocation(state.options);
      populateControls();
      syncControls();
      updateFacts();
      await loadDashboard();
    } catch (error) {
      setLoading(false);
      toast(error.message || '初始化失败', 'error');
      qs('#filter-summary').textContent = '数据加载失败，请检查终端日志';
    }
  }

  function populateControls() {
    const options = state.options;
    const countrySelect = qs('#country-select');
    countrySelect.innerHTML = '<option value="ALL">全部市场</option>' + options.countries
      .map((item) => `<option value="${esc(item.value)}">${esc(item.label)}</option>`)
      .join('');

    const segmentSelect = qs('#segment-select');
    segmentSelect.innerHTML = '<option value="ALL">全部客群</option>' + options.segments
      .map((item) => `<option value="${esc(item.value)}">${esc(item.label)}（${int(item.customers)} 人）</option>`)
      .join('');

    const bulkSelect = qs('#bulk-select');
    bulkSelect.innerHTML = options.bulk_modes
      .map((item) => `<option value="${esc(item.value)}">${esc(item.label)}</option>`)
      .join('');

    const startInput = qs('#start-date');
    const endInput = qs('#end-date');
    startInput.min = options.date_min;
    startInput.max = options.date_max;
    endInput.min = options.date_min;
    endInput.max = options.date_max;
  }

  function syncControls() {
    qs('#start-date').value = state.filters.start;
    qs('#end-date').value = state.filters.end;
    qs('#country-select').value = state.filters.country;
    qs('#segment-select').value = state.filters.segment;
    qs('#bulk-select').value = state.filters.bulk;
  }

  function updateFacts() {
    const quality = state.quality;
    const options = state.options;
    if (quality) {
      qs('#fact-rows').textContent = int(quality.cleaning.rows_final);
      qs('#fact-customers').textContent = int(quality.cleaning.customers);
      qs('#fact-rate').textContent = pct(quality.cleaning.return_rate_pct);
      if (quality.cleaning.return_products) qs('#fact-skus').textContent = int(quality.cleaning.return_products);
    } else if (options) {
      qs('#fact-rate').textContent = pct(options.baseline.return_rate);
    }
  }

  /* ------------------------------------------------------------------ */
  /* 事件绑定                                                            */
  /* ------------------------------------------------------------------ */
  function bindStaticEvents() {
    qs('#start-date').addEventListener('change', (event) => {
      applyFilters({ start: event.target.value });
    });
    qs('#end-date').addEventListener('change', (event) => {
      applyFilters({ end: event.target.value });
    });
    qs('#country-select').addEventListener('change', (event) => {
      applyFilters({ country: event.target.value });
    });
    qs('#segment-select').addEventListener('change', (event) => {
      applyFilters({ segment: event.target.value });
    });
    qs('#bulk-select').addEventListener('change', (event) => {
      applyFilters({ bulk: event.target.value });
    });

    qsa('[data-range]').forEach((button) => {
      button.addEventListener('click', () => applyQuickRange(button.dataset.range));
    });
    qs('#reset-btn').addEventListener('click', () => {
      const options = state.options;
      applyFilters({
        start: options.default_start,
        end: options.default_end,
        country: 'ALL',
        segment: 'ALL',
        bulk: 'exclude'
      });
    });
    qs('#refresh-btn').addEventListener('click', () => loadDashboard(true));

    qs('#method-btn').addEventListener('click', () => openModal('source'));
    qs('#modal-close').addEventListener('click', closeModal);
    qs('#modal-backdrop').addEventListener('click', closeModal);
    qsa('.modal-tabs button').forEach((button) => {
      button.addEventListener('click', () => selectModalTab(button.dataset.tab));
    });

    qs('#drawer-close').addEventListener('click', closeDrawer);
    qs('#drawer-backdrop').addEventListener('click', closeDrawer);

    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') {
        closeDrawer();
        closeModal();
      }
    });

    let resizeTimer = null;
    window.addEventListener('resize', () => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => {
        Object.values(state.charts).forEach((chart) => chart && chart.resize());
        if (state.drawerChart) state.drawerChart.resize();
      }, 160);
    });
  }

  function applyQuickRange(range) {
    const options = state.options;
    const max = options.date_max;
    const min = options.date_min;
    let start = min;
    let end = max;
    if (range === '30') start = addDays(max, -29);
    if (range === '90') start = addDays(max, -89);
    if (range === 'quarter') {
      const month = parseISO(max).getUTCMonth();
      const quarterStartMonth = Math.floor(month / 3) * 3;
      const date = parseISO(max);
      date.setUTCMonth(quarterStartMonth, 1);
      start = iso(date);
    }
    start = clampDate(start, min, max);
    qsa('[data-range]').forEach((button) => {
      button.classList.toggle('active', button.dataset.range === range);
    });
    applyFilters({ start, end });
  }

  function applyFilters(patch) {
    const next = { ...state.filters, ...patch };
    if (next.start > next.end) {
      if (patch.start) next.end = next.start;
      else next.start = next.end;
    }
    next.start = clampDate(next.start, state.options.date_min, state.options.date_max);
    next.end = clampDate(next.end, state.options.date_min, state.options.date_max);
    state.filters = next;
    syncControls();
    writeLocation();
    loadDashboard();
  }

  /* ------------------------------------------------------------------ */
  /* 主请求                                                              */
  /* ------------------------------------------------------------------ */
  async function loadDashboard(showToast = false) {
    const seq = ++state.seq;
    setLoading(true);
    try {
      const payload = await fetchJSON('/api/dashboard?' + queryString());
      if (seq !== state.seq) return;
      state.data = payload;
      renderAll(payload);
      if (showToast) toast('已重新计算当前窗口');
    } catch (error) {
      if (seq !== state.seq) return;
      toast(error.message || '数据请求失败', 'error');
    } finally {
      if (seq === state.seq) setLoading(false);
    }
  }

  /* ------------------------------------------------------------------ */
  /* 渲染总入口                                                          */
  /* ------------------------------------------------------------------ */
  function renderAll(data) {
    renderHeader(data);
    renderKpis(data);
    renderTrend(data);
    renderComposition(data);
    renderCalendar(data);
    renderHeatmap(data);
    renderCountries(data);
    renderPareto(data);
    renderPriceBand(data);
    renderRisk(data);
    renderRfm(data);
    renderProducts(data);
    renderInsights(data);
  }

  function renderHeader(data) {
    const meta = data.meta;
    qs('#hero-start').textContent = shortDate(meta.start);
    qs('#hero-end').textContent = shortDate(meta.end);
    qs('#hero-sub').textContent = `${meta.start.slice(0, 4)} · ${meta.days} DAYS · ${meta.bulk.mode === 'exclude' ? 'EX-BULK' : 'ALL TRADES'}`;
    qs('#hero-note').textContent = `窗口退货率 ${pct(data.kpis.return_rate.value)} · ${meta.bulk.label}`;
    qs('#filter-summary').textContent = `${meta.country_label} · ${meta.segment_label}`;
    qs('#topnav-generated').textContent = `更新于 ${meta.generated_at}`;
    qs('#signal-stamp').textContent = `${meta.start} → ${meta.end} · ${meta.days} 天`;

    const bulkNote = qs('#bulk-note');
    if (meta.bulk.mode === 'exclude' && meta.bulk.rows > 0) {
      const top = meta.bulk.top_order || {};
      bulkNote.hidden = false;
      bulkNote.textContent = `口径提示：已剔除 ${meta.bulk.rows} 行 / ${meta.bulk.orders} 单 ≥1000 件的大额交易（£${int(meta.bulk.amount)}）；最大一笔 ${int(top.quantity)} 件 £${int(top.amount)}（${top.date}）。数据未删除，可切回「保留全部交易」。`;
    } else {
      bulkNote.hidden = meta.bulk.mode !== 'include';
      bulkNote.textContent = meta.bulk.mode === 'include' ? '当前为全量口径：大额批发行与整单取消都计入退货率，趋势可能被单笔异常单放大。' : '';
    }

    drawSpark(qs('#hero-spark'), data.trend.rows.map((row) => row.revenue), 340, 64);
  }

  function renderKpis(data) {
    Object.entries(data.kpis).forEach(([key, item]) => {
      const valueEl = qs(`#kpi-${key}`);
      if (!valueEl) return;
      valueEl.textContent = formatValue(item.value, item.format);

      const deltaEl = qs(`#kpi-${key}-delta`);
      const prevEl = qs(`#kpi-${key}-prev`);
      if (item.delta === null || item.delta === undefined) {
        deltaEl.textContent = '—';
        deltaEl.className = 'delta flat';
      } else if (item.delta === 0) {
        deltaEl.textContent = '→ 持平';
        deltaEl.className = 'delta flat';
      } else {
        const direction = item.delta > 0 ? 'up' : 'down';
        const good = (item.delta > 0 && item.good > 0) || (item.delta < 0 && item.good < 0) ? 'good' : 'bad';
        const unit = item.delta_type === 'pp' ? ' pp' : '%';
        deltaEl.textContent = `${item.delta > 0 ? '↑' : '↓'} ${Math.abs(item.delta).toFixed(item.delta_type === 'pp' ? 2 : 1)}${unit}`;
        deltaEl.className = `delta ${direction}-${good}`;
      }
      prevEl.textContent = item.previous === null || item.previous === undefined
        ? '无可比上期'
        : `上期 ${formatValue(item.previous, item.format)}`;
    });
  }

  function formatValue(value, format) {
    if (format === 'currency') return money(value);
    if (format === 'percent') return pct(value);
    return int(value);
  }

  /* ------------------------------------------------------------------ */
  /* 01 趋势                                                             */
  /* ------------------------------------------------------------------ */
  function renderTrend(data) {
    const rows = data.trend.rows;
    toggleEmpty('chart-trend', 'empty-trend', rows.length === 0);
    if (!rows.length) return;

    qs('#trend-peak').textContent = data.trend.peak ? moneyCompact(data.trend.peak.revenue) : '—';
    qs('#trend-foot').textContent = `${data.trend.granularity_label}聚合${data.trend.partial_last ? ' · 末月不完整' : ''}`;

    const maxRate = Math.max(10, ...rows.map((row) => row.return_rate)) * 1.25;
    const chart = getChart('chart-trend');
    chart.setOption({
      animationDuration: 520,
      grid: { left: 54, right: 56, top: 42, bottom: 44 },
      legend: { top: 0, right: 0, itemWidth: 9, itemHeight: 9, textStyle: { fontSize: 10, color: COLORS.muted } },
      tooltip: {
        ...tooltipBox(),
        trigger: 'axis',
        axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(31,90,166,.05)' } },
        formatter(params) {
          const index = params[0].dataIndex;
          const row = rows[index];
          return `<div style="font-weight:600;margin-bottom:4px">${esc(row.bucket)}</div>
            <div>销售额 <b>${money2(row.revenue)}</b></div>
            <div>退货额 <b style="color:${COLORS.amber}">${money2(row.return_amount)}</b></div>
            <div>净销售 <b>${money2(row.net_revenue)}</b></div>
            <div>退货率 <b style="color:${COLORS.rust}">${pct(row.return_rate)}</b></div>
            <div style="color:${COLORS.muted2}">订单 ${int(row.orders)}</div>`;
        }
      },
      xAxis: axisX(rows.map((row) => row.label), { boundaryGap: true }),
      yAxis: [
        axisValue({ name: '金额', nameTextStyle: { fontSize: 9, color: COLORS.muted2 }, axisLabel: { color: COLORS.muted, fontSize: 10, formatter: (value) => moneyCompact(value) } }),
        axisValue({ name: '退货率', max: maxRate, nameTextStyle: { fontSize: 9, color: COLORS.muted2 }, axisLabel: { color: COLORS.muted, fontSize: 10, formatter: '{value}%' }, splitLine: { show: false } })
      ],
      series: [
        {
          name: '净销售额', type: 'bar', stack: 'revenue', barMaxWidth: 26,
          data: rows.map((row) => row.net_revenue),
          itemStyle: { color: COLORS.blue300, borderRadius: [0, 0, 0, 0] },
          emphasis: { itemStyle: { color: COLORS.blue500 } }
        },
        {
          name: '退货额', type: 'bar', stack: 'revenue', barMaxWidth: 26,
          data: rows.map((row) => row.return_amount),
          itemStyle: { color: COLORS.amber, borderRadius: [3, 3, 0, 0] }
        },
        {
          name: '退货率', type: 'line', yAxisIndex: 1, smooth: true,
          data: rows.map((row) => row.return_rate),
          symbol: 'circle', symbolSize: 5,
          lineStyle: { width: 2, color: COLORS.blue900 },
          itemStyle: { color: COLORS.blue900 },
          emphasis: { scale: 1.6 }
        }
      ]
    }, true);

    chart.off('click');
    chart.on('click', (params) => {
      if (params.componentType !== 'series') return;
      const row = rows[params.dataIndex];
      if (!row) return;
      const span = data.trend.granularity === 'day' ? 0 : data.trend.granularity === 'week' ? 6 : 30;
      const start = row.bucket;
      const end = addDays(row.bucket, span);
      applyFilters({ start, end: end > state.filters.end ? state.filters.end : end });
    });
  }

  /* ------------------------------------------------------------------ */
  /* 02 退货构成                                                         */
  /* ------------------------------------------------------------------ */
  function renderComposition(data) {
    const block = data.composition;
    const hasData = block.series.some((item) => item.values.some((value) => value > 0));
    toggleEmpty('chart-composition', 'empty-composition', !hasData);
    if (!hasData) return;

    qs('#composition-total').textContent = moneyCompact(Object.values(block.totals).reduce((sum, value) => sum + value, 0));

    const chart = getChart('chart-composition');
    chart.setOption({
      animationDuration: 520,
      grid: { left: 50, right: 18, top: 36, bottom: 40 },
      legend: { top: 0, left: 0, itemWidth: 9, itemHeight: 9, textStyle: { fontSize: 10, color: COLORS.muted } },
      tooltip: {
        ...tooltipBox(),
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        formatter(params) {
          const rows = params.map((item) =>
            `<div>${item.marker}${esc(item.seriesName)} <b>${money2(item.value)}</b></div>`
          ).join('');
          const total = params.reduce((sum, item) => sum + Number(item.value || 0), 0);
          return `<div style="font-weight:600;margin-bottom:4px">${esc(params[0].axisValue)}</div>${rows}
            <div style="color:${COLORS.muted2}">合计 ${money2(total)}</div>`;
        }
      },
      xAxis: axisX(block.labels.map((label) => (label.length === 7 ? label.slice(5) + '月' : label.slice(5))), { axisLabel: { color: COLORS.muted, fontSize: 9, interval: 'auto', rotate: block.labels.length > 8 ? 40 : 0 } }),
      yAxis: axisValue({ axisLabel: { color: COLORS.muted, fontSize: 10, formatter: (value) => moneyCompact(value) } }),
      series: block.series.map((item, index) => ({
        name: item.name,
        type: 'bar',
        stack: 'kind',
        barMaxWidth: 24,
        data: item.values,
        itemStyle: {
          color: index === 0 ? COLORS.blue900 : index === 1 ? COLORS.blue500 : COLORS.amber,
          borderRadius: index === block.series.length - 1 ? [3, 3, 0, 0] : 0
        }
      }))
    }, true);
  }

  /* ------------------------------------------------------------------ */
  /* 03 日历热力                                                         */
  /* ------------------------------------------------------------------ */
  function renderCalendar(data) {
    const cells = data.calendar.cells;
    toggleEmpty('chart-calendar', 'empty-calendar', cells.length === 0);
    if (!cells.length) return;

    qs('#calendar-peak').textContent = data.calendar.peak ? moneyCompact(data.calendar.peak.return_amount) : '—';
    qs('#calendar-foot').textContent = `${data.calendar.start} → ${data.calendar.end} · 深色代表退货额高`;

    const values = cells.map((cell) => cell.return_amount).sort((a, b) => a - b);
    const p95 = values[Math.floor(values.length * 0.95)] || 1;
    const map = new Map(cells.map((cell) => [cell.date, cell]));

    const chart = getChart('chart-calendar');
    chart.setOption({
      animationDuration: 420,
      tooltip: {
        ...tooltipBox(),
        formatter(params) {
          const cell = map.get(params.value[0]);
          if (!cell) return params.value[0];
          return `<div style="font-weight:600;margin-bottom:4px">${esc(cell.date)}</div>
            <div>退货额 <b style="color:${COLORS.amber}">${money2(cell.return_amount)}</b></div>
            <div>销售额 <b>${money2(cell.revenue)}</b></div>
            <div>退货率 <b style="color:${COLORS.rust}">${pct(cell.return_rate)}</b></div>`;
        }
      },
      visualMap: {
        min: 0, max: Math.max(1, p95), orient: 'horizontal',
        left: 'center', bottom: 0, itemWidth: 10, itemHeight: 70,
        text: ['高', '低'], textStyle: { fontSize: 9, color: COLORS.muted2 },
        inRange: { color: ['#F3F7FD', '#D7E5F4', '#9BB9DA', '#3D78BD', '#0D2F5C'] }
      },
      calendar: {
        top: 42, left: 54, right: 22, bottom: 26,
        range: [data.calendar.start, data.calendar.end],
        cellSize: ['auto', 15],
        splitLine: { show: false },
        itemStyle: { color: 'transparent', borderWidth: 1.5, borderColor: '#FFFFFF' },
        dayLabel: { firstDay: 1, nameMap: 'ZH', fontSize: 9, color: COLORS.muted2, margin: 6 },
        monthLabel: { nameMap: 'ZH', fontSize: 9, color: COLORS.muted, margin: 6 },
        yearLabel: { show: false }
      },
      series: [{
        type: 'heatmap',
        coordinateSystem: 'calendar',
        data: cells.map((cell) => [cell.date, cell.return_amount]),
        itemStyle: { borderRadius: 2 },
        emphasis: { itemStyle: { borderColor: COLORS.ink, borderWidth: 1 } }
      }]
    }, true);
  }

  /* ------------------------------------------------------------------ */
  /* 04 周内节律                                                         */
  /* ------------------------------------------------------------------ */
  function renderHeatmap(data) {
    const block = data.heatmap;
    const hasData = block.matrix.some((row) => row.some((value) => value > 0));
    toggleEmpty('chart-heatmap', 'empty-heatmap', !hasData);
    if (!hasData) return;

    qs('#heat-peak').textContent = `${block.peak.weekday_label} ${block.peak.hour_label}`;

    const hours = block.hours.slice(6, 22);
    const points = [];
    let max = 1;
    block.matrix.forEach((row, weekday) => {
      row.forEach((value, hour) => {
        if (hour >= 6 && hour <= 21) {
          points.push([hour - 6, weekday, value]);
          max = Math.max(max, value);
        }
      });
    });
    const sorted = points.map((point) => point[2]).sort((a, b) => a - b);
    const p95 = sorted[Math.floor(sorted.length * 0.95)] || max;

    const chart = getChart('chart-heatmap');
    chart.setOption({
      animationDuration: 420,
      grid: { left: 46, right: 16, top: 12, bottom: 40 },
      tooltip: {
        ...tooltipBox(),
        formatter(params) {
          const weekday = block.weekdays[params.value[1]];
          const hour = block.hours[params.value[0] + 6];
          return `<div style="font-weight:600;margin-bottom:4px">${weekday} ${String(hour).padStart(2, '0')}:00</div>
            <div>退货额 <b style="color:${COLORS.amber}">${money2(params.value[2])}</b></div>
            <div style="color:${COLORS.muted2}">退货行 ${int(block.counts[params.value[1]][hour])}</div>`;
        }
      },
      xAxis: axisX(hours.map((hour) => String(hour).padStart(2, '0')), { splitArea: { show: false } }),
      yAxis: {
        type: 'category',
        data: block.weekdays,
        inverse: true,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: COLORS.muted, fontSize: 10 }
      },
      visualMap: {
        min: 0, max: Math.max(1, p95), calculable: false,
        orient: 'horizontal', left: 'center', bottom: 0,
        itemWidth: 9, itemHeight: 80, text: ['高', '低'],
        textStyle: { fontSize: 9, color: COLORS.muted2 },
        inRange: { color: ['#F5F8FD', '#DCE8F6', '#9BB9DA', '#3D78BD', '#0D2F5C'] }
      },
      series: [{
        type: 'heatmap',
        data: points,
        itemStyle: { borderColor: '#FFFFFF', borderWidth: 1.5, borderRadius: 3 },
        emphasis: { itemStyle: { borderColor: COLORS.ink, borderWidth: 1 } }
      }]
    }, true);
  }

  /* ------------------------------------------------------------------ */
  /* 05 市场                                                             */
  /* ------------------------------------------------------------------ */
  function renderCountries(data) {
    const block = data.countries;
    toggleEmpty('chart-country', 'empty-country', block.rows.length === 0);
    if (!block.rows.length) return;

    qs('#country-top').textContent = block.top_country ? block.top_country.label : '—';
    qs('#country-foot').textContent = `英国本土占退货额 ${pct(block.uk_return_share)} · 共 ${block.country_count} 个市场`;

    const rows = [...block.rows].reverse();
    const chart = getChart('chart-country');
    chart.setOption({
      animationDuration: 520,
      grid: { left: 78, right: 62, top: 10, bottom: 32 },
      tooltip: {
        ...tooltipBox(),
        formatter(params) {
          const item = params.data;
          return `<div style="font-weight:600;margin-bottom:4px">${esc(item.label)}</div>
            <div>退货额 <b style="color:${COLORS.amber}">${money2(item.return_amount)}</b></div>
            <div>退货率 <b style="color:${COLORS.rust}">${pct(item.rate)}</b></div>
            <div>销售额 ${money2(item.revenue)} · 订单 ${int(item.orders)}</div>
            <div style="color:${COLORS.muted2}">占退货额 ${pct(item.share)} · 点击筛选</div>`;
        }
      },
      xAxis: axisValue({ axisLabel: { color: COLORS.muted, fontSize: 9, formatter: (value) => moneyCompact(value) }, splitLine: { show: true, lineStyle: { color: COLORS.grid, type: 'dashed' } } }),
      yAxis: {
        type: 'category',
        data: rows.map((row) => row.label),
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: COLORS.muted, fontSize: 10 }
      },
      series: [{
        type: 'bar',
        barMaxWidth: 14,
        data: rows.map((row) => ({
          value: row.return_amount,
          rate: row.return_rate,
          revenue: row.revenue,
          orders: row.orders,
          share: row.share,
          label: row.label,
          country: row.country,
          itemStyle: {
            color: state.filters.country === 'ALL' || state.filters.country === row.country ? COLORS.blue : COLORS.blue300,
            borderRadius: [0, 3, 3, 0]
          }
        })),
        label: {
          show: true, position: 'right', fontSize: 9, color: COLORS.muted,
          formatter: (params) => pct(params.data.rate, 1)
        },
        emphasis: { itemStyle: { color: COLORS.blue900 } }
      }]
    }, true);

    chart.off('click');
    chart.on('click', (params) => {
      const country = params.data.country;
      applyFilters({ country: state.filters.country === country ? 'ALL' : country });
    });
  }

  /* ------------------------------------------------------------------ */
  /* 06 帕累托                                                           */
  /* ------------------------------------------------------------------ */
  function renderPareto(data) {
    const block = data.pareto;
    toggleEmpty('chart-pareto', 'empty-pareto', block.points.length === 0);
    if (!block.points.length) return;

    qs('#pareto-top20').textContent = pct(block.top20_share, 1);
    // 20 个等量分位：前 20% 的位置正好落在第 4 根柱上，避免 1,000+ 根细柱糊成一片。
    const buckets = block.buckets || [];
    const chart = getChart('chart-pareto');
    chart.setOption({
      animationDuration: 520,
      grid: { left: 54, right: 58, top: 30, bottom: 46 },
      legend: { top: 0, right: 0, itemWidth: 9, itemHeight: 9, textStyle: { fontSize: 10, color: COLORS.muted } },
      tooltip: {
        ...tooltipBox(),
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        formatter(params) {
          const bucket = buckets[params[0].dataIndex];
          if (!bucket) return '';
          return `<div style="font-weight:600;margin-bottom:4px">SKU 排名 ${bucket.rank_from}–${bucket.rank_to}</div>
            <div style="color:${COLORS.muted2};margin-bottom:3px">共 ${int(bucket.sku_count)} 个 SKU · 累计到 ${bucket.label}</div>
            <div>退货额 <b style="color:${COLORS.amber}">${money2(bucket.return_amount)}</b></div>
            <div>累计占比 <b>${pct(bucket.cum_share)}</b></div>`;
        }
      },
      xAxis: axisX(buckets.map((bucket) => bucket.label), {
        axisLabel: { color: COLORS.muted, fontSize: 9, interval: 0, rotate: 32 }
      }),
      yAxis: [
        axisValue({ axisLabel: { color: COLORS.muted, fontSize: 9, formatter: (value) => moneyCompact(value) } }),
        axisValue({ max: 100, axisLabel: { color: COLORS.muted, fontSize: 9, formatter: '{value}%' }, splitLine: { show: false } })
      ],
      series: [
        {
          name: '分位退货额', type: 'bar', barMaxWidth: 22,
          data: buckets.map((bucket, index) => ({
            value: bucket.return_amount,
            // 前 20% 用深蓝强调，其余淡蓝，读者一眼看到"重点在哪"。
            itemStyle: { color: index < 4 ? COLORS.blue900 : COLORS.blue300, borderRadius: [2, 2, 0, 0] }
          }))
        },
        {
          name: '累计占比', type: 'line', yAxisIndex: 1, smooth: true, showSymbol: false,
          data: buckets.map((bucket) => bucket.cum_share),
          lineStyle: { width: 2, color: COLORS.amber },
          itemStyle: { color: COLORS.amber },
          markLine: {
            silent: true, symbol: 'none',
            lineStyle: { color: COLORS.amber, type: 'dashed', width: 1 },
            label: { formatter: '80% 分界', fontSize: 9, color: COLORS.amber, position: 'insideEndTop' },
            data: [{ yAxis: 80 }]
          }
        }
      ]
    }, true);
  }

  /* ------------------------------------------------------------------ */
  /* 07 价格带                                                           */
  /* ------------------------------------------------------------------ */
  function renderPriceBand(data) {
    const block = data.price_band;
    toggleEmpty('chart-price', 'empty-price', block.rows.length === 0);
    if (!block.rows.length) return;

    qs('#price-worst').textContent = block.worst ? `${block.worst.band} · ${pct(block.worst.return_rate, 1)}` : '—';
    const maxRate = Math.max(6, ...block.rows.map((row) => row.return_rate)) * 1.35;
    const axisMax = Math.min(100, Math.ceil(maxRate / 2) * 2);

    const chart = getChart('chart-price');
    chart.setOption({
      animationDuration: 520,
      grid: { left: 50, right: 50, top: 30, bottom: 44 },
      legend: { top: 0, right: 0, itemWidth: 9, itemHeight: 9, textStyle: { fontSize: 10, color: COLORS.muted } },
      tooltip: {
        ...tooltipBox(),
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        formatter(params) {
          const row = block.rows[params[0].dataIndex];
          return `<div style="font-weight:600;margin-bottom:4px">${esc(row.band)}</div>
            <div>销售额 <b>${money2(row.revenue)}</b></div>
            <div>退货额 <b style="color:${COLORS.amber}">${money2(row.return_amount)}</b></div>
            <div>退货率 <b style="color:${COLORS.rust}">${pct(row.return_rate)}</b></div>
            <div style="color:${COLORS.muted2}">销售额占比 ${pct(row.revenue_share, 1)}</div>`;
        }
      },
      xAxis: axisX(block.rows.map((row) => row.band.replace('低价带 ', '').replace('高价带 ', '')), {
        axisLabel: { color: COLORS.muted, fontSize: 9, interval: 0, rotate: 18 }
      }),
      yAxis: [
        axisValue({ axisLabel: { color: COLORS.muted, fontSize: 9, formatter: (value) => moneyCompact(value) } }),
        axisValue({ max: axisMax, axisLabel: { color: COLORS.muted, fontSize: 9, formatter: (value) => Math.round(value) + '%' }, splitLine: { show: false } })
      ],
      series: [
        {
          name: '销售额', type: 'bar', barMaxWidth: 30,
          data: block.rows.map((row) => row.revenue),
          itemStyle: { color: COLORS.blue100, borderRadius: [3, 3, 0, 0] }
        },
        {
          name: '退货率', type: 'line', yAxisIndex: 1, smooth: true,
          data: block.rows.map((row) => row.return_rate),
          symbol: 'circle', symbolSize: 6,
          lineStyle: { width: 2, color: COLORS.rust },
          itemStyle: { color: COLORS.rust }
        }
      ]
    }, true);
  }

  /* ------------------------------------------------------------------ */
  /* 08 风险矩阵                                                         */
  /* ------------------------------------------------------------------ */
  function renderRisk(data) {
    const block = data.risk;
    toggleEmpty('chart-risk', 'empty-risk', block.points.length === 0);
    if (!block.points.length) return;

    qs('#risk-high').textContent = int(block.high_count);
    qs('#risk-foot').textContent = `高风险 ${block.high_count} 个 · 中风险 ${block.mid_count} 个 · 贡献 ${pct(block.risk_amount_share, 1)} 退货额`;

    const groups = [
      { name: '低风险', risk: '低风险', color: COLORS.blue300 },
      { name: '中风险', risk: '中风险', color: COLORS.amber },
      { name: '高风险', risk: '高风险', color: COLORS.rust }
    ];
    const rawMax = Math.max(12, ...block.points.map((point) => point.return_rate));
    const maxRate = Math.min(120, Math.ceil((rawMax * 1.1) / 10) * 10);

    const series = groups.map((group) => ({
      name: group.name,
      type: 'scatter',
      itemStyle: { color: group.color },
      data: block.points.filter((point) => point.risk === group.risk).map((point) => ({
        value: [Math.max(1, point.units), point.return_rate, point.return_amount],
        symbolSize: Math.max(7, Math.min(40, Math.sqrt(point.return_amount) * 0.55)),
        raw: point,
        itemStyle: { color: group.color, opacity: 0.78, borderColor: '#fff', borderWidth: 0.6 }
      })),
      emphasis: { itemStyle: { opacity: 1, borderColor: COLORS.ink, borderWidth: 1 } }
    }));

    // 10% 风险参考线挂在第一组上，避免新增 series 时覆盖原有散点。
    if (series.length) {
      series[0].markLine = {
        silent: true, symbol: 'none',
        lineStyle: { color: COLORS.rust, type: 'dashed', width: 1, opacity: 0.55 },
        label: { fontSize: 9, color: COLORS.rust, formatter: '高风险线 10%', position: 'insideStartTop' },
        data: [{ yAxis: 10 }]
      };
    }

    const chart = getChart('chart-risk');
    chart.setOption({
      animationDuration: 560,
      grid: { left: 58, right: 24, top: 36, bottom: 44 },
      legend: { top: 0, right: 0, itemWidth: 9, itemHeight: 9, textStyle: { fontSize: 10, color: COLORS.muted } },
      tooltip: {
        ...tooltipBox(),
        formatter(params) {
          const point = params.data.raw;
          return `<div style="font-weight:600;margin-bottom:2px">${esc(truncate(point.description, 38))}</div>
            <div style="color:${COLORS.muted2};margin-bottom:4px">${esc(point.code)} · ${esc(point.risk)}</div>
            <div>退货率 <b style="color:${COLORS.rust}">${pct(point.return_rate)}</b></div>
            <div>退货额 <b style="color:${COLORS.amber}">${money2(point.return_amount)}</b></div>
            <div>销售额 ${money2(point.revenue)} · 销量 ${int(point.units)}</div>
            <div style="color:${COLORS.muted2}">点击打开下钻</div>`;
        }
      },
      xAxis: {
        type: 'log', name: '销量（件，对数）', nameLocation: 'middle', nameGap: 28,
        nameTextStyle: { fontSize: 9, color: COLORS.muted2 },
        axisLine: { lineStyle: { color: COLORS.line } },
        axisLabel: { color: COLORS.muted, fontSize: 9, formatter: (value) => (value >= 1000 ? value / 1000 + 'k' : value) },
        splitLine: { lineStyle: { color: COLORS.grid, type: 'dashed' } },
        min: 1
      },
      yAxis: axisValue({
        name: '退货率', max: maxRate, nameTextStyle: { fontSize: 9, color: COLORS.muted2 },
        axisLabel: { color: COLORS.muted, fontSize: 9, formatter: (value) => Math.round(value) + '%' }
      }),
      series
    }, true);

    chart.off('click');
    chart.on('click', (params) => {
      if (params.data && params.data.raw) openDrawer(params.data.raw.code);
    });
  }

  /* ------------------------------------------------------------------ */
  /* 09 客群                                                             */
  /* ------------------------------------------------------------------ */
  function renderRfm(data) {
    const block = data.rfm;
    const hasData = block.rows.some((row) => row.revenue > 0);
    toggleEmpty('chart-rfm', 'empty-rfm', !hasData);
    if (!hasData) return;

    const worst = block.rows.reduce((best, row) => (row.return_rate > best.return_rate ? row : best), block.rows[0]);
    qs('#rfm-worst').textContent = `${worst.segment} · ${pct(worst.return_rate, 1)}`;

    const rows = [...block.rows].reverse();
    const chart = getChart('chart-rfm');
    chart.setOption({
      animationDuration: 520,
      grid: { left: 86, right: 58, top: 10, bottom: 32 },
      tooltip: {
        ...tooltipBox(),
        formatter(params) {
          const item = params.data;
          return `<div style="font-weight:600;margin-bottom:4px">${esc(item.segment)}</div>
            <div>销售额 <b>${money2(item.revenue)}</b></div>
            <div>退货额 <b style="color:${COLORS.amber}">${money2(item.return_amount)}</b></div>
            <div>退货率 <b style="color:${COLORS.rust}">${pct(item.rate)}</b></div>
            <div style="color:${COLORS.muted2}">${int(item.customers)} 位客户 · 点击筛选</div>`;
        }
      },
      xAxis: axisValue({ axisLabel: { color: COLORS.muted, fontSize: 9, formatter: (value) => moneyCompact(value) } }),
      yAxis: {
        type: 'category',
        data: rows.map((row) => row.segment.replace('客户', '')),
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: COLORS.muted, fontSize: 10 }
      },
      series: [{
        type: 'bar',
        stack: 'rfm',
        barMaxWidth: 16,
        data: rows.map((row) => ({
          value: row.revenue - row.return_amount,
          segment: row.segment,
          revenue: row.revenue,
          return_amount: row.return_amount,
          rate: row.return_rate,
          customers: row.customers,
          itemStyle: {
            color: state.filters.segment === 'ALL' || state.filters.segment === row.segment ? COLORS.blue300 : '#DCE6F2',
            borderRadius: [0, 0, 0, 0]
          }
        })),
        label: {
          show: true, position: 'right', fontSize: 9, color: COLORS.muted,
          formatter: (params) => pct(params.data.rate, 1)
        }
      }, {
        type: 'bar',
        stack: 'rfm',
        barMaxWidth: 16,
        data: rows.map((row) => ({
          value: row.return_amount,
          itemStyle: { color: COLORS.amber, borderRadius: [0, 3, 3, 0] }
        })),
        tooltip: { show: false }
      }]
    }, true);

    chart.off('click');
    chart.on('click', (params) => {
      const segment = params.data.segment;
      if (!segment) return;
      applyFilters({ segment: state.filters.segment === segment ? 'ALL' : segment });
    });
  }

  /* ------------------------------------------------------------------ */
  /* 10 商品榜                                                           */
  /* ------------------------------------------------------------------ */
  function renderProducts(data) {
    const block = data.products;
    toggleEmpty('chart-product', 'empty-product', block.rows.length === 0);
    if (!block.rows.length) return;

    qs('#product-top10').textContent = pct(block.top10_share, 1);
    const rows = [...block.rows].slice(0, 10).reverse();
    const colorOf = (risk) => (risk === '高风险' ? COLORS.rust : risk === '中风险' ? COLORS.amber : COLORS.blue300);

    const chart = getChart('chart-product');
    chart.setOption({
      animationDuration: 520,
      grid: { left: 190, right: 74, top: 10, bottom: 32 },
      tooltip: {
        ...tooltipBox(),
        formatter(params) {
          const item = params.data;
          return `<div style="font-weight:600;margin-bottom:2px">${esc(item.code)}</div>
            <div style="color:${COLORS.muted2};margin-bottom:4px">${esc(truncate(item.description, 40))}</div>
            <div>退货额 <b style="color:${COLORS.amber}">${money2(item.return_amount)}</b></div>
            <div>退货率 <b style="color:${COLORS.rust}">${pct(item.rate)}</b></div>
            <div>销售额 ${money2(item.revenue)} · 净额 ${money2(item.net)}</div>
            <div style="color:${COLORS.muted2}">${esc(item.risk)} · 点击下钻</div>`;
        }
      },
      xAxis: axisValue({ axisLabel: { color: COLORS.muted, fontSize: 9, formatter: (value) => moneyCompact(value) } }),
      yAxis: {
        type: 'category',
        data: rows.map((row) => `${truncate(row.description, 24)}`),
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: COLORS.muted, fontSize: 9.5 }
      },
      series: [{
        type: 'bar',
        barMaxWidth: 15,
        data: rows.map((row) => ({
          value: row.return_amount,
          code: row.code,
          description: row.description,
          rate: row.return_rate,
          revenue: row.revenue,
          net: row.net_revenue,
          risk: row.risk,
          itemStyle: { color: colorOf(row.risk), borderRadius: [0, 3, 3, 0] }
        })),
        label: {
          show: true, position: 'right', fontSize: 9, color: COLORS.muted,
          formatter: (params) => `${pct(params.data.rate, 1)}`
        }
      }]
    }, true);

    chart.off('click');
    chart.on('click', (params) => {
      if (params.data && params.data.code) openDrawer(params.data.code);
    });
  }

  /* ------------------------------------------------------------------ */
  /* 洞察与行动                                                          */
  /* ------------------------------------------------------------------ */
  function renderInsights(data) {
    qs('#signal-grid').innerHTML = data.insights.map((item) => `
      <article class="signal">
        <div class="tag">${esc(item.tag)}</div>
        <div class="value">${esc(item.value)}</div>
        <div class="title">${esc(item.title)}</div>
        <p class="text">${esc(item.text)}</p>
      </article>
    `).join('');

    qs('#action-list').innerHTML = data.actions.map((item) => `
      <div class="action-item" role="listitem">
        <h3>${esc(item.title)}<span>${esc(item.owner)}</span></h3>
        <p>${esc(item.text)}</p>
      </div>
    `).join('');
  }

  /* ------------------------------------------------------------------ */
  /* 迷你趋势线                                                          */
  /* ------------------------------------------------------------------ */
  function drawSpark(svg, values, width, height) {
    if (!svg) return;
    const points = (values || []).filter((value) => Number.isFinite(Number(value)));
    if (points.length < 2) {
      svg.innerHTML = '';
      return;
    }
    const min = Math.min(...points);
    const max = Math.max(...points);
    const span = max - min || 1;
    const step = width / (points.length - 1);
    const coords = points.map((value, index) => {
      const x = index * step;
      const y = height - 8 - ((value - min) / span) * (height - 18);
      return [x, y];
    });
    const line = coords.map(([x, y], index) => `${index === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`).join(' ');
    const area = `${line} L${width},${height} L0,${height} Z`;
    svg.innerHTML = `
      <defs>
        <linearGradient id="sparkFill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#8FC7E8" stop-opacity="0.42"/>
          <stop offset="100%" stop-color="#8FC7E8" stop-opacity="0"/>
        </linearGradient>
      </defs>
      <path d="${area}" fill="url(#sparkFill)"></path>
      <path d="${line}" fill="none" stroke="#BBD9F0" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"></path>
    `;
  }

  /* ------------------------------------------------------------------ */
  /* 商品下钻                                                            */
  /* ------------------------------------------------------------------ */
  async function openDrawer(code) {
    const drawer = qs('#product-drawer');
    const backdrop = qs('#drawer-backdrop');
    qs('#drawer-loading').hidden = false;
    qs('#drawer-content').hidden = true;
    qs('#drawer-error').hidden = true;
    drawer.classList.add('open');
    backdrop.classList.add('open');
    drawer.setAttribute('aria-hidden', 'false');
    document.body.style.overflow = 'hidden';

    try {
      const payload = await fetchJSON(`/api/product/${encodeURIComponent(code)}?${queryString()}`);
      // 先取消 hidden 再初始化图表，否则容器宽度为 0，ECharts 会把整张图压成一条线。
      qs('#drawer-loading').hidden = true;
      qs('#drawer-content').hidden = false;
      renderDrawer(payload);
      requestAnimationFrame(() => state.drawerChart && state.drawerChart.resize());
      setTimeout(() => state.drawerChart && state.drawerChart.resize(), 320);
    } catch (error) {
      qs('#drawer-loading').hidden = true;
      const errorEl = qs('#drawer-error');
      errorEl.hidden = false;
      errorEl.textContent = error.message || '下钻数据加载失败';
    }
  }

  function renderDrawer(product) {
    qs('#drawer-code').textContent = product.code;
    const badge = qs('#drawer-risk');
    badge.textContent = product.risk_level;
    badge.className = 'badge ' + (product.risk_level === '高风险' ? 'high' : product.risk_level === '中风险' ? 'mid' : 'low');
    qs('#drawer-desc').textContent = product.description;
    qs('#drawer-meta').textContent = `${product.meta.start} → ${product.meta.end} · ${product.meta.country_label}`;

    const kpis = [
      ['销售额', money(product.kpis.revenue)],
      ['退货额', money(product.kpis.return_amount)],
      ['退货率', pct(product.kpis.return_rate)],
      ['净销售额', money(product.kpis.net_revenue)],
      ['销售订单', int(product.kpis.orders)],
      ['退货行', int(product.kpis.return_rows)]
    ];
    qs('#drawer-kpis').innerHTML = kpis.map(([label, value]) => `<div><span>${label}</span><strong>${value}</strong></div>`).join('');
    qs('#drawer-rows').textContent = `${int(product.kpis.return_rows)} 行`;

    const maxCountry = Math.max(1, ...product.countries.map((item) => item.amount));
    qs('#drawer-countries').innerHTML = product.countries.length
      ? product.countries.map((item) => `
        <div class="drawer-country">
          <span>${esc(item.country)}</span>
          <span class="track"><span style="width:${Math.max(4, (item.amount / maxCountry) * 100).toFixed(1)}%"></span></span>
          <em>${money(item.amount)}</em>
        </div>`).join('')
      : '<p style="font-size:11px;color:#8A99AD">当前窗口没有退货记录</p>';

    qs('#drawer-returns').innerHTML = product.recent_returns.length
      ? product.recent_returns.map((item) => `
        <tr>
          <td>${esc(item.date.slice(0, 10))}</td>
          <td>${esc(item.invoice)}</td>
          <td class="num">${int(item.quantity)}</td>
          <td class="num">${money2(item.amount)}</td>
          <td>${esc(item.kind)}</td>
        </tr>`).join('')
      : '<tr><td colspan="5" style="color:#8A99AD">无退货记录</td></tr>';

    qs('#drawer-insight').textContent = product.insight;

    if (state.drawerChart) {
      state.drawerChart.dispose();
      state.drawerChart = null;
    }
    const drawerChartEl = qs('#drawer-chart');
    state.drawerChart = echarts.init(drawerChartEl, null, { renderer: 'canvas' });
    const rows = product.trend;
    state.drawerChart.setOption({
      animationDuration: 380,
      grid: { left: 44, right: 40, top: 12, bottom: 26 },
      tooltip: {
        ...tooltipBox(),
        trigger: 'axis',
        formatter(params) {
          const row = rows[params[0].dataIndex];
          return `<div style="font-weight:600">${esc(row.month)}</div>
            <div>销售额 <b>${money2(row.revenue)}</b></div>
            <div>退货额 <b style="color:${COLORS.amber}">${money2(row.return_amount)}</b></div>
            <div>退货率 <b style="color:${COLORS.rust}">${pct(row.return_rate)}</b></div>`;
        }
      },
      // 抽屉只有 320px 宽，图例已由右上角标题承担，避免图例压住刻度。
      legend: { show: false },
      xAxis: axisX(rows.map((row) => row.month.slice(2)), { axisLabel: { color: COLORS.muted, fontSize: 8, interval: 0 } }),
      yAxis: [
        axisValue({ axisLabel: { color: COLORS.muted, fontSize: 8, formatter: (value) => moneyCompact(value) } }),
        axisValue({ axisLabel: { color: COLORS.muted, fontSize: 8, formatter: '{value}%' }, splitLine: { show: false } })
      ],
      series: [
        { name: '销售额', type: 'bar', barMaxWidth: 16, data: rows.map((row) => row.revenue), itemStyle: { color: COLORS.blue300, borderRadius: [2, 2, 0, 0] } },
        { name: '退货额', type: 'bar', barMaxWidth: 16, data: rows.map((row) => row.return_amount), itemStyle: { color: COLORS.amber, borderRadius: [2, 2, 0, 0] } },
        { name: '退货率', type: 'line', yAxisIndex: 1, data: rows.map((row) => row.return_rate), symbolSize: 4, lineStyle: { width: 1.6, color: COLORS.blue900 }, itemStyle: { color: COLORS.blue900 } }
      ]
    }, true);
  }

  function closeDrawer() {
    const drawer = qs('#product-drawer');
    if (!drawer.classList.contains('open')) return;
    drawer.classList.remove('open');
    qs('#drawer-backdrop').classList.remove('open');
    drawer.setAttribute('aria-hidden', 'true');
    document.body.style.overflow = '';
  }

  /* ------------------------------------------------------------------ */
  /* 口径弹窗                                                            */
  /* ------------------------------------------------------------------ */
  async function openModal(tab) {
    const modal = qs('#data-modal');
    modal.classList.add('open');
    qs('#modal-backdrop').classList.add('open');
    modal.setAttribute('aria-hidden', 'false');
    document.body.style.overflow = 'hidden';
    selectModalTab(tab);

    if (!state.quality && !state.qualityRequested) {
      state.qualityRequested = true;
      try {
        const payload = await fetchJSON('/api/quality');
        state.quality = payload.data;
        updateFacts();
      } catch (error) {
        toast('质量报告加载失败：' + error.message, 'error');
      }
    }
    renderModal();
  }

  function closeModal() {
    const modal = qs('#data-modal');
    if (!modal.classList.contains('open')) return;
    modal.classList.remove('open');
    qs('#modal-backdrop').classList.remove('open');
    modal.setAttribute('aria-hidden', 'true');
    document.body.style.overflow = '';
  }

  function selectModalTab(tab) {
    qsa('.modal-tabs button').forEach((button) => {
      button.setAttribute('aria-selected', String(button.dataset.tab === tab));
    });
    qsa('.tab-panel').forEach((panel) => {
      panel.hidden = panel.id !== `panel-${tab}`;
    });
    renderModal();
  }

  function renderModal() {
    const quality = state.quality;
    if (!quality) return;
    const source = quality.source;
    const raw = quality.raw;
    const cleaning = quality.cleaning;

    qs('#modal-source-title').textContent = source.title;
    qs('#modal-source-note').textContent = source.note || '';
    qs('#modal-source-links').innerHTML = `
      <a href="${esc(source.landing_page)}" target="_blank" rel="noopener">UCI 数据集主页</a>
      <a href="${esc(source.url)}" target="_blank" rel="noopener">镜像下载地址</a>
      <a href="reports/return_risk_report.html" target="_blank" rel="noopener">静态报告</a>
    `;
    qs('#modal-source-grid').innerHTML = [
      ['原始行数', int(raw.rows)],
      ['原始订单', int(raw.orders)],
      ['可识别客户', int(raw.customers)],
      ['国家 / 市场', int(raw.countries)],
      ['数据起点', raw.start.slice(0, 10)],
      ['数据终点', raw.end.slice(0, 10)],
      ['价格还原系数', String(source.price_scale_restored)],
      ['许可', source.license]
    ].map(([label, value]) => `<div><span>${label}</span><strong>${esc(value)}</strong></div>`).join('');
    qs('#modal-source-callout').textContent = quality.quality_notes.slice(0, 2).join(' ');

    qs('#field-table tbody').innerHTML = quality.fields.map((field) => `
      <tr><td><code>${esc(field.name)}</code></td><td>${esc(field.type)}</td><td>${esc(field.meaning)}</td><td>${esc(field.source)}</td></tr>
    `).join('');

    qs('#cleaning-timeline').innerHTML = cleaning.steps.map((step) => `
      <li>
        <h4>${esc(step.step)}</h4>
        <p>${esc(step.reason)}</p>
        <div class="counts">剔除 ${int(step.removed)} 行 · 剩余 ${int(step.remaining)} 行</div>
      </li>
    `).join('');
    qs('#cleaning-stats').innerHTML = [
      ['清洗后行数', int(cleaning.rows_final)],
      ['销售行', int(cleaning.sales_rows)],
      ['退货行', int(cleaning.return_rows)],
      ['订单数', int(cleaning.orders)],
      ['销售额', money(cleaning.sales_amount_gbp)],
      ['退货额', money(cleaning.return_amount_gbp)],
      ['退货率', pct(cleaning.return_rate_pct)],
      ['剔除大额单后', pct(cleaning.bulk_sensitivity.return_rate_excluding_bulk_pct)]
    ].map(([label, value]) => `<div><span>${label}</span><strong>${value}</strong></div>`).join('');
    qs('#cleaning-note').textContent = quality.quality_notes.slice(2).join(' ');

    const metricDefs = [
      ['销售额', '所有销售行的行金额之和；不含退货行，避免正负抵消后看不出规模。'],
      ['净销售额', '销售额 − 退货额。用于判断退货对真实收入的侵蚀。'],
      ['退货额', '退货行行金额的绝对值之和，含取消单与负数量调整。'],
      ['退货率', '退货额 ÷ 销售额，按金额计算；不用行数，避免低价商品稀释比率。'],
      ['高风险 SKU', '退货率 ≥10% 且退货额 ≥£100 的商品；两个条件同时满足才算，避免小额高比率误判。'],
      ['帕累托占比', '按 SKU 退货额降序累计，前 20% SKU 的退货额占全部退货额的比例。'],
      ['大额单口径', '剔除单笔 |数量| ≥1000 件的交易，用于观察结构性退货；数据本身未被删除。'],
      ['同比 / 环比', '当前窗口与等长上一期比较；金额看百分比变化，退货率看百分点变化。']
    ];
    qs('#metric-defs').innerHTML = metricDefs.map(([title, text]) => `
      <div class="metric-def"><h4>${title}</h4><p>${text}</p></div>
    `).join('');

    const rfm = quality.rfm || {};
    const thresholds = rfm.thresholds || {};
    qs('#rfm-method').textContent = `RFM 采用中位数二分：R 阈值为 ${thresholds.recency_days_median ?? '—'} 天、F 阈值为 ${thresholds.frequency_median ?? '—'} 单、M 阈值为 £${thresholds.monetary_gbp_median ?? '—'}；快照日 ${rfm.snapshot_date || '2011-12-10'}。退货行没有原订单号，因此所有退货率都是聚合口径，不能写成"某订单被退货"。`;
  }

  /* ------------------------------------------------------------------ */
  /* 入场动画                                                            */
  /* ------------------------------------------------------------------ */
  function observeReveal() {
    const items = qsa('.reveal');
    if (!('IntersectionObserver' in window)) {
      items.forEach((item) => item.classList.add('in'));
      return;
    }
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add('in');
          observer.unobserve(entry.target);
        }
      });
    }, { threshold: 0.06 });
    items.forEach((item) => observer.observe(item));
  }

  document.addEventListener('DOMContentLoaded', init);
})();
