(function () {
  var STORAGE_KEY = 'theme';
  var LEGACY_KEY = 'et_theme';

  function getPreferredTheme() {
    var saved = localStorage.getItem(STORAGE_KEY) || localStorage.getItem(LEGACY_KEY);
    if (saved === 'light' || saved === 'dark') {
      return saved;
    }
    if (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) {
      return 'dark';
    }
    return 'light';
  }

  function applyTheme(theme) {
    var root = document.documentElement;
    root.setAttribute('data-theme', theme);
    root.setAttribute('data-bs-theme', theme);
    localStorage.setItem(STORAGE_KEY, theme);
    localStorage.setItem(LEGACY_KEY, theme);

    var toggleBtn = document.getElementById('theme-toggle-btn');
    if (toggleBtn) {
      var isDark = theme === 'dark';
      toggleBtn.setAttribute('aria-pressed', String(isDark));
      toggleBtn.setAttribute('aria-label', isDark ? 'Switch to light mode' : 'Switch to dark mode');
      toggleBtn.setAttribute('title', isDark ? 'Switch to light mode' : 'Switch to dark mode');
      var icon = toggleBtn.querySelector('i');
      if (icon) {
        icon.className = isDark ? 'bi bi-sun-fill theme-icon-sun' : 'bi bi-moon-stars-fill theme-icon-moon';
        icon.style.color = '';
      }
      var label = toggleBtn.querySelector('.theme-toggle-label');
      if (label) {
        label.textContent = isDark ? 'Light' : 'Dark';
      }
    }

    window.dispatchEvent(new CustomEvent('themeChanged', { detail: { theme: theme } }));
  }

  // Apply synchronously before first paint to prevent flash of unstyled theme
  var initialTheme = getPreferredTheme();
  document.documentElement.setAttribute('data-theme', initialTheme);
  document.documentElement.setAttribute('data-bs-theme', initialTheme);

  // Sync browser IANA timezone (e.g. Asia/Kolkata) so server-side daily/monthly boundaries match local time
  try {
    var detectedTz = Intl.DateTimeFormat().resolvedOptions().timeZone;
    if (detectedTz && detectedTz.length <= 64) {
      var expectedCookie = 'et_tz=' + encodeURIComponent(detectedTz);
      if (document.cookie.indexOf(expectedCookie) === -1) {
        var secureAttr = window.location.protocol === 'https:' ? '; Secure' : '';
        document.cookie = expectedCookie + '; path=/; max-age=2592000; SameSite=Lax' + secureAttr;
      }
    }
  } catch (e) { /* Ignore unsupported Intl implementations */ }

  document.addEventListener('DOMContentLoaded', function () {
    applyTheme(getPreferredTheme());

    var toggleBtn = document.getElementById('theme-toggle-btn');
    if (toggleBtn) {
      toggleBtn.addEventListener('click', function () {
        var current = document.documentElement.getAttribute('data-theme') || 'light';
        var next = current === 'dark' ? 'light' : 'dark';
        applyTheme(next);
      });
    }

    if (window.matchMedia) {
      var mq = window.matchMedia('(prefers-color-scheme: dark)');
      var onSystemChange = function (e) {
        var saved = localStorage.getItem(STORAGE_KEY) || localStorage.getItem(LEGACY_KEY);
        if (!saved) {
          applyTheme(e.matches ? 'dark' : 'light');
        }
      };
      if (mq.addEventListener) {
        mq.addEventListener('change', onSystemChange);
      }
    }
  });
})();
