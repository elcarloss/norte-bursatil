/* Norte Bursátil — interfaz de cliente (sin dependencias externas) */
(function () {
  'use strict';

  var state = {
    horizon: 'long',
    status: null,
    verdicts: { long: null, medium: null },
    ranking: null,
    sector: '',
    techOnly: false,
    filter: '',
    limit: 30,
    detail: null,
    detailHorizon: 'long',
    chartRange: 'ipo',
    chartLog: true,
    sectorChipsBuilt: false,
    searchTimer: null,
    searchResults: [],
    searchActive: -1,
    filterTimer: null,
    pollTimer: null,
    wasRefreshing: false,
    analyzing: ''
  };

  var HORIZON = {
    long: { title: 'Largo plazo', sub: '3 – 5 años', focus: 'Crecimiento del negocio, calidad, valoración y consistencia desde la salida a bolsa.' },
    medium: { title: 'Mediano plazo', sub: '6 – 18 meses', focus: 'Momentum, tendencia, catalizadores de resultados, valoración relativa y riesgo.' }
  };

  var MONTHS = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];

  // ---------------------------------------------------------------------------
  // Utilidades
  // ---------------------------------------------------------------------------

  function $(id) { return document.getElementById(id); }
  function qsa(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }

  function esc(s) {
    if (s === null || s === undefined) return '';
    return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function num(v) {
    if (v === null || v === undefined || v === '') return null;
    var x = Number(v);
    if (!isFinite(x)) return null;
    return x;
  }
  function addCommas(str) {
    var parts = str.split('.');
    var out = '';
    var count = 0;
    for (var i = parts[0].length - 1; i >= 0; i--) {
      out = parts[0].charAt(i) + out;
      count++;
      if (count % 3 === 0 && i > 0) {
        if (parts[0].charAt(i - 1) !== '-') out = ',' + out;
      }
    }
    return parts.length > 1 ? out + '.' + parts[1] : out;
  }
  function fmtNum(v, dec) {
    var x = num(v);
    if (x === null) return 'n/d';
    if (dec === undefined) dec = 2;
    return addCommas(x.toFixed(dec));
  }
  function fmtPct(v, opts) {
    var x = num(v);
    if (x === null) return 'n/d';
    opts = opts || {};
    var dec = opts.dec === undefined ? 1 : opts.dec;
    var s = x.toFixed(dec);
    if (x > 0 && opts.sign !== false) s = '+' + s;
    return s + '%';
  }
  function fmtPrice(v) {
    var x = num(v);
    return x === null ? 'n/d' : '$' + fmtNum(x, 2);
  }
  function fmtX(v) {
    var x = num(v);
    if (x === null) return 'n/d';
    return (x >= 100 ? fmtNum(x, 0) : fmtNum(x, 2)) + 'x';
  }
  function fmtCap(v) {
    var x = num(v);
    if (x === null) return 'n/d';
    var sign = x < 0 ? '-' : '';
    x = Math.abs(x);
    if (x >= 1e12) return sign + '$' + fmtNum(x / 1e12, 2) + ' T';
    if (x >= 1e9) return sign + '$' + fmtNum(x / 1e9, 1) + ' B';
    if (x >= 1e6) return sign + '$' + fmtNum(x / 1e6, 1) + ' M';
    return sign + '$' + fmtNum(x, 0);
  }
  function fmtVol(v) {
    var x = num(v);
    if (x === null) return 'n/d';
    if (x >= 1e9) return fmtNum(x / 1e9, 2) + ' B';
    if (x >= 1e6) return fmtNum(x / 1e6, 1) + ' M';
    if (x >= 1e3) return fmtNum(x / 1e3, 1) + ' k';
    return fmtNum(x, 0);
  }
  function fmtDateStr(s) {
    if (!s) return 'n/d';
    var p = String(s).slice(0, 10).split('-');
    if (p.length !== 3) return String(s);
    var m = parseInt(p[1], 10) - 1;
    var day = parseInt(p[2], 10);
    return day + ' ' + (MONTHS[m] || '') + ' ' + p[0];
  }
  function fmtDateTime(iso) {
    if (!iso) return 'n/d';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    var hh = String(d.getHours()).padStart(2, '0');
    var mm = String(d.getMinutes()).padStart(2, '0');
    return d.getDate() + ' ' + MONTHS[d.getMonth()] + ' ' + d.getFullYear() + ', ' + hh + ':' + mm;
  }
  function clsSign(v, dead) {
    var x = num(v);
    if (x === null || Math.abs(x) < (dead === undefined ? 0.05 : dead)) return 'flat';
    return x > 0 ? 'pos' : 'neg';
  }
  function tierClass(score) {
    var s = num(score) || 0;
    if (s >= 78) return 'tier-a';
    if (s >= 65) return 'tier-b';
    if (s >= 52) return 'tier-c';
    if (s >= 40) return 'tier-d';
    return 'tier-e';
  }
  function avatar(sym) {
    return esc(String(sym || '').replace('.', '').slice(0, 4));
  }
  function sectorPill(es, isTech) {
    return '<span class="pill' + (isTech ? ' pill-tech' : '') + '">' + esc(es || 'Otros') + '</span>';
  }
  function safeUrl(u) {
    if (!u) return '';
    u = String(u);
    if (u.indexOf('http://') === 0 || u.indexOf('https://') === 0) return u;
    return 'https://' + u;
  }

  // ---------------------------------------------------------------------------
  // API
  // ---------------------------------------------------------------------------

  function api(path, opts) {
    return fetch(path, opts).then(function (r) {
      return r.text().then(function (txt) {
        var data = {};
        try { data = txt ? JSON.parse(txt) : {}; } catch (e) { data = { detail: txt }; }
        if (!r.ok) {
          var msg = data && data.detail ? data.detail : ('Error ' + r.status);
          if (typeof msg !== 'string') msg = JSON.stringify(msg);
          throw new Error(msg);
        }
        return data;
      });
    });
  }

  function toast(msg, type, ms) {
    var el = $('toast');
    el.textContent = msg;
    el.className = 'toast' + (type ? ' ' + type : '');
    el.hidden = false;
    clearTimeout(toast._t);
    toast._t = setTimeout(function () { el.hidden = true; }, ms || 4200);
  }
  function showError(err) {
    toast(err && err.message ? err.message : String(err), 'error', 6500);
  }

  // ---------------------------------------------------------------------------
  // Estado global y hero
  // ---------------------------------------------------------------------------

  function loadStatus() {
    return api('/api/status').then(function (st) {
      state.status = st;
      applyStatusUI();
      if (st.refresh && st.refresh.running) {
        state.wasRefreshing = true;
        ensurePolling();
      } else if (state.wasRefreshing) {
        state.wasRefreshing = false;
        stopPolling();
        refreshAfterJob(st);
      }
      return st;
    });
  }

  function applyStatusUI() {
    var st = state.status;
    if (!st) return;
    $('statusText').textContent = st.analyzed + ' acciones · ' + fmtDateStr(st.latest_quote_date);
    $('heroCount').textContent = st.analyzed;
    $('heroTech').textContent = st.tech_count;
    var bm = st.benchmark || {};
    var facts = [];
    if (bm.ret_1y !== undefined && bm.ret_1y !== null) {
      facts.push('<span class="fact-chip">S&amp;P 500 12 m <b class="' + clsSign(bm.ret_1y) + '">' + fmtPct(bm.ret_1y) + '</b></span>');
    }
    if (bm.volatility_1y !== undefined && bm.volatility_1y !== null) {
      facts.push('<span class="fact-chip">Volatilidad del S&amp;P 500 <b>' + fmtPct(bm.volatility_1y, { sign: false }) + '</b></span>');
    }
    facts.push('<span class="fact-chip">Datos al <b>' + esc(fmtDateStr(st.latest_quote_date)) + '</b></span>');
    facts.push('<span class="fact-chip">Cobertura <b>' + st.universe_size + '</b> valores base</span>');
    $('heroFacts').innerHTML = facts.join('');

    var bench = [];
    bench.push('<div class="bench-item"><span>S&amp;P 500 · 12 meses</span><b class="' + clsSign(bm.ret_1y) + '">' + fmtPct(bm.ret_1y) + '</b></div>');
    bench.push('<div class="bench-item"><span>S&amp;P 500 · 5 años</span><b>' + fmtPct(bm.ret_5y) + '</b></div>');
    bench.push('<div class="bench-item"><span>Volatilidad S&amp;P 500</span><b>' + fmtPct(bm.volatility_1y, { sign: false }) + '</b></div>');
    $('benchStrip').innerHTML = bench.join('');

    $('footerUpdated').textContent = 'Última carga de datos: ' + fmtDateTime(st.loaded_at) + ' · ' + st.analyzed + ' acciones analizadas.';

    var r = st.refresh || {};
    var busy = !!r.running;
    $('refreshBtn').disabled = busy;
    $('refreshBtn').classList.toggle('busy', busy);
    $('refreshBar').hidden = !busy;
    if (busy) {
      var pct = r.total ? Math.round(100 * r.done / r.total) : 0;
      $('refreshFill').style.width = pct + '%';
      $('refreshLabel').textContent = 'Actualizando ' + r.done + '/' + r.total;
      $('refreshBtn').classList.add('busy');
      $('statusDot').classList.add('busy');
      $('statusText').textContent = 'Actualizando datos… ' + r.done + ' de ' + r.total;
    } else {
      $('refreshLabel').textContent = 'Actualizar';
      $('statusDot').classList.remove('busy');
    }
    buildSectorChips();
  }

  function ensurePolling() {
    if (state.pollTimer) return;
    state.pollTimer = setInterval(function () {
      loadStatus().catch(function () {});
    }, 1300);
  }
  function stopPolling() {
    if (state.pollTimer) { clearInterval(state.pollTimer); state.pollTimer = null; }
  }

  function refreshAfterJob(st) {
    state.verdicts = { long: null, medium: null };
    var r = st.refresh || {};
    if (r.errors && r.errors.length) {
      toast('Datos actualizados con ' + r.errors.length + ' incidencia(s). Se conservan los últimos datos válidos.', 'error', 6000);
    } else {
      toast('Datos actualizados: ' + st.analyzed + ' acciones al día.', 'success');
    }
    loadVerdict('long').then(function () { return loadVerdict('medium'); }).then(function () {
      renderVerdict();
      return loadRanking();
    }).catch(showError);
  }

  function startRefresh() {
    if (state.status && state.status.refresh && state.status.refresh.running) return;
    $('refreshBtn').disabled = true;
    api('/api/refresh', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ force: true })
    }).then(function (r) {
      state.wasRefreshing = true;
      if (state.status) state.status.refresh = r;
      applyStatusUI();
      ensurePolling();
      toast('Actualizando cotizaciones y fundamentales de todo el universo. Puede tardar ~2 minutos.', '', 5000);
    }).catch(function (e) {
      $('refreshBtn').disabled = false;
      showError(e);
    });
  }

  // ---------------------------------------------------------------------------
  // Horizonte
  // ---------------------------------------------------------------------------

  function setHorizon(h) {
    if (h !== 'long' && h !== 'medium') return;
    state.horizon = h;
    state.limit = 30;
    applyHorizonUI();
    if (state.verdicts[h]) renderVerdict();
    else loadVerdict(h).then(renderVerdict).catch(showError);
    loadRanking();
  }

  function applyHorizonUI() {
    var btns = qsa('.hz-btn');
    btns.forEach(function (b) {
      b.setAttribute('aria-selected', b.getAttribute('data-horizon') === state.horizon ? 'true' : 'false');
    });
    $('horizonFocus').textContent = HORIZON[state.horizon].focus;
    $('verdictTitle').textContent = 'La acción más idónea en el ' + HORIZON[state.horizon].title.toLowerCase();
    $('rankingTitle').textContent = 'Ranking de ' + HORIZON[state.horizon].title.toLowerCase();
  }

  // ---------------------------------------------------------------------------
  // Veredicto
  // ---------------------------------------------------------------------------

  function loadVerdict(h) {
    return api('/api/verdict?horizon=' + h).then(function (data) {
      state.verdicts[h] = data;
      return data;
    });
  }

  function renderVerdict() {
    var v = state.verdicts[state.horizon];
    if (!v || v.empty) {
      $('verdictCard').innerHTML = '<div class="table-empty">Todavía no hay datos suficientes para calcular el veredicto.</div>';
      return;
    }
    var t = v.top;
    var hz = v.meta;
    $('verdictUpdated').innerHTML = 'Generado el ' + esc(fmtDateTime(v.generated_at)) + ' · ' + v.universe_size + ' acciones · horizonte ' + esc(hz.subtitle.toLowerCase());

    var html = '';
    // Cabecera
    html += '<div class="vc-top">';
    html += '<div class="vc-name">';
    html += '<div class="vc-rankline">';
    html += '<span class="pill pill-accent">#1 del ranking</span>';
    html += sectorPill(t.sector_es, t.is_tech);
    html += '<span class="pill pill-amber">' + esc(hz.title) + ' · ' + esc(hz.subtitle) + '</span>';
    html += '</div>';
    html += '<h3>' + esc(t.name) + '<span class="ticker">' + esc(t.symbol) + '</span></h3>';
    html += '<div class="vc-sub">';
    html += '<span class="vc-price">' + fmtPrice(t.price) + '</span>';
    html += '<span class="chg ' + clsSign(t.change_pct, 0.005) + '">' + fmtPct(t.change_pct) + ' hoy</span>';
    html += '<span>Capitalización ' + fmtCap(t.market_cap) + '</span>';
    html += '</div>';
    html += '</div>';
    html += '<div class="score-ring-wrap">';
    html += '<div class="score-ring ' + tierClass(t.score) + '" style="--v:' + Number(t.score || 0).toFixed(1) + '" role="img" aria-label="Puntuación ' + t.score + ' sobre 100"><div class="score-ring-inner"><b>' + fmtNum(t.score, 1) + '</b><small>de 100</small></div></div>';
    html += '<span class="score-ring-label">Puntuación</span>';
    html += '</div>';
    html += '</div>';

    html += '<p class="vc-lead">' + esc(v.lead) + '</p>';

    // Pilares
    html += '<div class="vc-block"><div class="vc-block-title">Tesis de inversión</div><div class="pillars">';
    v.pillars.forEach(function (p) {
      var w = Math.round((p.weight || 0) * 100);
      html += '<div class="pillar"><div class="pillar-head"><h4>' + esc(p.title) + '</h4><span class="pillar-score">' + fmtNum(p.score, 0) + '/100 · peso ' + w + '%</span></div><p>' + esc(p.text) + '</p></div>';
    });
    html += '</div></div>';

    // Por qué gana
    html += '<div class="vc-block"><div class="vc-block-title">Por qué gana</div><div class="why-box">' + esc(v.why_wins) + '</div></div>';

    // Riesgos
    html += '<div class="vc-block"><div class="vc-block-title">Riesgos y qué vigilar</div><ol class="risk-list">';
    (v.risks || []).forEach(function (rk, i) {
      html += '<li class="risk-item"><span class="risk-num">' + (i + 1) + '</span><div class="risk-body"><h4>' + esc(rk.title) + '</h4><p>' + esc(rk.text) + '</p></div></li>';
    });
    html += '</ol></div>';

    // Cómo invertir
    html += '<div class="vc-block"><div class="vc-block-title">Cómo lo aprovecharía un inversionista</div><div class="steps">';
    (v.how_to_invest || []).forEach(function (st, i) {
      html += '<div class="step"><span class="step-num">' + (i + 1) + '</span><h4>' + esc(st.title) + '</h4><p>' + esc(st.text) + '</p></div>';
    });
    html += '</div></div>';

    // Contexto
    html += '<div class="vc-block"><div class="vc-block-title">Contexto del ranking</div><div class="context-box">' + esc(v.context_text) + '</div></div>';
    html += '<p class="disclaimer">' + esc(v.disclaimer) + '</p>';

    $('verdictCard').innerHTML = html;

    // Podio / top 5
    var podium = '';
    (v.runner_ups || []).forEach(function (r, i) {
      podium += '<button type="button" class="podium-item" data-symbol="' + esc(r.symbol) + '" title="Abrir ficha de ' + esc(r.name) + '">';
      podium += '<span class="podium-pos">' + (i + 1) + '</span>';
      podium += '<span class="podium-main">';
      podium += '<span class="podium-sym"><span class="t">' + esc(r.symbol) + '</span><span class="s">' + fmtNum(r.score, 1) + '</span></span>';
      podium += '<span class="podium-name">' + esc(r.name) + ' · ' + esc(r.sector_es) + '</span>';
      podium += '<span class="mini-bar"><i style="width:' + Math.max(2, Math.min(100, Number(r.score))).toFixed(1) + '%"></i></span>';
      podium += '</span></button>';
    });
    $('podiumList').innerHTML = podium;
    var podiumTitle = $('podiumBlock').querySelector('h3');
    if (podiumTitle) podiumTitle.textContent = 'Top 5 del ranking';

    // Líderes por factor
    var icons = { crecimiento: 'Cr', calidad: 'Ca', solidez: 'So', valoracion: 'Va', historia: 'Hi', tendencia: 'Te', analistas: 'An', momentum: 'Mo', catalizadores: 'Ct', riesgo: 'Ri' };
    var leaders = '';
    (v.category_leaders || []).forEach(function (l) {
      var hl = (l.highlights || []).map(function (h) { return h.label + ': ' + h.raw_display; }).join(' · ');
      leaders += '<button type="button" class="leader-item" data-symbol="' + esc(l.symbol) + '" style="width:100%;background:none;cursor:pointer;text-align:left" title="' + esc(hl) + '">';
      leaders += '<span class="leader-ico">' + (icons[l.category] || '•') + '</span>';
      leaders += '<span class="leader-main"><span class="leader-cat">' + esc(l.label) + '</span><span class="leader-sym"><span class="t">' + esc(l.symbol) + '</span><span class="n">' + esc(l.name) + '</span></span></span>';
      leaders += '<span class="leader-score">' + fmtNum(l.score, 0) + '</span></button>';
    });
    $('leadersList').innerHTML = leaders;

    // Zona de riesgo
    var lag = '';
    (v.laggards || []).forEach(function (l) {
      lag += '<button type="button" class="laggard-item" data-symbol="' + esc(l.symbol) + '" style="width:100%;border:0;background:none;cursor:pointer;text-align:left" title="' + esc((l.weaknesses || []).join(' · ')) + '">';
      lag += '<span class="t">' + esc(l.symbol) + ' <span style="color:var(--muted);font-family:var(--font-sans);font-weight:400">' + esc(l.name) + '</span></span>';
      lag += '<span class="s">' + fmtNum(l.score, 1) + '</span></button>';
    });
    $('laggardsList').innerHTML = lag;
  }

  // ---------------------------------------------------------------------------
  // Ranking
  // ---------------------------------------------------------------------------

  function buildSectorChips() {
    if (state.sectorChipsBuilt || !state.status) return;
    var html = '';
    html += '<button type="button" class="chip active" data-chip="all">Todos</button>';
    html += '<button type="button" class="chip chip-tech" data-chip="tech" title="Solo Tecnología y Comunicaciones">Solo tecnología</button>';
    (state.status.sectors || []).forEach(function (s) {
      html += '<button type="button" class="chip" data-chip="sector" data-sector="' + esc(s.sector) + '">' + esc(s.sector) + ' <span style="opacity:.6">' + s.count + '</span></button>';
    });
    $('sectorChips').innerHTML = html;
    state.sectorChipsBuilt = true;
  }

  function updateChipUI() {
    qsa('#sectorChips .chip').forEach(function (c) {
      var active = false;
      if (c.getAttribute('data-chip') === 'all') active = !state.sector && !state.techOnly;
      else if (c.getAttribute('data-chip') === 'tech') active = state.techOnly;
      else active = !state.techOnly && state.sector === c.getAttribute('data-sector');
      c.classList.toggle('active', active);
    });
  }

  function loadRanking() {
    var params = ['horizon=' + state.horizon, 'limit=' + state.limit, 'offset=0'];
    if (state.sector) params.push('sector=' + encodeURIComponent(state.sector));
    if (state.techOnly) params.push('tech_only=true');
    if (state.filter) params.push('q=' + encodeURIComponent(state.filter));
    $('rankBody').innerHTML = '<tr><td colspan="10" class="table-empty">Cargando ranking…</td></tr>';
    return api('/api/rankings?' + params.join('&')).then(function (data) {
      state.ranking = data;
      renderRanking();
      return data;
    }).catch(function (e) {
      $('rankBody').innerHTML = '<tr><td colspan="10" class="table-empty">No se pudo cargar el ranking: ' + esc(e.message) + '</td></tr>';
    });
  }

  function renderRanking() {
    var data = state.ranking;
    if (!data) return;
    var rows = data.rows || [];
    var body = '';
    if (!rows.length) {
      body = '<tr><td colspan="10" class="table-empty">Ninguna acción coincide con los filtros seleccionados.</td></tr>';
    } else {
      rows.forEach(function (r) {
        var m = r.metrics || {};
        var rkCls = r.rank === 1 ? 'rk-top' : (r.rank <= 3 ? 'rk-top2' : '');
        body += '<tr data-symbol="' + esc(r.symbol) + '" tabindex="0" role="button" aria-label="Abrir ficha de ' + esc(r.name) + '">';
        body += '<td class="c-rank ' + rkCls + '">' + r.rank + '</td>';
        body += '<td><div class="stock-cell"><span class="stock-ava">' + avatar(r.symbol) + '</span><div><div><span class="sym">' + esc(r.symbol) + '</span> <span class="sec-tag">' + esc(r.sector_es) + '</span></div><div class="nm">' + esc(r.name) + '</div></div></div></td>';
        body += '<td class="num"><div>' + fmtPrice(r.price) + '</div><div class="' + clsSign(r.change_pct, 0.005) + '" style="font-size:.72rem">' + fmtPct(r.change_pct) + '</div></td>';
        body += '<td><div class="score-cell ' + tierClass(r.score) + '"><span class="bar"><i style="width:' + Math.max(2, Math.min(100, Number(r.score))).toFixed(1) + '%"></i></span><b>' + fmtNum(r.score, 1) + '</b></div></td>';
        body += '<td class="num ' + clsSign(m.cagr_since_ipo) + '">' + fmtPct(m.cagr_since_ipo, { sign: false }) + '</td>';
        body += '<td class="num ' + clsSign(m.ret_1y) + '">' + fmtPct(m.ret_1y) + '</td>';
        body += '<td class="num ' + clsSign(m.drawdown_from_ath, 0.5) + '">' + fmtPct(m.drawdown_from_ath) + '</td>';
        body += '<td class="num col-opt">' + (num(m.forward_pe) === null ? 'n/d' : fmtX(m.forward_pe)) + '</td>';
        body += '<td class="num col-opt ' + clsSign(m.revenue_growth) + '">' + fmtPct(m.revenue_growth) + '</td>';
        body += '<td class="num col-opt"><span class="other-score"><b>' + fmtNum(r.other_score, 1) + '</b><small>#' + r.other_rank + ' ' + (state.horizon === 'long' ? 'mediano' : 'largo') + '</small></span></td>';
        body += '</tr>';
      });
    }
    $('rankBody').innerHTML = body;
    var shown = rows.length ? (rows[0].rank + '–' + rows[rows.length - 1].rank) : '0';
    var extra = state.sector ? ' · sector ' + state.sector : (state.techOnly ? ' · solo tecnología' : '');
    if (state.filter) extra += ' · filtro "' + state.filter + '"';
    var filtered = !!(state.sector || state.techOnly || state.filter);
    var countTxt = filtered
      ? 'Mostrando ' + rows.length + ' de ' + data.total + ' acciones (puestos ' + shown + ' del ranking general)' + extra
      : 'Mostrando puestos ' + shown + ' de ' + data.total + ' acciones' + extra;
    $('tableCount').textContent = countTxt + ' · ordenado por puntuación de ' + HORIZON[state.horizon].title.toLowerCase();
    $('showMoreBtn').hidden = rows.length >= data.total;
    $('rankingNote').textContent = 'Horizonte ' + HORIZON[state.horizon].title.toLowerCase() + ' (' + HORIZON[state.horizon].sub + ') · puntuación 0–100.';
  }

  // ---------------------------------------------------------------------------
  // Buscador y análisis bajo demanda
  // ---------------------------------------------------------------------------

  function openSearch() {
    $('searchResults').hidden = false;
    $('searchInput').setAttribute('aria-expanded', 'true');
  }
  function closeSearch() {
    $('searchResults').hidden = true;
    $('searchInput').setAttribute('aria-expanded', 'false');
    state.searchActive = -1;
  }

  function runSearch(q) {
    q = (q || '').trim();
    if (!q) { closeSearch(); $('searchResults').innerHTML = ''; return; }
    api('/api/search?q=' + encodeURIComponent(q)).then(function (data) {
      state.searchResults = data.results || [];
      state.searchActive = -1;
      renderSearchResults(q);
      openSearch();
    }).catch(function () {
      state.searchResults = [];
      renderSearchResults(q);
      openSearch();
    });
  }

  function renderSearchResults(q) {
    var res = state.searchResults;
    var html = '';
    if (!res.length) {
      html = '<div class="sr-empty">Sin coincidencias para "' + esc(q) + '". Prueba con el ticker exacto (por ejemplo CRWD, RDDT, ARM).</div>';
    } else {
      res.forEach(function (r, i) {
        var busy = state.analyzing === r.symbol;
        html += '<button type="button" class="sr-item' + (i === state.searchActive ? ' active' : '') + '" role="option" data-idx="' + i + '" data-symbol="' + esc(r.symbol) + '" data-analyzed="' + (r.analyzed ? '1' : '0') + '"' + (busy ? ' disabled' : '') + '>';
        html += '<span class="sr-sym">' + esc(r.symbol) + '</span>';
        html += '<span class="sr-name">' + esc(r.name) + '</span>';
        html += '<span class="sr-tag' + (r.analyzed ? '' : ' new') + '">' + (busy ? 'Analizando…' : (r.analyzed ? 'Ver ficha' : '+ Analizar')) + '</span>';
        html += '</button>';
      });
      html += '<div class="sr-hint">' + (q ? 'Pulsa Enter para analizar «' + esc(q.toUpperCase()) + '» · ' : '') + 'cualquier acción cotizada en EE. UU.</div>';
    }
    $('searchResults').innerHTML = html;
  }

  function handleSearchKey(e) {
    var items = qsa('#searchResults .sr-item');
    if (e.key === 'Escape') { closeSearch(); $('searchInput').blur(); return; }
    if (e.key === 'ArrowDown' && items.length) {
      e.preventDefault();
      state.searchActive = (state.searchActive + 1) % items.length;
      highlightSearch(items);
      if ($('searchResults').hidden) openSearch();
    } else if (e.key === 'ArrowUp' && items.length) {
      e.preventDefault();
      state.searchActive = (state.searchActive - 1 + items.length) % items.length;
      highlightSearch(items);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (state.searchActive >= 0 && items[state.searchActive]) {
        items[state.searchActive].click();
      } else {
        var q = $('searchInput').value.trim();
        if (!q) return;
        var exact = null;
        for (var i = 0; i < state.searchResults.length; i++) {
          if (state.searchResults[i].symbol.toUpperCase() === q.toUpperCase()) { exact = state.searchResults[i]; break; }
        }
        if (exact) {
          if (exact.analyzed) openStock(exact.symbol);
          else analyzeSymbol(exact.symbol);
        } else {
          analyzeSymbol(q);
        }
      }
    }
  }

  function highlightSearch(items) {
    items.forEach(function (it, i) { it.classList.toggle('active', i === state.searchActive); });
  }

  function pickSearchItem(symbol, analyzed) {
    closeSearch();
    if (analyzed === '1') {
      openStock(symbol);
    } else {
      analyzeSymbol(symbol);
    }
  }

  function analyzeSymbol(ticker) {
    ticker = String(ticker || '').trim().toUpperCase();
    if (!ticker || state.analyzing) return;
    state.analyzing = ticker;
    renderSearchResults($('searchInput').value.trim());
    toast('Analizando ' + ticker + '… descargando historial desde su salida a bolsa y fundamentales.', '', 3000);
    api('/api/analyze', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ticker: ticker })
    }).then(function (detail) {
      state.analyzing = '';
      state.verdicts = { long: null, medium: null };
      $('searchInput').value = '';
      closeSearch();
      toast(ticker + ' añadida al análisis. Ranking y veredicto recalculados.', 'success');
      return loadStatus().catch(function () {}).then(function () {
        return Promise.all([loadVerdict('long'), loadVerdict('medium')]);
      }).then(function () {
        renderVerdict();
        return loadRanking();
      }).then(function () {
        openStock(detail.symbol, detail);
      });
    }).catch(function (e) {
      state.analyzing = '';
      renderSearchResults($('searchInput').value.trim());
      toast(e.message || 'No se pudo analizar la acción.', 'error', 7000);
    });
  }

  // ---------------------------------------------------------------------------
  // Ficha de acción (modal)
  // ---------------------------------------------------------------------------

  function openStock(symbol, preloaded) {
    symbol = String(symbol || '').trim().toUpperCase();
    if (!symbol) return;
    var modal = $('stockModal');
    var content = $('stockModalContent');
    modal.hidden = false;
    document.body.classList.add('no-scroll');
    modal.scrollTop = 0;
    modal.querySelector('.modal-panel').scrollTop = 0;
    content.innerHTML = '<div style="padding:20px 0"><div class="skeleton sk-lg"></div><div class="skeleton sk-md"></div><div class="skeleton sk-sm"></div></div>';
    try { history.replaceState(null, '', '#accion=' + encodeURIComponent(symbol)); } catch (e) {}

    function apply(detail) {
      state.detail = detail;
      state.detailHorizon = state.horizon;
      state.chartRange = 'ipo';
      state.chartLog = true;
      renderStockModal();
      modal.scrollTop = 0;
    }
    if (preloaded && preloaded.symbol) {
      apply(preloaded);
      return;
    }
    api('/api/stock/' + encodeURIComponent(symbol)).then(apply).catch(function (e) {
      content.innerHTML = '<div class="table-empty" style="padding:40px 10px">' + esc(e.message) + '</div>';
    });
  }

  function quoteState(m) {
    var st = String(m.market_state || '').toLowerCase();
    var label = 'Cotización';
    if (st === 'open') label = 'Mercado abierto';
    else if (st === 'closed' || st === 'close') label = 'Mercado cerrado';
    else if (st.indexOf('pre') === 0) label = 'Pre-apertura';
    else if (st.indexOf('post') === 0) label = 'Post-cierre';
    return label + ' · ' + fmtDateStr(m.quote_date || m.price_date || '');
  }

  function statRow(label, value, cls) {
    return '<div class="stat-row"><span>' + esc(label) + '</span><b' + (cls ? ' class="' + cls + '"' : '') + '>' + value + '</b></div>';
  }
  function statGroup(title, rows) {
    return '<div class="stat-sect">' + esc(title) + '</div>' + rows.join('');
  }

  function buildStatsHTML(m) {
    var valuation = [
      statRow('Capitalización', fmtCap(m.market_cap)),
      statRow('P/E actual', m.pe === null || m.pe === undefined ? 'n/d' : fmtX(m.pe)),
      statRow('P/E proyectado', m.forward_pe === null || m.forward_pe === undefined ? 'n/d' : fmtX(m.forward_pe)),
      statRow('PEG', m.peg === null || m.peg === undefined ? 'n/d' : fmtNum(m.peg, 2)),
      statRow('EV / EBITDA', m.ev_ebitda === null || m.ev_ebitda === undefined ? 'n/d' : fmtX(m.ev_ebitda)),
      statRow('Precio / Ventas', m.ps === null || m.ps === undefined ? 'n/d' : fmtX(m.ps)),
      statRow('Rendimiento FCF', fmtPct(m.fcf_yield, { sign: false }))
    ];
    var analysts = [
      statRow('Consenso', esc(m.analyst_rating || 'n/d') + (m.analyst_count ? ' (' + m.analyst_count + ')' : '')),
      statRow('Precio objetivo', fmtPrice(m.target_price)),
      statRow('Potencial al objetivo', fmtPct(m.target_upside), clsSign(m.target_upside)),
      statRow('Crecimiento BPA 3 años', fmtPct(m.eps_growth_fcst_3y, { sign: false }))
    ];
    var growth = [
      statRow('Ingresos TTM', fmtCap(m.revenue_ttm)),
      statRow('Crecimiento de ingresos', fmtPct(m.revenue_growth), clsSign(m.revenue_growth)),
      statRow('BPA TTM', m.eps_ttm === null || m.eps_ttm === undefined ? 'n/d' : '$' + fmtNum(m.eps_ttm, 2)),
      statRow('Crecimiento del BPA', fmtPct(m.eps_growth), clsSign(m.eps_growth)),
      statRow('Margen bruto', fmtPct(m.gross_margin, { sign: false })),
      statRow('Margen operativo', fmtPct(m.operating_margin, { sign: false })),
      statRow('Margen de FCF', fmtPct(m.fcf_margin, { sign: false })),
      statRow('ROIC', fmtPct(m.roic, { sign: false }))
    ];
    var solvency = [
      statRow('Flujo de caja libre', fmtCap(m.fcf)),
      statRow('Caja neta', fmtCap(m.net_cash)),
      statRow('Deuda / Patrimonio', fmtNum(m.debt_equity, 2)),
      statRow('Razón corriente', fmtNum(m.current_ratio, 2)),
      statRow('Años con beneficio', fmtPct(m.profitable_years_share, { sign: false, dec: 0 }))
    ];
    var market = [
      statRow('Salida a bolsa', m.ipo_date ? fmtDateStr(m.ipo_date) : (m.ipo_history_start ? fmtDateStr(m.ipo_history_start) : 'n/d')),
      statRow('Años cotizando', m.years_listed === null || m.years_listed === undefined ? 'n/d' : fmtNum(m.years_listed, 1) + ' años'),
      statRow('CAGR desde IPO', fmtPct(m.cagr_since_ipo, { sign: false }), clsSign(m.cagr_since_ipo)),
      statRow('Retorno 12 meses', fmtPct(m.ret_1y), clsSign(m.ret_1y)),
      statRow('Volatilidad anualizada', fmtPct(m.volatility_1y, { sign: false })),
      statRow('Beta (5 años)', fmtNum(m.beta, 2)),
      statRow('RSI (14)', fmtNum(m.rsi, 1)),
      statRow('Media 50 sesiones', fmtPrice(m.ma50)),
      statRow('Media 200 sesiones', fmtPrice(m.ma200))
    ];
    var h = '<div class="stat-grid">';
    h += '<div class="stat-col">' + statGroup('Valoración', valuation) + statGroup('Analistas', analysts) + '</div>';
    h += '<div class="stat-col">' + statGroup('Crecimiento y rentabilidad', growth) + statGroup('Solidez financiera', solvency) + '</div>';
    h += '<div class="stat-col">' + statGroup('Bolsa y riesgo', market) + '</div>';
    h += '</div>';
    return h;
  }

  function buildBreakdownHTML(scoreRec, hzKey) {
    var h = '';
    h += '<div class="detail-card breakdown-card"><h3>Desglose de la puntuación · ' + esc(HORIZON[hzKey].title) + ' (' + esc(HORIZON[hzKey].sub) + ')</h3>';
    h += '<p style="font-size:.82rem;color:var(--muted);margin-bottom:12px;line-height:1.6">Cada factor se puntúa de 0 a 100 por percentil dentro del universo; la categoría pondera sus factores y la nota final pondera las categorías. Despliega cada categoría para auditar los números. <span class="f-imputed" title="Dato no disponible: se asigna puntuación neutra (50) salvo penalización">*</span> = dato imputado.</p>';
    h += '<div class="cat-rows">';
    scoreRec.categories.forEach(function (c) {
      h += '<details class="cat-row ' + tierClass(c.score) + '">';
      h += '<summary><span class="cat-label">' + esc(c.label) + '</span><span class="cat-weight">peso ' + Math.round(c.weight * 100) + '%</span><span class="cat-bar"><i style="width:' + Math.max(2, Math.min(100, Number(c.score))).toFixed(1) + '%"></i></span><span class="cat-score">' + fmtNum(c.score, 1) + '</span></summary>';
      h += '<table class="factor-table"><thead><tr><th>Factor</th><th class="num">Valor</th><th class="num">Puntuación</th><th class="num">Peso en categoría</th><th class="num">Aporte a la nota</th></tr></thead><tbody>';
      c.factors.forEach(function (f) {
        h += '<tr>';
        h += '<td class="f-name">' + esc(f.label) + (f.imputed ? '<span class="f-imputed" title="Dato no disponible en la fuente: puntuación neutra o penalizada">*</span>' : '') + '</td>';
        h += '<td class="num">' + esc(f.raw_display) + '</td>';
        h += '<td class="num"><span class="f-score"><i><b style="width:' + Math.max(0, Math.min(100, Number(f.score))).toFixed(1) + '%"></b></i>' + fmtNum(f.score, 0) + '</span></td>';
        h += '<td class="num">' + Math.round(f.weight * 100) + '%</td>';
        h += '<td class="num">' + fmtNum(f.contribution, 1) + ' pts</td>';
        h += '</tr>';
      });
      h += '</tbody></table></details>';
    });
    h += '</div></div>';
    return h;
  }

  function buildPlainSummaryHTML(ps) {
    var h = '<div class="detail-card plain-card"><h3>' + esc(ps.title) + '</h3>';
    h += '<p class="plain-lead">' + esc(ps.lead) + '</p>';
    if (ps.points && ps.points.length) {
      h += '<div class="plain-points">';
      ps.points.forEach(function (p) {
        h += '<div class="plain-point tone-' + esc(p.tone || 'neutral') + '"><div class="pp-label">' + esc(p.label) + '</div><p>' + esc(p.text) + '</p></div>';
      });
      h += '</div>';
    }
    if (ps.balance) h += '<p class="plain-text"><b>En balance.</b> ' + esc(ps.balance) + '</p>';
    if (ps.decision) h += '<p class="plain-text"><b>Qué significa para ti.</b> ' + esc(ps.decision) + '</p>';
    if (ps.watch && ps.watch.length) {
      h += '<div class="plain-watch"><div class="pw-title">Qué vigilar</div><ul>';
      ps.watch.forEach(function (w) { h += '<li>' + esc(w) + '</li>'; });
      h += '</ul></div>';
    }
    if (ps.note) h += '<p class="plain-note">' + esc(ps.note) + '</p>';
    h += '</div>';
    return h;
  }

  function renderStockModal() {
    var d = state.detail;
    if (!d) return;
    var m = d.metrics;
    var hz = state.detailHorizon;
    var sc = d.scores[hz];
    var narr = d.narratives[hz];
    var other = hz === 'long' ? 'medium' : 'long';
    var q = d.data_quality || {};
    var h = '';

    // Cabecera
    h += '<div class="stock-head"><div>';
    h += '<div class="stock-id"><span class="stock-ava">' + avatar(d.symbol) + '</span><div>';
    h += '<h2 id="stockModalTitle">' + esc(m.name) + '<span class="ticker-chip">' + esc(d.symbol) + '</span></h2>';
    h += '<div class="stock-meta">' + sectorPill(m.sector_es, m.is_tech) + '<span class="pill">' + esc(m.exchange || 'EE. UU.') + '</span>';
    if (m.industry) h += '<span class="pill">' + esc(m.industry) + '</span>';
    if (m.years_listed !== null && m.years_listed !== undefined) h += '<span class="pill">' + fmtNum(m.years_listed, 1) + ' años en bolsa</span>';
    h += '</div></div></div>';
    if (m.description) {
      h += '<details class="desc-details"><summary>Acerca de la empresa</summary><p>' + esc(m.description) + '</p></details>';
    }
    h += '</div>';
    h += '<div class="stock-quote"><div class="price">' + fmtPrice(m.price) + '</div><div class="sub"><span class="chg ' + clsSign(m.change_pct, 0.005) + '">' + fmtPct(m.change_pct) + '</span> hoy · ' + esc(quoteState(m)) + '</div><div class="sub">Capitalización ' + fmtCap(m.market_cap) + '</div></div>';
    h += '</div>';

    // Tarjetas de horizonte
    h += '<div class="stock-scores">';
    ['long', 'medium'].forEach(function (k) {
      var sk = d.scores[k];
      var st = (d.narratives[k] && d.narratives[k].stance) || {};
      h += '<button type="button" class="score-card' + (k === hz ? ' active' : '') + '" data-detail-horizon="' + k + '" aria-pressed="' + (k === hz ? 'true' : 'false') + '">';
      h += '<div class="sc-top"><div><div class="sc-title">' + esc(HORIZON[k].title) + ' · ' + esc(HORIZON[k].sub) + '</div><div class="sc-value">' + fmtNum(sk.score, 1) + '<small> /100</small></div></div>';
      h += '<div class="score-ring ' + tierClass(sk.score) + '" style="--v:' + Number(sk.score).toFixed(1) + ';width:64px;height:64px"><div class="score-ring-inner"><b style="font-size:1.05rem">' + fmtNum(sk.score, 0) + '</b></div></div></div>';
      h += '<div class="sc-desc">Puesto <strong>#' + sk.rank + '</strong> de ' + (st.total || '—') + ' · ' + esc(st.label || '') + '</div>';
      h += '</button>';
    });
    h += '</div>';

    // Grid principal: gráfico + métricas
    h += '<div class="detail-grid">';
    h += '<div class="detail-card"><div class="chart-head"><h3>Evolución del precio</h3><div class="chart-tools">';
    h += '<div class="seg" role="group" aria-label="Rango del gráfico">';
    h += '<button type="button" data-range="ipo" class="' + (state.chartRange === 'ipo' ? 'active' : '') + '">Desde IPO</button>';
    h += '<button type="button" data-range="5y" class="' + (state.chartRange === '5y' ? 'active' : '') + '">5 años</button>';
    h += '<button type="button" data-range="1y" class="' + (state.chartRange === '1y' ? 'active' : '') + '">1 año</button>';
    h += '</div>';
    h += '<button type="button" class="chip" id="chartLogBtn" title="Alterna escala logarítmica y lineal en el gráfico desde IPO" style="padding:4px 10px;font-size:.72rem">' + (state.chartLog ? 'Escala log ✓' : 'Escala lineal') + '</button>';
    h += '</div></div>';
    h += '<div class="chart-box" id="priceChart"></div>';
    h += '<div class="chart-stats">';
    h += '<div class="chart-stat"><span>Máximo histórico</span><b>' + fmtPrice(m.ath) + '</b></div>';
    h += '<div class="chart-stat"><span>Mínimo histórico</span><b>' + fmtPrice(m.atl) + '</b></div>';
    h += '<div class="chart-stat"><span>CAGR desde IPO</span><b class="' + clsSign(m.cagr_since_ipo) + '">' + fmtPct(m.cagr_since_ipo, { sign: false }) + '</b></div>';
    h += '<div class="chart-stat"><span>Máx. caída desde IPO</span><b class="neg">' + fmtPct(m.max_drawdown_ipo) + '</b></div>';
    h += '</div>';
    h += '<p id="chartNote" style="font-size:.72rem;color:var(--faint);margin-top:10px;line-height:1.5">' + chartNoteText() + '</p>';
    h += '</div>';
    h += '<div class="detail-card"><h3>Métricas clave</h3>' + buildStatsHTML(m) + '</div>';
    h += '</div>';

    // Narrativa
    if (narr) {
      h += '<div class="detail-card" style="margin-top:18px"><h3>Veredicto para esta acción · ' + esc(HORIZON[hz].title) + '</h3>';
      h += '<div class="narr-stance"><span class="stance-badge stance-' + esc(narr.stance.tone) + '">' + esc(narr.stance.label) + '</span><span style="font-size:.8rem;color:var(--muted)">Percentil ' + fmtNum(narr.stance.percentile, 0) + ' del universo · ' + esc(HORIZON[hz].title) + '</span></div>';
      h += '<p class="narr-summary">' + esc(narr.summary) + '</p>';
      h += '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:14px">';
      h += '<div><div style="font-size:.7rem;letter-spacing:.12em;text-transform:uppercase;color:var(--accent);font-weight:600;margin-bottom:8px">A favor</div>';
      (narr.strengths || []).forEach(function (s) {
        h += '<div class="strength-item"><div class="si-head">' + esc(s.title) + '<span>' + fmtNum(s.score, 0) + '/100</span></div><p>' + esc(s.text) + '</p></div>';
      });
      h += '</div><div><div style="font-size:.7rem;letter-spacing:.12em;text-transform:uppercase;color:var(--amber);font-weight:600;margin-bottom:8px">En contra</div>';
      (narr.weaknesses || []).forEach(function (w) {
        h += '<div class="weak-item"><div class="si-head">' + esc(w.title) + '<span>' + fmtNum(w.score, 0) + '/100</span></div><p>' + esc(w.text) + '</p></div>';
      });
      (narr.risks || []).slice(0, 2).forEach(function (r) {
        h += '<div class="risk-item" style="margin-bottom:8px"><span class="risk-num">!</span><div class="risk-body"><h4>' + esc(r.title) + '</h4><p>' + esc(r.text) + '</p></div></div>';
      });
      h += '</div></div>';
      if (narr.how_to_invest && narr.how_to_invest.length) {
        h += '<div class="vc-block" style="margin-top:18px"><div class="vc-block-title">Cómo entrar y gestionar la posición</div><div class="steps" style="grid-template-columns:repeat(auto-fit,minmax(240px,1fr))">';
        narr.how_to_invest.forEach(function (st, i) {
          h += '<div class="step"><span class="step-num">' + (i + 1) + '</span><h4>' + esc(st.title) + '</h4><p>' + esc(st.text) + '</p></div>';
        });
        h += '</div></div>';
      }
      h += '</div>';
    }

    // Desglose
    if (sc) h += buildBreakdownHTML(sc, hz);

    // Resumen en lenguaje sencillo
    if (narr && narr.plain_summary) h += buildPlainSummaryHTML(narr.plain_summary);

    // Pie
    var comps = q.components || {};
    var compTxt = [];
    if (comps.overview) compTxt.push('perfil y cotización');
    if (comps.stats) compTxt.push('fundamentales y ratios');
    if (comps.history) compTxt.push('historial diario 5 años');
    if (comps.ipo) compTxt.push('historial desde IPO');
    h += '<div class="detail-foot"><span>Datos obtenidos: ' + esc(fmtDateTime(q.fetched_at)) + ' · ' + esc(compTxt.join(', ') || 'sin datos') + ' · Fuentes: StockAnalysis (S&P Global · Polygon) y CNBC.</span><span>Otro horizonte: #' + (d.scores[other].rank) + ' con ' + fmtNum(d.scores[other].score, 1) + ' pts</span></div>';
    if (q.errors && Object.keys(q.errors).length) {
      h += '<div class="detail-foot" style="color:var(--amber)">Avisos de datos: ' + esc(Object.keys(q.errors).join(', ')) + '. Se muestran los últimos datos válidos disponibles.</div>';
    }
    h += '<p class="detail-disclaimer">' + esc(d.disclaimer) + '</p>';

    $('stockModalContent').innerHTML = h;

    // Eventos internos
    qsa('[data-detail-horizon]', $('stockModalContent')).forEach(function (b) {
      b.addEventListener('click', function () {
        var k = b.getAttribute('data-detail-horizon');
        if (k === state.detailHorizon) return;
        state.detailHorizon = k;
        renderStockModal();
      });
    });
    qsa('[data-range]', $('stockModalContent')).forEach(function (b) {
      b.addEventListener('click', function () {
        state.chartRange = b.getAttribute('data-range');
        qsa('[data-range]', $('stockModalContent')).forEach(function (x) { x.classList.toggle('active', x === b); });
        drawChart();
        var note = $('chartNote');
        if (note) note.textContent = chartNoteText();
      });
    });
    var logBtn = $('chartLogBtn');
    if (logBtn) {
      logBtn.addEventListener('click', function () {
        state.chartLog = !state.chartLog;
        logBtn.textContent = state.chartLog ? 'Escala log ✓' : 'Escala lineal';
        if (state.chartRange === 'ipo') drawChart();
      });
    }
    drawChart();
  }

  function chartNoteText() {
    if (state.chartRange === 'ipo') {
      var d = state.detail;
      var basis = d && d.metrics && d.metrics.history_basis_label ? d.metrics.history_basis_label : 'desde la salida a bolsa';
      return 'Serie trimestral ' + basis + ' (cierres ajustados por splits; el retorno no incluye dividendos). ' + (state.chartLog ? 'Escala logarítmica activa.' : 'Escala lineal activa.');
    }
    if (state.chartRange === '5y') return 'Cierre diario ajustado de los últimos 5 años (incluye dividendos y splits).';
    return 'Cierre diario ajustado de los últimos 12 meses (incluye dividendos y splits).';
  }

  // ---------------------------------------------------------------------------
  // Gráfico SVG interactivo
  // ---------------------------------------------------------------------------

  function axisPrice(v) {
    if (v >= 1000) return '$' + fmtNum(v, 0);
    if (v >= 100) return '$' + fmtNum(v, 0);
    if (v >= 10) return '$' + fmtNum(v, 1);
    return '$' + fmtNum(v, 2);
  }

  function drawChart() {
    var host = $('priceChart');
    if (!host || !state.detail) return;
    var d = state.detail;
    var pts = [];
    var mode = state.chartRange;
    if (mode === 'ipo') {
      var ipo = (d.chart && d.chart.ipo) || [];
      for (var i = 0; i < ipo.length; i++) pts.push({ t: ipo[i].t, v: ipo[i].c, o: ipo[i].o, h: ipo[i].h, l: ipo[i].l, vol: ipo[i].v, cierre: ipo[i].c });
    } else {
      var daily = (d.chart && d.chart.daily) || { t: [], a: [] };
      var nD = daily.t.length;
      var start = mode === '1y' ? Math.max(0, nD - 252) : 0;
      for (var j = start; j < nD; j++) pts.push({
        t: daily.t[j],
        v: daily.a[j],
        o: daily.o ? daily.o[j] : null,
        h: daily.h ? daily.h[j] : null,
        l: daily.l ? daily.l[j] : null,
        vol: daily.v ? daily.v[j] : null,
        cierre: daily.c ? daily.c[j] : null,
        previo: j > 0 ? daily.a[j - 1] : null
      });
    }
    if (pts.length < 2) {
      host.innerHTML = '<div class="chart-empty">Sin historial de precios suficiente para graficar esta acción.</div>';
      return;
    }
    var W = Math.max(host.clientWidth || 620, 300);
    var H = W < 560 ? 250 : 300;
    var padL = 54, padR = 16, padT = 20, padB = 26;
    var plotW = W - padL - padR, plotH = H - padT - padB;

    var vals = [];
    for (var k = 0; k < pts.length; k++) {
      vals.push(pts[k].v);
      if (mode === 'ipo') { if (pts[k].h) vals.push(pts[k].h); if (pts[k].l) vals.push(pts[k].l); }
    }
    var vmin = Math.min.apply(null, vals), vmax = Math.max.apply(null, vals);
    if (!(vmax > vmin)) { vmax = vmin * 1.1 + 0.01; vmin = Math.max(0, vmin * 0.9); }
    var useLog = state.chartLog && mode === 'ipo' && vmin > 0;
    var lo, hi;
    if (useLog) { lo = vmin / 1.15; hi = vmax * 1.18; }
    else { var span = vmax - vmin; lo = Math.max(0, vmin - span * 0.08); hi = vmax + span * 0.10; }

    function yOf(v) {
      if (useLog) {
        var a = Math.log(lo), b = Math.log(hi);
        return padT + (b - Math.log(v)) / (b - a) * plotH;
      }
      return padT + (hi - v) / (hi - lo) * plotH;
    }
    function xOf(i) { return padL + (i / (pts.length - 1)) * plotW; }

    var svg = '';
    svg += '<svg viewBox="0 0 ' + W + ' ' + H + '" width="' + W + '" height="' + H + '" role="img" aria-label="Evolución del precio de ' + esc(d.symbol) + '">';
    svg += '<defs><linearGradient id="areaGrad" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#4ade9f" stop-opacity="0.26"/><stop offset="100%" stop-color="#4ade9f" stop-opacity="0"/></linearGradient></defs>';

    // Grid horizontal y etiquetas Y
    var NT = 5;
    for (var t = 0; t < NT; t++) {
      var frac = t / (NT - 1);
      var gv = useLog ? Math.exp(Math.log(lo) + (Math.log(hi) - Math.log(lo)) * (1 - frac)) : lo + (hi - lo) * (1 - frac);
      var gy = padT + frac * plotH;
      svg += '<line x1="' + padL + '" y1="' + gy.toFixed(1) + '" x2="' + (W - padR) + '" y2="' + gy.toFixed(1) + '" stroke="rgba(148,163,184,0.11)" stroke-width="1"/>';
      svg += '<text x="' + (padL - 8) + '" y="' + (gy + 3.5).toFixed(1) + '" text-anchor="end" fill="#8c9cb5" font-size="10.5" font-family="Inter,Segoe UI,system-ui,sans-serif">' + axisPrice(gv) + '</text>';
    }

    // Etiquetas X
    var NX = W < 560 ? 4 : 6;
    for (var xi = 0; xi < NX; xi++) {
      var idx = Math.round(xi * (pts.length - 1) / (NX - 1));
      var px = xOf(idx);
      var dt = pts[idx].t;
      var lab = mode === '1y' ? (MONTHS[parseInt(dt.slice(5, 7), 10) - 1] + ' ' + dt.slice(2, 4)) : dt.slice(0, 4);
      var anchor = xi === 0 ? 'start' : (xi === NX - 1 ? 'end' : 'middle');
      svg += '<line x1="' + px.toFixed(1) + '" y1="' + padT + '" x2="' + px.toFixed(1) + '" y2="' + (H - padB) + '" stroke="rgba(148,163,184,0.06)" stroke-width="1"/>';
      svg += '<text x="' + px.toFixed(1) + '" y="' + (H - 7) + '" text-anchor="' + anchor + '" fill="#7b8ba3" font-size="10.5" font-family="Inter,Segoe UI,system-ui,sans-serif">' + lab + '</text>';
    }

    // Línea y área
    var line = '';
    for (var p = 0; p < pts.length; p++) line += (p === 0 ? 'M' : 'L') + xOf(p).toFixed(1) + ' ' + yOf(pts[p].v).toFixed(1);
    var area = line + 'L' + xOf(pts.length - 1).toFixed(1) + ' ' + (padT + plotH) + 'L' + xOf(0).toFixed(1) + ' ' + (padT + plotH) + 'Z';
    svg += '<path d="' + area + '" fill="url(#areaGrad)"/>';
    svg += '<path d="' + line + '" fill="none" stroke="#4ade9f" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>';

    // Marcadores de máximo y mínimo históricos (solo vista IPO)
    if (mode === 'ipo') {
      var iMax = 0, iMin = 0;
      for (var q = 1; q < pts.length; q++) {
        if ((pts[q].h || pts[q].v) > (pts[iMax].h || pts[iMax].v)) iMax = q;
        if ((pts[q].l || pts[q].v) < (pts[iMin].l || pts[iMin].v)) iMin = q;
      }
      var mh = pts[iMax].h || pts[iMax].v, ml = pts[iMin].l || pts[iMin].v;
      var mx = xOf(iMax), my = yOf(mh), mnx = xOf(iMin), mny = yOf(ml);
      var lxMax = Math.min(Math.max(mx, padL + 46), W - padR - 46);
      var lyMax = Math.max(padT + 10, my - 9);
      svg += '<circle cx="' + mx.toFixed(1) + '" cy="' + my.toFixed(1) + '" r="3.5" fill="#ffb454" stroke="#0c1729" stroke-width="1.5"/>';
      svg += '<text x="' + lxMax.toFixed(1) + '" y="' + lyMax.toFixed(1) + '" text-anchor="middle" fill="#ffb454" font-size="10.5" font-weight="600" font-family="Inter,Segoe UI,system-ui,sans-serif">Máx. hist. ' + esc(axisPrice(mh)) + '</text>';
      var lxMin = Math.min(Math.max(mnx, padL + 46), W - padR - 46);
      var lyMin = Math.min(padT + plotH - 2, mny + 16);
      svg += '<circle cx="' + mnx.toFixed(1) + '" cy="' + mny.toFixed(1) + '" r="3.5" fill="#f87171" stroke="#0c1729" stroke-width="1.5"/>';
      svg += '<text x="' + lxMin.toFixed(1) + '" y="' + lyMin.toFixed(1) + '" text-anchor="middle" fill="#fca5a5" font-size="10.5" font-weight="600" font-family="Inter,Segoe UI,system-ui,sans-serif">Mín. hist. ' + esc(axisPrice(ml)) + '</text>';
    }

    // Precio actual: línea guía y punto
    var lastV = pts[pts.length - 1].v;
    var lastX = xOf(pts.length - 1), lastY = yOf(lastV);
    svg += '<line x1="' + padL + '" y1="' + lastY.toFixed(1) + '" x2="' + (W - padR) + '" y2="' + lastY.toFixed(1) + '" stroke="rgba(74,222,159,0.35)" stroke-width="1" stroke-dasharray="3 4"/>';
    svg += '<circle cx="' + lastX.toFixed(1) + '" cy="' + lastY.toFixed(1) + '" r="4" fill="#4ade9f" stroke="#0c1729" stroke-width="2"/>';

    // Capa de interacción
    svg += '<g id="chartHover" style="display:none"><line id="hoverLine" x1="0" y1="' + padT + '" x2="0" y2="' + (H - padB) + '" stroke="rgba(233,238,247,0.35)" stroke-width="1" stroke-dasharray="3 3"/><circle id="hoverDot" cx="0" cy="0" r="4.5" fill="#e9eef7" stroke="#0c1729" stroke-width="2"/></g>';
    svg += '<rect x="' + padL + '" y="' + padT + '" width="' + plotW + '" height="' + plotH + '" fill="transparent" id="chartHit" style="cursor:crosshair"/>';
    svg += '</svg>';
    svg += '<div class="chart-tip" id="chartTip"></div>';
    host.innerHTML = svg;

    var hit = host.querySelector('#chartHit');
    var hoverG = host.querySelector('#chartHover');
    var hoverLine = host.querySelector('#hoverLine');
    var hoverDot = host.querySelector('#hoverDot');
    var tip = host.querySelector('#chartTip');
    if (!hit) return;
    function move(ev) {
      var rect = host.getBoundingClientRect();
      var mx = (ev.clientX - rect.left) * (W / rect.width);
      var ratio = (mx - padL) / plotW;
      var i = Math.round(Math.max(0, Math.min(1, ratio)) * (pts.length - 1));
      var pt = pts[i];
      var hx = xOf(i), hy = yOf(pt.v);
      hoverG.style.display = '';
      hoverLine.setAttribute('x1', hx.toFixed(1));
      hoverLine.setAttribute('x2', hx.toFixed(1));
      hoverDot.setAttribute('cx', hx.toFixed(1));
      hoverDot.setAttribute('cy', hy.toFixed(1));
      var valTxt = '$' + fmtNum(pt.v, 2);
      // Los valores de ese dia: apertura, maximo, minimo, cierre y volumen.
      var sub = '';
      var cambio = '';
      if (mode === 'ipo') {
        var partes = [];
        if (pt.o !== null && pt.o !== undefined) partes.push('Apertura ' + fmtPrice(pt.o));
        if (pt.h !== null && pt.h !== undefined) partes.push('Máx. ' + fmtPrice(pt.h));
        if (pt.l !== null && pt.l !== undefined) partes.push('Mín. ' + fmtPrice(pt.l));
        if (partes.length) sub = partes.join(' · ') + ' <span class="tip-tag">del trimestre</span>';
      } else {
        var partes2 = [];
        if (pt.o !== null && pt.o !== undefined) partes2.push('Apertura ' + fmtPrice(pt.o));
        if (pt.h !== null && pt.h !== undefined) partes2.push('Máx. ' + fmtPrice(pt.h));
        if (pt.l !== null && pt.l !== undefined) partes2.push('Mín. ' + fmtPrice(pt.l));
        if (partes2.length) sub = partes2.join(' · ');
        var previa = pt.previo;
        if (previa !== null && previa !== undefined && previa) {
          var pct = ((pt.v - previa) / previa) * 100;
          cambio = '<span class="tip-chg ' + clsSign(pct) + '">' + fmtPct(pct) + '</span>';
        }
      }
      var vol = '';
      if (pt.vol !== null && pt.vol !== undefined && pt.vol) {
        vol = '<div class="tip-sub">Volumen ' + fmtVol(pt.vol) + '</div>';
      }
      tip.innerHTML = '<div class="tip-date">' + esc(fmtDateStr(pt.t)) + '</div>' +
        '<div class="tip-val">' + valTxt + cambio + '</div>' +
        (sub ? '<div class="tip-sub">' + sub + '</div>' : '') +
        vol;
      tip.style.opacity = '1';
      var scaleX = rect.width / W;
      var left = hx * scaleX + 12;
      var tipW = tip.offsetWidth || 140;
      if (left + tipW > rect.width - 4) left = hx * scaleX - tipW - 12;
      tip.style.left = Math.max(4, left) + 'px';
      tip.style.top = Math.max(4, hy * scaleX - 14) + 'px';
    }
    hit.addEventListener('mousemove', move);
    hit.addEventListener('mouseleave', function () {
      hoverG.style.display = 'none';
      tip.style.opacity = '0';
    });
    hit.addEventListener('touchstart', function (ev) {
      if (ev.touches && ev.touches[0]) move(ev.touches[0]);
    }, { passive: true });
    hit.addEventListener('touchmove', function (ev) {
      if (ev.touches && ev.touches[0]) move(ev.touches[0]);
    }, { passive: true });
  }

  // ---------------------------------------------------------------------------
  // Metodología
  // ---------------------------------------------------------------------------

  function openMethodology() {
    var modal = $('methodModal');
    var content = $('methodContent');
    modal.hidden = false;
    document.body.classList.add('no-scroll');
    content.innerHTML = '<div class="skeleton sk-lg"></div><div class="skeleton sk-md"></div><div class="skeleton sk-sm"></div>';
    try { history.replaceState(null, '', '#metodo'); } catch (e) {}
    api('/api/methodology').then(function (d) {
      var h = '<div class="method-section"><p class="section-kicker">Metodología abierta</p><h2 id="methodTitle">Cómo se calcula el veredicto</h2>';
      h += '<p class="method-intro">Sin caja negra: cada acción recibe una nota de 0 a 100 en dos horizontes independientes. El modelo prioriza lo que un inversionista de crecimiento con experiencia en tecnología mira antes de comprar: negocio que crece, márgenes y retorno sobre capital, balance sano, valoración coherente con ese crecimiento, comportamiento desde la salida a bolsa, tendencia y riesgos.</p></div>';
      d.horizons.forEach(function (hz) {
        h += '<div class="method-horizon"><div class="method-horizon-head"><h4>' + esc(hz.title) + ' <span style="font-family:var(--font-sans);font-weight:400;color:var(--muted);font-size:.82rem">· ' + esc(hz.subtitle) + '</span></h4><span>100 puntos</span></div><p>' + esc(hz.description) + '</p>';
        hz.categories.forEach(function (c) {
          h += '<div class="cat-method"><div class="cat-method-head"><b>' + esc(c.label) + '</b><span class="w">peso ' + c.weight_pct + '%</span><span class="bar"><i style="width:' + c.weight_pct + '%"></i></span></div><div class="method-factors">';
          c.factors.forEach(function (f) {
            h += '<div class="method-factor"><div class="mf-name">' + esc(f.label) + '<small>' + f.weight_pct + '% de la categoría · ' + esc(f.direction) + '</small></div><div class="mf-desc">' + esc(f.description) + '</div><div class="mf-w">' + Math.round(c.weight_pct * f.weight_pct / 100) + ' pts</div></div>';
          });
          h += '</div></div>';
        });
        h += '</div>';
      });
      h += '<div class="method-section" style="margin-top:22px"><h3>Cómo se puntúa</h3><ul class="method-list">';
      d.how_it_works.forEach(function (x) { h += '<li>' + esc(x) + '</li>'; });
      h += '</ul><h3>Historial desde la salida a bolsa</h3><p class="method-intro" style="font-size:.87rem">' + esc(d.history_method) + '</p>';
      h += '<h3>Limitaciones que debes conocer</h3><ul class="method-list">';
      d.limitations.forEach(function (x) { h += '<li>' + esc(x) + '</li>'; });
      h += '</ul><h3>Fuentes de datos</h3><div class="method-sources">';
      d.sources.forEach(function (s) { h += '<div class="method-source"><b>' + esc(s.name) + '</b><span>' + esc(s.use) + '</span></div>'; });
      h += '</div><p style="font-size:.8rem;color:var(--muted);margin-top:12px">' + esc(d.universe_note) + '</p>';
      h += '<div class="method-disclaimer"><strong>Aviso importante.</strong> ' + esc(d.disclaimer) + '</div></div>';
      content.innerHTML = h;
      modal.scrollTop = 0;
    }).catch(function (e) {
      content.innerHTML = '<div class="table-empty">No se pudo cargar la metodología: ' + esc(e.message) + '</div>';
    });
  }

  // ---------------------------------------------------------------------------
  // Modales
  // ---------------------------------------------------------------------------

  function closeModal(which) {
    var modal = which === 'stock' ? $('stockModal') : $('methodModal');
    if (modal) modal.hidden = true;
    var anyOpen = !$('stockModal').hidden || !$('methodModal').hidden;
    if (!anyOpen) document.body.classList.remove('no-scroll');
    if (!anyOpen) {
      try { history.replaceState(null, '', location.pathname + location.search); } catch (e) {}
    }
  }

  // ---------------------------------------------------------------------------
  // Eventos e inicio
  // ---------------------------------------------------------------------------

  function bindEvents() {
    qsa('.hz-btn').forEach(function (b) {
      b.addEventListener('click', function () { setHorizon(b.getAttribute('data-horizon')); });
    });

    // Delegación global de clics
    document.addEventListener('click', function (ev) {
      var t = ev.target;
      // chips de sector
      var chip = t.closest ? t.closest('#sectorChips .chip') : null;
      if (chip) {
        var kind = chip.getAttribute('data-chip');
        state.sector = kind === 'sector' ? chip.getAttribute('data-sector') : '';
        state.techOnly = kind === 'tech';
        state.limit = 30;
        updateChipUI();
        loadRanking();
        return;
      }
      // filas del ranking
      var row = t.closest ? t.closest('#rankBody tr[data-symbol]') : null;
      if (row) { openStock(row.getAttribute('data-symbol')); return; }
      // podio / líderes / rezagados
      var symBtn = t.closest ? t.closest('[data-symbol]') : null;
      if (symBtn && !symBtn.closest('#rankBody')) { openStock(symBtn.getAttribute('data-symbol')); return; }
      // item del buscador
      var sr = t.closest ? t.closest('.sr-item') : null;
      if (sr) { pickSearchItem(sr.getAttribute('data-symbol'), sr.getAttribute('data-analyzed')); return; }
      // cerrar modales
      var closer = t.closest ? t.closest('[data-close]') : null;
      if (closer) { closeModal(closer.getAttribute('data-close')); return; }
      var openMethod = t.closest ? t.closest('[data-open-method]') : null;
      if (openMethod) { openMethodology(); return; }
      // clic fuera del buscador
      if (!t.closest || !t.closest('#searchBox')) closeSearch();
    });

    // Teclado en filas del ranking
    $('rankBody').addEventListener('keydown', function (ev) {
      if (ev.key === 'Enter' || ev.key === ' ') {
        var row = ev.target.closest ? ev.target.closest('tr[data-symbol]') : null;
        if (row) { ev.preventDefault(); openStock(row.getAttribute('data-symbol')); }
      }
    });

    // Filtro de tabla
    $('tableFilter').addEventListener('input', function () {
      clearTimeout(state.filterTimer);
      var val = $('tableFilter').value.trim();
      state.filterTimer = setTimeout(function () {
        state.filter = val;
        state.limit = 30;
        loadRanking();
      }, 260);
    });

    $('showMoreBtn').addEventListener('click', function () {
      state.limit += 30;
      loadRanking();
    });

    // Buscador
    var input = $('searchInput');
    input.addEventListener('focus', function () {
      if (state.searchResults.length || input.value.trim()) {
        runSearch(input.value);
      }
    });
    input.addEventListener('input', function () {
      clearTimeout(state.searchTimer);
      var val = input.value;
      state.searchTimer = setTimeout(function () { runSearch(val); }, 220);
    });
    input.addEventListener('keydown', handleSearchKey);
    $('searchResults').addEventListener('mousedown', function (ev) { ev.preventDefault(); });

    // Refresco
    $('refreshBtn').addEventListener('click', startRefresh);

    // Metodología
    $('openMethodology').addEventListener('click', openMethodology);
    $('openMethodology2').addEventListener('click', openMethodology);

    // Esc y atajo /
    document.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape') {
        if (!$('stockModal').hidden) { closeModal('stock'); return; }
        if (!$('methodModal').hidden) { closeModal('method'); return; }
        if (!$('searchResults').hidden) { closeSearch(); input.blur(); return; }
      }
      if (ev.key === '/' && !ev.ctrlKey && !ev.metaKey && !ev.altKey) {
        var tag = (ev.target && ev.target.tagName) || '';
        if (tag !== 'INPUT' && tag !== 'TEXTAREA' && !$('stockModal').hidden === false) {
          ev.preventDefault();
          input.focus();
          input.select();
        }
      }
    });

    // Redibujar gráfico al cambiar tamaño
    var resizeTimer = null;
    window.addEventListener('resize', function () {
      if ($('stockModal').hidden) return;
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(drawChart, 180);
    });

    // Enlaces del nav en móvil (cierre de búsqueda)
    qsa('.topnav a').forEach(function (a) { a.addEventListener('click', closeSearch); });
  }

  function init() {
    bindEvents();
    applyHorizonUI();
    loadStatus().then(function () {
      return Promise.all([loadVerdict('long'), loadVerdict('medium')]);
    }).then(function () {
      renderVerdict();
      return loadRanking();
    }).catch(showError).then(function () {
      // enlaces profundos
      var hash = location.hash || '';
      if (hash.indexOf('#accion=') === 0) {
        openStock(decodeURIComponent(hash.slice(8)));
      } else if (hash === '#metodo') {
        openMethodology();
      }
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
