/**
 * Chart.js Analytics & Budget Overview Renderer
 * - Reads palette, grid, ticks, and surface tokens dynamically at render time
 * - Redraws on 'themeChanged' so light/dark contrast always stays accessible
 * - Adds subtle diagonal/dot CanvasPatterns for color-blind differentiation on slices
 */
document.addEventListener('DOMContentLoaded', function () {
  var reportsContainer = document.getElementById('reports-container');
  if (!reportsContainer) return;

  var pieChartInstance = null;
  var lineChartInstance = null;
  var barChartInstance = null;
  var cachedReportData = null;

  function cssVar(name, fallback) {
    var val = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return val || fallback;
  }

  function escapeHtml(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function createPattern(baseColor, kind) {
    var pCanvas = document.createElement('canvas');
    pCanvas.width = 12;
    pCanvas.height = 12;
    var pCtx = pCanvas.getContext('2d');
    if (!pCtx) return baseColor;

    pCtx.fillStyle = baseColor;
    pCtx.fillRect(0, 0, 12, 12);
    pCtx.strokeStyle = 'rgba(255, 255, 255, 0.24)';
    pCtx.fillStyle = 'rgba(255, 255, 255, 0.24)';
    pCtx.lineWidth = 1.4;

    if (kind === 1) {
      pCtx.beginPath();
      pCtx.moveTo(0, 12);
      pCtx.lineTo(12, 0);
      pCtx.stroke();
    } else if (kind === 2) {
      pCtx.beginPath();
      pCtx.arc(4, 4, 1.5, 0, Math.PI * 2);
      pCtx.arc(10, 10, 1.5, 0, Math.PI * 2);
      pCtx.fill();
    } else if (kind === 3) {
      pCtx.beginPath();
      pCtx.moveTo(0, 6);
      pCtx.lineTo(12, 6);
      pCtx.stroke();
    } else if (kind === 4) {
      pCtx.beginPath();
      pCtx.moveTo(0, 0);
      pCtx.lineTo(12, 12);
      pCtx.stroke();
    }
    return pCtx.createPattern(pCanvas, 'repeat') || baseColor;
  }

  function getChartTokens() {
    return {
      series: [
        cssVar('--chart-1', '#0B6E6E'),
        cssVar('--chart-2', '#8A5A00'),
        cssVar('--chart-3', '#1D4F91'),
        cssVar('--chart-4', '#7A3E7A'),
        cssVar('--chart-5', '#4B5B6B'),
      ],
      gridColor: cssVar('--chart-grid', '#CBD5DE'),
      tickColor: cssVar('--chart-tick', '#4B5B6B'),
      surfaceColor: cssVar('--surface', '#FFFFFF'),
      surfaceRaised: cssVar('--surface-raised', '#FFFFFF'),
      textColor: cssVar('--text', '#0B1620'),
      text2Color: cssVar('--text-2', '#334455'),
      dangerColor: cssVar('--danger-text', '#B42318'),
      successColor: cssVar('--success-text', '#14663B'),
    };
  }

  function showToast(msg, type) {
    if (window.ETApp && typeof window.ETApp.showToast === 'function') {
      window.ETApp.showToast(msg, type);
    }
  }

  function formatCurrency(val) {
    var num = Number(val) || 0;
    var symbol = window.CURRENCY_SYMBOL || '$';
    return symbol + num.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function updateStatCards(stats) {
    if (!stats) return;
    var els = {
      monthly: document.getElementById('stat-monthly-total'),
      daily: document.getElementById('stat-daily-average'),
      cat: document.getElementById('stat-highest-category'),
      rem: document.getElementById('stat-budget-remaining'),
    };
    if (els.monthly) els.monthly.textContent = formatCurrency(stats.monthly_total);
    if (els.daily) els.daily.textContent = formatCurrency(stats.daily_average);
    if (els.cat) els.cat.textContent = stats.highest_category || 'None';
    if (els.rem) els.rem.textContent = formatCurrency(stats.budget_remaining);
  }

  function renderBudgetsList(budgets) {
    var listContainer = document.getElementById('reports-budgets-list');
    if (!listContainer) return;

    if (!budgets || !budgets.length) {
      listContainer.innerHTML =
        '<div class="empty-state py-4">' +
        '<div class="empty-state-icon"><i class="bi bi-wallet2" aria-hidden="true"></i></div>' +
        '<p class="mb-0 fw-medium">No monthly budgets set yet — pick a category above to set a comfortable monthly cap.</p>' +
        '</div>';
      return;
    }

    var html = '<div class="row g-3">';
    budgets.forEach(function (b) {
      var progressClass = b.overspent
        ? 'progress-danger'
        : b.percent >= 80
        ? 'progress-warning'
        : 'progress-success';
      var statusClass = b.overspent ? 'badge-danger' : b.percent >= 80 ? 'badge-warning' : 'badge-success';
      var statusIcon = b.overspent
        ? 'bi-exclamation-triangle-fill'
        : b.percent >= 80
        ? 'bi-exclamation-circle-fill'
        : 'bi-check-circle-fill';
      var statusLabel = b.overspent
        ? 'Over by ' + formatCurrency(Math.abs(b.remaining))
        : b.percent >= 80
        ? 'Getting Close'
        : 'Looking Good';
      var catEncoded = encodeURIComponent(b.category);

      html +=
        '<div class="col-md-6">' +
        '  <div class="surface-sunken p-3 h-100">' +
        '    <div class="d-flex justify-content-between align-items-start gap-2 mb-2">' +
        '      <div>' +
        '        <div class="fw-semibold text-main">' + escapeHtml(b.category) + '</div>' +
        '        <div class="small text-muted-token num-tabular">' +
                   formatCurrency(b.spent) + ' spent of ' + formatCurrency(b.limit) +
        '        </div>' +
        '      </div>' +
        '      <div class="d-flex align-items-center gap-2">' +
        '        <span class="status-badge ' + statusClass + '">' +
        '          <i class="bi ' + statusIcon + '" aria-hidden="true"></i> ' + escapeHtml(statusLabel) +
        '        </span>' +
        '        <button type="button" class="btn btn-sm btn-outline-control edit-budget-btn" ' +
        '                data-category="' + escapeHtml(b.category) + '" ' +
        '                data-limit="' + escapeHtml(b.limit) + '" ' +
        '                aria-label="Edit ' + escapeHtml(b.category) + ' budget">' +
        '          <i class="bi bi-pencil" aria-hidden="true"></i>' +
        '        </button>' +
        '        <button type="button" class="btn btn-sm btn-outline-danger-token delete-budget-btn" ' +
        '                data-category-url="' + catEncoded + '" ' +
        '                data-category-name="' + escapeHtml(b.category) + '" ' +
        '                aria-label="Delete ' + escapeHtml(b.category) + ' budget">' +
        '          <i class="bi bi-trash" aria-hidden="true"></i>' +
        '        </button>' +
        '      </div>' +
        '    </div>' +
        '    <div class="progress-custom" role="progressbar" aria-valuenow="' + Math.round(b.percent) + '" aria-valuemin="0" aria-valuemax="100" aria-label="' + escapeHtml(b.category) + ' budget utilization">' +
        '      <div class="progress-bar-custom ' + progressClass + '" style="width: ' + Math.min(100, b.percent) + '%;"></div>' +
        '    </div>' +
        '  </div>' +
        '</div>';
    });
    html += '</div>';
    listContainer.innerHTML = html;

    listContainer.querySelectorAll('.edit-budget-btn').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var catEl = document.getElementById('budget-category');
        var limitEl = document.getElementById('budget-limit');
        if (catEl && limitEl) {
          catEl.value = btn.getAttribute('data-category');
          limitEl.value = btn.getAttribute('data-limit');
          limitEl.focus();
        }
      });
    });

    listContainer.querySelectorAll('.delete-budget-btn').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var catEnc = btn.getAttribute('data-category-url');
        var catName = btn.getAttribute('data-category-name');
        fetch('/api/budgets/' + catEnc, {
          method: 'DELETE',
          headers: { 'X-CSRFToken': window.CSRF_TOKEN || '' },
        })
          .then(function (r) { return r.json(); })
          .then(function (res) {
            if (res.success) {
              showToast('Removed budget for ' + catName, 'success');
              loadReportsData();
            } else {
              showToast(res.error || 'Could not remove budget.', 'danger');
            }
          })
          .catch(function () {
            showToast('Network error deleting budget.', 'danger');
          });
      });
    });
  }

  function renderCharts(data) {
    if (!data || typeof Chart === 'undefined') return;
    var tokens = getChartTokens();

    Chart.defaults.font.family = "'DM Sans', system-ui, -apple-system, sans-serif";
    Chart.defaults.font.size = 12.5;
    Chart.defaults.color = tokens.tickColor;

    var tooltipConfig = {
      backgroundColor: tokens.surfaceRaised,
      titleColor: tokens.textColor,
      bodyColor: tokens.text2Color,
      borderColor: tokens.gridColor,
      borderWidth: 1,
      padding: 10,
      cornerRadius: 8,
    };

    // 1. Category Pie / Doughnut Chart (color + pattern fills + percentage labels)
    var pieEl = document.getElementById('pieCategoryChart');
    if (pieEl && data.pie) {
      if (pieChartInstance) pieChartInstance.destroy();
      var pieTotal = (data.pie.data || []).reduce(function (a, b) { return a + (Number(b) || 0); }, 0);
      var pieBg = (data.pie.labels || []).map(function (_, idx) {
        var base = tokens.series[idx % tokens.series.length];
        return createPattern(base, idx % 5);
      });
      var pieLabels = (data.pie.labels || []).map(function (label, idx) {
        var val = Number(data.pie.data[idx]) || 0;
        var pct = pieTotal > 0 ? Math.round((val / pieTotal) * 100) : 0;
        return label + ' (' + pct + '%)';
      });

      pieChartInstance = new Chart(pieEl.getContext('2d'), {
        type: 'doughnut',
        data: {
          labels: pieLabels,
          datasets: [{
            data: data.pie.data,
            backgroundColor: pieBg,
            borderColor: tokens.surfaceColor,
            borderWidth: 2,
            hoverOffset: 8,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: '62%',
          plugins: {
            legend: {
              position: 'bottom',
              labels: {
                color: tokens.textColor,
                usePointStyle: true,
                padding: 14,
                font: { size: 12.5, weight: '500' },
              },
            },
            tooltip: Object.assign({}, tooltipConfig, {
              callbacks: {
                label: function (ctx) {
                  return ' ' + ctx.label + ': ' + formatCurrency(ctx.parsed);
                },
              },
            }),
          },
        },
      });
    }

    // 2. Daily Spending Line Chart
    var lineEl = document.getElementById('lineDailyChart');
    if (lineEl && data.line) {
      if (lineChartInstance) lineChartInstance.destroy();
      var lCtx = lineEl.getContext('2d');
      var primaryStroke = tokens.series[0];

      lineChartInstance = new Chart(lCtx, {
        type: 'line',
        data: {
          labels: data.line.labels,
          datasets: [{
            label: 'Daily Spend',
            data: data.line.data,
            borderColor: primaryStroke,
            backgroundColor: primaryStroke + '22',
            borderWidth: 2.5,
            fill: true,
            tension: 0.35,
            pointBackgroundColor: tokens.surfaceColor,
            pointBorderColor: primaryStroke,
            pointBorderWidth: 2,
            pointRadius: 3,
            pointHoverRadius: 6,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: { display: false },
            tooltip: Object.assign({}, tooltipConfig, {
              callbacks: {
                label: function (ctx) { return ' Spent: ' + formatCurrency(ctx.parsed.y); },
              },
            }),
          },
          scales: {
            y: {
              beginAtZero: true,
              grid: { color: tokens.gridColor },
              ticks: {
                color: tokens.tickColor,
                callback: function (v) { return (window.CURRENCY_SYMBOL || '$') + v; },
              },
            },
            x: {
              grid: { display: false },
              ticks: { color: tokens.tickColor, maxTicksLimit: 10 },
            },
          },
        },
      });
    }

    // 3. Monthly Income vs Spending Bar Chart
    var barEl = document.getElementById('barMonthlyChart');
    if (barEl && data.bar) {
      if (barChartInstance) barChartInstance.destroy();
      var datasets = [{
        label: 'Expenses',
        data: data.bar.data,
        backgroundColor: tokens.series[0],
        borderRadius: 6,
        maxBarThickness: 32,
      }];
      if (Array.isArray(data.bar.income)) {
        datasets.push({
          label: 'Income',
          data: data.bar.income,
          backgroundColor: createPattern(tokens.series[1], 1),
          borderRadius: 6,
          maxBarThickness: 32,
        });
      }

      barChartInstance = new Chart(barEl.getContext('2d'), {
        type: 'bar',
        data: {
          labels: data.bar.labels,
          datasets: datasets,
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: {
              position: 'top',
              labels: { color: tokens.textColor, usePointStyle: true },
            },
            tooltip: Object.assign({}, tooltipConfig, {
              callbacks: {
                label: function (ctx) {
                  return ' ' + ctx.dataset.label + ': ' + formatCurrency(ctx.parsed.y);
                },
              },
            }),
          },
          scales: {
            y: {
              beginAtZero: true,
              grid: { color: tokens.gridColor },
              ticks: {
                color: tokens.tickColor,
                callback: function (v) { return (window.CURRENCY_SYMBOL || '$') + v; },
              },
            },
            x: {
              grid: { display: false },
              ticks: { color: tokens.tickColor },
            },
          },
        },
      });
    }
  }

  function loadReportsData() {
    fetch('/api/reports/summary')
      .then(function (resp) { return resp.json(); })
      .then(function (data) {
        cachedReportData = data;
        updateStatCards(data.stats);
        renderBudgetsList(data.budgets);
        renderCharts(data);
      })
      .catch(function (err) {
        console.error('Failed to load report analytics:', err);
      });
  }

  window.ETCharts = { reload: loadReportsData };
  window.addEventListener('themeChanged', function () {
    if (cachedReportData) renderCharts(cachedReportData);
  });

  loadReportsData();
});
