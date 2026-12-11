/**
 * Expense Tracker UI Interactions
 * - Modals (open, close X/Cancel/Esc/Backdrop, focus restore)
 * - Accessible Toast Notifications with Bootstrap Icons (no emojis)
 * - Mobile Sidebar Navigation + Bottom Nav sync
 * - Live Password Strength & Rule Checklist
 * - Live Username / Email Availability Validation
 * - Captcha Refresh, Live Currency Preview, Avatar Picker, Quick Budget Edit
 */
(function () {
  var lastFocusedBeforeModal = null;

  function showToast(message, category) {
    var container = document.getElementById('toast-container');
    if (!container) return;

    var cat = (category || 'info').toLowerCase();
    var typeClass = 'toast-info';
    var iconClass = 'bi-info-circle-fill text-info-token';
    if (cat === 'success') {
      typeClass = 'toast-success';
      iconClass = 'bi-check-circle-fill text-success-token';
    } else if (cat === 'danger' || cat === 'error') {
      typeClass = 'toast-danger';
      iconClass = 'bi-x-circle-fill text-danger-token';
    } else if (cat === 'warning') {
      typeClass = 'toast-warning';
      iconClass = 'bi-exclamation-triangle-fill text-warning-token';
    }

    var toast = document.createElement('div');
    toast.className = 'toast-custom ' + typeClass;
    toast.setAttribute('role', 'status');
    toast.setAttribute('aria-live', 'polite');

    var left = document.createElement('div');
    left.className = 'd-flex align-items-start gap-2';
    var icon = document.createElement('i');
    icon.className = 'bi ' + iconClass + ' fs-5 flex-shrink-0';
    icon.setAttribute('aria-hidden', 'true');
    var msgSpan = document.createElement('span');
    msgSpan.textContent = message;
    left.appendChild(icon);
    left.appendChild(msgSpan);

    var closeBtn = document.createElement('button');
    closeBtn.type = 'button';
    closeBtn.className = 'btn-close btn-sm toast-close-btn ms-2';
    closeBtn.setAttribute('aria-label', 'Dismiss notification');

    toast.appendChild(left);
    toast.appendChild(closeBtn);
    container.appendChild(toast);

    function dismiss() {
      toast.style.opacity = '0';
      toast.style.transform = 'translateY(-6px)';
      setTimeout(function () {
        if (toast.parentNode) toast.parentNode.removeChild(toast);
      }, 220);
    }

    closeBtn.addEventListener('click', dismiss);
    setTimeout(dismiss, 5000);
  }

  window.ETApp = { showToast: showToast };

  function openModal(modal) {
    if (!modal) return;
    lastFocusedBeforeModal = document.activeElement;
    modal.classList.add('show');
    modal.setAttribute('aria-hidden', 'false');
    if (modal.id === 'expenseModal') {
      var dateInput = document.getElementById('quick_date');
      if (dateInput && !dateInput.value) {
        var now = new Date();
        var yyyy = now.getFullYear();
        var mm = String(now.getMonth() + 1).padStart(2, '0');
        var dd = String(now.getDate()).padStart(2, '0');
        dateInput.value = yyyy + '-' + mm + '-' + dd;
      }
    }
    var focusTarget = modal.querySelector('input:not([type="hidden"]), select, button:not(.btn-close)');
    if (focusTarget) {
      setTimeout(function () { focusTarget.focus(); }, 20);
    }
  }

  function closeModal(modal) {
    if (!modal) return;
    modal.classList.remove('show');
    modal.setAttribute('aria-hidden', 'true');
    if (lastFocusedBeforeModal && typeof lastFocusedBeforeModal.focus === 'function') {
      lastFocusedBeforeModal.focus();
      lastFocusedBeforeModal = null;
    }
  }

  document.addEventListener('DOMContentLoaded', function () {
    // 0. Time-of-day friendly greeting + quick-fill expense chips
    var greetingEl = document.getElementById('time-greeting');
    if (greetingEl) {
      var hour = new Date().getHours();
      greetingEl.textContent = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';
    }

    document.querySelectorAll('.quick-fill-chip').forEach(function (chip) {
      chip.addEventListener('click', function () {
        var descEl = document.getElementById('quick_description');
        var catEl = document.getElementById('quick_category');
        var amtEl = document.getElementById('quick_amount');
        if (descEl) descEl.value = chip.getAttribute('data-desc') || '';
        if (catEl && chip.getAttribute('data-cat')) catEl.value = chip.getAttribute('data-cat');
        if (amtEl) amtEl.focus();
      });
    });

    // 1. Existing server-rendered flash toasts
    document.querySelectorAll('#toast-container .toast-custom').forEach(function (t) {
      var closeBtn = t.querySelector('.toast-close-btn');
      var dismiss = function () {
        t.style.opacity = '0';
        setTimeout(function () {
          if (t.parentNode) t.parentNode.removeChild(t);
        }, 220);
      };
      if (closeBtn) closeBtn.addEventListener('click', dismiss);
      setTimeout(dismiss, 5000);
    });

    // 2. Animated KPI Counters (respects prefers-reduced-motion)
    var reducedMotion =
      window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    document.querySelectorAll('.animate-counter').forEach(function (el) {
      var target = parseFloat(el.getAttribute('data-target') || el.textContent.replace(/[^0-9.-]/g, ''));
      if (isNaN(target)) return;
      var prefix = el.getAttribute('data-prefix') || '';
      var suffix = el.getAttribute('data-suffix') || '';
      var decimals = el.getAttribute('data-decimals') !== null
        ? parseInt(el.getAttribute('data-decimals'), 10)
        : 2;

      if (reducedMotion) {
        el.textContent = prefix + target.toLocaleString(undefined, {
          minimumFractionDigits: decimals,
          maximumFractionDigits: decimals,
        }) + suffix;
        return;
      }

      var duration = 650;
      var start = performance.now();
      function frame(now) {
        var p = Math.min((now - start) / duration, 1);
        var eased = 1 - Math.pow(1 - p, 3);
        var cur = target * eased;
        el.textContent = prefix + cur.toLocaleString(undefined, {
          minimumFractionDigits: decimals,
          maximumFractionDigits: decimals,
        }) + suffix;
        if (p < 1) requestAnimationFrame(frame);
      }
      requestAnimationFrame(frame);
    });

    // 3. Modals (#expenseModal & #confirmDeleteModal)
    var expenseModal = document.getElementById('expenseModal');
    if (expenseModal) {
      document.querySelectorAll('.open-add-expense-modal').forEach(function (trigger) {
        trigger.addEventListener('click', function () {
          openModal(expenseModal);
        });
      });
      expenseModal.querySelectorAll('.close-expense-modal').forEach(function (btn) {
        btn.addEventListener('click', function () {
          closeModal(expenseModal);
        });
      });
      expenseModal.addEventListener('click', function (e) {
        if (e.target === expenseModal) closeModal(expenseModal);
      });
    }

    var deleteModal = document.getElementById('confirmDeleteModal');
    var deleteFormTarget = null;
    if (deleteModal) {
      var itemNameSpan = document.getElementById('confirm-delete-item-name');
      var submitDeleteBtn = document.getElementById('confirm-delete-submit-btn');

      document.querySelectorAll('.delete-expense-form').forEach(function (form) {
        form.addEventListener('submit', function (e) {
          e.preventDefault();
          deleteFormTarget = form;
          if (itemNameSpan) {
            itemNameSpan.textContent = form.getAttribute('data-item-label') || 'this expense';
          }
          openModal(deleteModal);
        });
      });

      if (submitDeleteBtn) {
        submitDeleteBtn.addEventListener('click', function () {
          if (deleteFormTarget) deleteFormTarget.submit();
        });
      }

      deleteModal.querySelectorAll('.close-delete-modal').forEach(function (btn) {
        btn.addEventListener('click', function () {
          closeModal(deleteModal);
        });
      });
      deleteModal.addEventListener('click', function (e) {
        if (e.target === deleteModal) closeModal(deleteModal);
      });
    }

    // 4. Mobile Sidebar Drawer
    var sidebar = document.getElementById('sidebar-navigation');
    var sidebarOpenBtn = document.getElementById('sidebar-mobile-toggle');
    var sidebarCloseBtn = document.getElementById('sidebar-mobile-close');
    var sidebarBackdrop = document.getElementById('sidebar-backdrop');

    function setSidebarOpen(open) {
      if (!sidebar) return;
      sidebar.classList.toggle('mobile-open', open);
      if (sidebarBackdrop) sidebarBackdrop.classList.toggle('show', open);
      if (sidebarOpenBtn) sidebarOpenBtn.setAttribute('aria-expanded', String(open));
    }

    if (sidebarOpenBtn) {
      sidebarOpenBtn.addEventListener('click', function () {
        setSidebarOpen(!(sidebar && sidebar.classList.contains('mobile-open')));
      });
    }
    if (sidebarCloseBtn) {
      sidebarCloseBtn.addEventListener('click', function () { setSidebarOpen(false); });
    }
    if (sidebarBackdrop) {
      sidebarBackdrop.addEventListener('click', function () { setSidebarOpen(false); });
    }

    // 5. Password Show/Hide Toggles
    document.querySelectorAll('.password-toggle-btn').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var group = btn.closest('.input-group');
        var input = group ? group.querySelector('input') : null;
        if (!input) return;
        var show = input.type === 'password';
        input.type = show ? 'text' : 'password';
        btn.setAttribute('aria-pressed', String(show));
        btn.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
        var icon = btn.querySelector('i');
        if (icon) {
          icon.className = show ? 'bi bi-eye-slash' : 'bi bi-eye';
        }
      });
    });

    // 6. Password Strength & Live Policy Checklist
    function bindStrengthMeter(inputId) {
      var input = document.getElementById(inputId);
      if (!input) return;
      var bar = document.getElementById('strength-bar');
      var text = document.getElementById('strength-text');

      input.addEventListener('input', function () {
        var val = input.value || '';
        var rules = {
          length: val.length >= 10,
          upper: /[A-Z]/.test(val),
          lower: /[a-z]/.test(val),
          number: /[0-9]/.test(val),
          symbol: /[^A-Za-z0-9]/.test(val),
        };
        var score = 0;
        Object.keys(rules).forEach(function (k) {
          if (rules[k]) score++;
          var el = document.querySelector('.pwd-rule-item[data-rule="' + k + '"]');
          if (el) {
            el.classList.toggle('met', rules[k]);
            var ic = el.querySelector('i');
            if (ic) {
              ic.className = rules[k] ? 'bi bi-check-circle-fill' : 'bi bi-circle';
            }
          }
        });

        var pct = (score / 5) * 100;
        if (bar) {
          bar.style.width = pct + '%';
          bar.classList.remove('strength-weak', 'strength-medium', 'strength-strong');
          if (score <= 2) bar.classList.add('strength-weak');
          else if (score <= 4) bar.classList.add('strength-medium');
          else bar.classList.add('strength-strong');
        }
        if (text) {
          if (!val) text.textContent = '';
          else if (score <= 2) text.textContent = 'Weak password';
          else if (score <= 4) text.textContent = 'Almost strong';
          else text.textContent = 'Strong password';
        }
      });
    }

    bindStrengthMeter('register-password');
    bindStrengthMeter('password-profile');

    // 7. Live Username & Email Format Validation (client-side, zero network 404s)
    function bindFormatValidation(inputId, feedbackId, kind, currentValue) {
      var input = document.getElementById(inputId);
      var feedback = document.getElementById(feedbackId);
      if (!input || !feedback) return;

      input.addEventListener('input', function () {
        var val = input.value.trim();
        input.classList.remove('field-valid-border', 'field-invalid-border');
        feedback.textContent = '';
        feedback.className = 'small mt-1';
        if (!val || (currentValue && val === currentValue)) return;

        if (kind === 'username') {
          if (val.length >= 3 && val.length <= 30) {
            input.classList.add('field-valid-border');
            feedback.textContent = 'Looks good';
            feedback.className = 'small mt-1 text-success-token fw-medium';
          } else {
            input.classList.add('field-invalid-border');
            feedback.textContent = 'Use 3 to 30 characters';
            feedback.className = 'small mt-1 text-danger-token fw-medium';
          }
        } else if (kind === 'email') {
          var validEmail = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(val);
          if (validEmail) {
            input.classList.add('field-valid-border');
            feedback.textContent = 'Valid email format';
            feedback.className = 'small mt-1 text-success-token fw-medium';
          } else {
            input.classList.add('field-invalid-border');
            feedback.textContent = 'Enter a valid email address';
            feedback.className = 'small mt-1 text-danger-token fw-medium';
          }
        }
      });
    }

    bindFormatValidation('register-username', 'username-availability-feedback', 'username', null);
    bindFormatValidation('register-email', 'email-availability-feedback', 'email', null);
    var curUserEl = document.getElementById('username-profile');
    var curEmailEl = document.getElementById('email-profile');
    if (curUserEl) {
      bindFormatValidation('username-profile', 'profile-username-feedback', 'username', curUserEl.getAttribute('data-initial'));
    }
    if (curEmailEl) {
      bindFormatValidation('email-profile', 'profile-email-feedback', 'email', curEmailEl.getAttribute('data-initial'));
    }

    // 8. Avatar Preset Grid & 2MB Upload Preview
    var avatarInputHidden = document.getElementById('profile_pic_input');
    var avatarDisplayImg = document.getElementById('selected-avatar-display');
    var avatarFileUpload = document.getElementById('avatar_file');

    document.querySelectorAll('.avatar-option').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var val = btn.getAttribute('data-avatar');
        document.querySelectorAll('.avatar-option').forEach(function (b) {
          b.classList.remove('selected');
          b.setAttribute('aria-pressed', 'false');
        });
        btn.classList.add('selected');
        btn.setAttribute('aria-pressed', 'true');
        if (avatarInputHidden) avatarInputHidden.value = val;
        if (avatarDisplayImg) avatarDisplayImg.src = '/static/images/' + val;
        if (avatarFileUpload) avatarFileUpload.value = '';
      });
    });

    if (avatarFileUpload) {
      avatarFileUpload.addEventListener('change', function () {
        var file = avatarFileUpload.files && avatarFileUpload.files[0];
        if (!file) return;
        if (file.size > 2 * 1024 * 1024) {
          showToast('Avatar image must be 2 MB or smaller.', 'warning');
          avatarFileUpload.value = '';
          return;
        }
        var reader = new FileReader();
        reader.onload = function (ev) {
          if (avatarDisplayImg && ev.target) avatarDisplayImg.src = ev.target.result;
        };
        reader.readAsDataURL(file);
      });
    }

    // 9. Captcha Refresh
    document.querySelectorAll('.captcha-refresh-btn').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var url = btn.getAttribute('data-captcha-url') || '/auth/refresh-captcha';
        fetch(url)
          .then(function (r) { return r.json(); })
          .then(function (data) {
            var lbl = document.querySelector('.captcha-label');
            if (lbl && data.question) lbl.textContent = data.question;
            var ans = document.getElementById('security_answer');
            if (ans) {
              ans.value = '';
              ans.focus();
            }
          })
          .catch(function () {
            showToast('Could not refresh challenge.', 'danger');
          });
      });
    });

    // 10. Live Client-Side Search in Ledger
    var liveSearch = document.getElementById('client-live-search');
    if (liveSearch) {
      liveSearch.addEventListener('input', function () {
        var q = liveSearch.value.trim().toLowerCase();
        document.querySelectorAll('.expense-row').forEach(function (row) {
          var text = row.textContent.toLowerCase();
          row.style.display = !q || text.indexOf(q) !== -1 ? '' : 'none';
        });
      });
    }

    // 11. Live Currency Conversion Preview (#expenseModal & #edit-expense-form)
    document.querySelectorAll('form').forEach(function (form) {
      var preview = form.querySelector('.live-currency-preview');
      if (!preview) return;
      var amountEl = form.querySelector('input[name="amount"]');
      var currencyEl = form.querySelector('select[name="currency"]');
      if (!amountEl || !currencyEl) return;

      function updatePreview() {
        var amt = parseFloat(amountEl.value);
        var srcCur = currencyEl.value;
        var targetCur = window.USER_CURRENCY || 'USD';
        var rates = window.EXCHANGE_RATES || {};
        if (!amt || amt <= 0 || !srcCur || srcCur === targetCur || !rates[srcCur] || !rates[targetCur]) {
          preview.classList.remove('visible');
          preview.textContent = '';
          return;
        }
        var usd = amt / rates[srcCur];
        var converted = usd * rates[targetCur];
        preview.textContent =
          'Approx. ' + (window.CURRENCY_SYMBOL || '') +
          converted.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }) +
          ' ' + targetCur + ' in your profile currency';
        preview.classList.add('visible');
      }

      amountEl.addEventListener('input', updatePreview);
      currencyEl.addEventListener('change', updatePreview);
      updatePreview();
    });

    // 12. Dashboard Quick Budget Edit
    var quickForm = document.getElementById('dashboard-quick-budget-form');
    if (quickForm) {
      var qCat = document.getElementById('quick-budget-category');
      var qLimit = document.getElementById('quick-budget-limit');

      document.querySelectorAll('.quick-budget-edit-btn').forEach(function (btn) {
        btn.addEventListener('click', function () {
          if (qCat) qCat.value = btn.getAttribute('data-category') || 'Food';
          if (qLimit) {
            qLimit.value = btn.getAttribute('data-limit') || '';
            qLimit.focus();
          }
        });
      });

      quickForm.addEventListener('submit', function (e) {
        e.preventDefault();
        var cat = qCat ? qCat.value : '';
        var limit = parseFloat(qLimit ? qLimit.value : '');
        if (!cat || isNaN(limit) || limit <= 0) {
          showToast('Enter a valid positive budget limit.', 'warning');
          return;
        }
        fetch('/api/budgets', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': window.CSRF_TOKEN || '',
          },
          body: JSON.stringify({ category: cat, limit: limit }),
        })
          .then(function (r) { return r.json(); })
          .then(function (res) {
            if (res.success) {
              showToast('Budget updated for ' + cat + '. Reloading overview...', 'success');
              setTimeout(function () { window.location.reload(); }, 450);
            } else {
              showToast(res.error || 'Could not update budget.', 'danger');
            }
          })
          .catch(function () {
            showToast('Network error saving budget.', 'danger');
          });
      });
    }

    // 13. Global Keyboard Shortcuts ('/' search, 'Escape' closes modals/sidebar)
    document.addEventListener('keydown', function (e) {
      var tag = (document.activeElement && document.activeElement.tagName) || '';
      var typing = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT';

      if (e.key === '/' && !typing) {
        var searchBox = document.getElementById('client-live-search');
        if (searchBox) {
          e.preventDefault();
          searchBox.focus();
        }
      } else if (e.key === 'Escape') {
        if (expenseModal && expenseModal.classList.contains('show')) closeModal(expenseModal);
        if (deleteModal && deleteModal.classList.contains('show')) closeModal(deleteModal);
        if (sidebar && sidebar.classList.contains('mobile-open')) setSidebarOpen(false);
      }
    });
  });
})();
