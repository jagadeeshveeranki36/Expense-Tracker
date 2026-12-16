/**
 * Chart.js Insights & Budget Renderer
 * - Single primary accent leading series, neutral steps for comparison
 * - Muted hairlines and mono tick labels
 * - Clean non-zero category slice filtering (no hollow single-slice notch)
 * - Fast 220ms transition (0ms under prefers-reduced-motion) & themeChanged redraw
 */
document.addEventListener('DOMContentLoaded', function () {
  var reportsContainer = document.getElementById('reports-container');
  if (!reportsContainer) return;

  var pieChartInstance = null;
  var lineChartInstance = null;
  var barChartInstance = null;
  var cachedReportData = null;

  var reducedMotion =
    window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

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

  function getChartTokens() {
    return {
      series: [
        cssVar('--chart-1', '#0B6E6E'),
        cssVar('--chart-5', '#4B5B6B'),
        cssVar('--chart-3', '#1D4F91'),
        cssVar('--chart-2', '#8A5A00'),
        cssVar('--chart-4', '#7A3E7A'),
      ],
      gridColor: cssVar('--chart-grid', 'rgba(11, 22, 32, 0.08)'),
      tickColor: cssVar('--chart-tick', '#4B5B6B'),
      surfaceColor: cssVar('--surface', '#FFFFFF'),
      surfaceRaised: cssVar('--surface-raised', '#FFFFFF'),
      textColor: cssVar('--text', '#0B1620'),
      text2Color: cssVar('--text-2', '#334455'),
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
        '<p class="mb-0 text-muted-token">No monthly budgets set yet</p>' +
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
        ? 'Near limit'
        : 'On track';
      var catEncoded = encodeURIComponent(b.category);

      html +=
        '<div class="col-md-6">' +
        '  <div class="surface-sunken p-3 h-100">' +
        '    <div class="d-flex justify-content-between align-items-start gap-2 mb-2">' +
        '      <div>' +
        '        <div class="fw-medium text-main">' + escapeHtml(b.category) + '</div>' +
        '        <div class="small text-muted-token ledger-amount">' +
                   formatCurrency(b.spent) + ' of ' + formatCurrency(b.limit) +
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
              showToast(res.error || 'Could not remove budget', 'danger');
            }
          })
          .catch(function () {
            showToast('Network error deleting budget', 'danger');
          });
      });
    });
  }

  function renderCharts(data) {
    if (!data || typeof Chart === 'undefined') return;
    var tokens = getChartTokens();

    Chart.defaults.font.family = "'JetBrains Mono', 'DM Sans', sans-serif";
    Chart.defaults.font.size = 12;
    Chart.defaults.color = tokens.tickColor;

    var animDuration = reducedMotion ? 0 : 220;
    var tooltipConfig = {
      backgroundColor: tokens.surfaceRaised,
      titleColor: tokens.textColor,
      bodyColor: tokens.text2Color,
      borderColor: tokens.gridColor,
      borderWidth: 1,
      padding: 10,
      cornerRadius: 8,
    };

    // 1. Primary Hero Trend Chart — Daily Spending Velocity
    var lineEl = document.getElementById('lineDailyChart');
    if (lineEl && data.line) {
      if (lineChartInstance) lineChartInstance.destroy();
      var primaryStroke = tokens.series[0];

      lineChartInstance = new Chart(lineEl.getContext('2d'), {
        type: 'line',
        data: {
          labels: data.line.labels,
          datasets: [{
            label: 'Daily spend',
            data: data.line.data,
            borderColor: primaryStroke,
            backgroundColor: primaryStroke + '18',
            borderWidth: 2,
            fill: true,
            tension: 0.25,
            pointBackgroundColor: tokens.surfaceColor,
            pointBorderColor: primaryStroke,
            pointBorderWidth: 1.5,
            pointRadius: 2.5,
            pointHoverRadius: 5,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          animation: { duration: animDuration },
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
              border: { display: false },
              ticks: {
                color: tokens.tickColor,
                callback: function (v) { return (window.CURRENCY_SYMBOL || '$') + v; },
              },
            },
            x: {
              grid: { display: false },
              border: { display: false },
              ticks: { color: tokens.tickColor, maxTicksLimit: 10 },
            },
          },
        },
      });
    }

    // 2. Category Share Donut (filtered to non-zero categories; borderWidth 0 on 1 slice to avoid notch)
    var pieEl = document.getElementById('pieCategoryChart');
    if (pieEl && data.pie) {
      if (pieChartInstance) pieChartInstance.destroy();
      var nonZero = [];
      (data.pie.labels || []).forEach(function (label, idx) {
        var val = Number(data.pie.data[idx]) || 0;
        if (val > 0) nonZero.push({ label: label, value: val });
      });

      var pieLabelsRaw = nonZero.length ? nonZero : [{ label: 'No spend yet', value: 1 }];
      var pieTotal = nonZero.reduce(function (s, x) { return s + x.value; }, 0);
      var pieLabels = pieLabelsRaw.map(function (item) {
        if (!pieTotal) return item.label;
        var pct = Math.round((item.value / pieTotal) * 100);
        return item.label + ' (' + pct + '%)';
      });
      var pieData = pieLabelsRaw.map(function (item) { return item.value; });
      var pieColors = pieLabelsRaw.map(function (_, idx) {
        return pieTotal ? tokens.series[idx % tokens.series.length] : tokens.gridColor;
      });

      pieChartInstance = new Chart(pieEl.getContext('2d'), {
        type: 'doughnut',
        data: {
          labels: pieLabels,
          datasets: [{
            data: pieData,
            backgroundColor: pieColors,
            borderColor: tokens.surfaceColor,
            borderWidth: pieData.length <= 1 ? 0 : 2,
            hoverOffset: 4,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          animation: { duration: animDuration },
          cutout: '68%',
          plugins: {
            legend: {
              position: 'bottom',
              labels: {
                color: tokens.text2Color,
                usePointStyle: true,
                padding: 12,
                font: { size: 12, family: "'DM Sans', sans-serif" },
              },
            },
            tooltip: Object.assign({}, tooltipConfig, {
              callbacks: {
                label: function (ctx) {
                  return pieTotal ? (' ' + ctx.label + ': ' + formatCurrency(ctx.parsed)) : ' No spending logged this month';
                },
              },
            }),
          },
        },
      });
    }

    // 3. 6-Month Comparison Bars (teal accent for Expenses, quiet neutral step for Income)
    var barEl = document.getElementById('barMonthlyChart');
    if (barEl && data.bar) {
      if (barChartInstance) barChartInstance.destroy();
      var datasets = [{
        label: 'Expenses',
        data: data.bar.data,
        backgroundColor: tokens.series[0],
        borderRadius: 4,
        maxBarThickness: 28,
      }];
      if (Array.isArray(data.bar.income)) {
        datasets.push({
          label: 'Income',
          data: data.bar.income,
          backgroundColor: tokens.series[1],
          borderRadius: 4,
          maxBarThickness: 28,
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
          animation: { duration: animDuration },
          plugins: {
            legend: {
              position: 'top',
              align: 'end',
              labels: {
                color: tokens.text2Color,
                usePointStyle: true,
                font: { size: 12, family: "'DM Sans', sans-serif" },
              },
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
              border: { display: false },
              ticks: {
                color: tokens.tickColor,
                callback: function (v) { return (window.CURRENCY_SYMBOL || '$') + v; },
              },
            },
            x: {
              grid: { display: false },
              border: { display: false },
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

  function initBudgetForm() {
    var budgetForm = document.getElementById('budget-api-form');
    if (!budgetForm) return;
    budgetForm.addEventListener('submit', function (e) {
      e.preventDefault();
      var catEl = document.getElementById('budget-category');
      var limitEl = document.getElementById('budget-limit');
      var category = catEl ? catEl.value : '';
      var limit = parseFloat(limitEl ? limitEl.value : '');
      if (!category || isNaN(limit) || limit <= 0) {
        showToast('Please enter a positive limit amount.', 'warning');
        return;
      }
      fetch('/api/budgets', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': window.CSRF_TOKEN || '',
        },
        body: JSON.stringify({ category: category, limit: limit }),
      })
        .then(function (r) { return r.json(); })
        .then(function (res) {
          if (res.success) {
            showToast('Monthly budget saved for ' + category + '.', 'success');
            if (limitEl) limitEl.value = '';
            loadReportsData();
          } else {
            showToast(res.error || 'Could not save budget.', 'danger');
          }
        })
        .catch(function () {
          showToast('Network error saving budget.', 'danger');
        });
    });
  }

  window.ETCharts = { reload: loadReportsData };
  window.addEventListener('themeChanged', function () {
    if (cachedReportData) renderCharts(cachedReportData);
  });

  initBudgetForm();
  loadReportsData();
});
