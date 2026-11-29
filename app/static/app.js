/**
 * app/static/app.js
 * -----------------
 * Vanilla JS single-page application for OfferTrust.
 *
 * Architecture:
 *  - State object holds auth token, user info, current view
 *  - API module wraps fetch() with auth headers
 *  - Section manager shows/hides the correct <section>
 *  - Each dashboard (candidate, hr, transparency, admin) has its own init + render
 */

'use strict';

// ===========================================================================
// State
// ===========================================================================

const state = {
  token: localStorage.getItem('ot_token') || null,
  role: localStorage.getItem('ot_role') || null,
  userId: localStorage.getItem('ot_user_id') || null,
  userName: localStorage.getItem('ot_name') || null,
};

// ===========================================================================
// API helpers
// ===========================================================================

const API = {
  base: '',

  _headers(extra = {}) {
    const h = { 'Content-Type': 'application/json', ...extra };
    if (state.token) h['Authorization'] = `Bearer ${state.token}`;
    return h;
  },

  async get(path) {
    const r = await fetch(this.base + path, { headers: this._headers() });
    if (!r.ok) throw new Error((await r.json()).detail || r.statusText);
    return r.json();
  },

  async post(path, body) {
    const r = await fetch(this.base + path, {
      method: 'POST',
      headers: this._headers(),
      body: JSON.stringify(body),
    });
    if (!r.ok) throw new Error((await r.json()).detail || r.statusText);
    return r.json();
  },

  async patch(path, body) {
    const r = await fetch(this.base + path, {
      method: 'PATCH',
      headers: this._headers(),
      body: JSON.stringify(body),
    });
    if (!r.ok) throw new Error((await r.json()).detail || r.statusText);
    return r.json();
  },

  async postForm(path, formData) {
    const headers = {};
    if (state.token) headers['Authorization'] = `Bearer ${state.token}`;
    const r = await fetch(this.base + path, { method: 'POST', headers, body: formData });
    if (!r.ok) throw new Error((await r.json()).detail || r.statusText);
    return r.json();
  },

  async loginForm(email, password) {
    const body = new URLSearchParams({ username: email, password });
    const r = await fetch(this.base + '/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body,
    });
    if (!r.ok) throw new Error((await r.json()).detail || r.statusText);
    return r.json();
  },
};

// ===========================================================================
// Toast
// ===========================================================================

function toast(msg, type = 'info') {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.className = el.className.replace(/bg-\w+-\d+/, '');
  const colors = { info: 'bg-gray-900', success: 'bg-green-700', error: 'bg-red-700' };
  el.classList.add(colors[type] || 'bg-gray-900');
  el.style.opacity = '1';
  setTimeout(() => { el.style.opacity = '0'; }, 3200);
}

// ===========================================================================
// Section manager
// ===========================================================================

const SECTIONS = ['auth', 'candidate', 'hr', 'transparency', 'admin'];

function showSection(name) {
  SECTIONS.forEach(s => {
    const el = document.getElementById(`section-${s}`);
    if (el) el.classList.toggle('hidden', s !== name);
  });
}

// ===========================================================================
// Nav / Tabs
// ===========================================================================

const TAB_CONFIGS = {
  candidate: [
    { id: 'tab-c-offers', label: '📋 My Offers', section: 'candidate' },
    { id: 'tab-c-trans', label: '📊 Transparency', section: 'transparency' },
  ],
  hr: [
    { id: 'tab-h-dash', label: '🏢 HR Dashboard', section: 'hr' },
    { id: 'tab-h-trans', label: '📊 Transparency', section: 'transparency' },
  ],
  admin: [
    { id: 'tab-a-dash', label: '🔑 Admin', section: 'admin' },
    { id: 'tab-a-trans', label: '📊 Transparency', section: 'transparency' },
  ],
};

function renderTabs(role) {
  const nav = document.getElementById('dashboard-tabs');
  const inner = nav.querySelector('div');
  const tabs = TAB_CONFIGS[role] || [];
  inner.innerHTML = tabs.map(t => `
    <button id="${t.id}" role="tab" aria-selected="false"
            data-section="${t.section}"
            class="flex-1 py-3 text-xs font-semibold text-gray-500 hover:text-brand-600 focus:outline-none tab-btn">
      ${t.label}
    </button>
  `).join('');
  nav.classList.remove('hidden');

  inner.querySelectorAll('.tab-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      inner.querySelectorAll('.tab-btn').forEach(b => {
        b.classList.remove('text-brand-600', 'border-t-2', 'border-brand-600');
        b.setAttribute('aria-selected', 'false');
      });
      btn.classList.add('text-brand-600', 'border-t-2', 'border-brand-600');
      btn.setAttribute('aria-selected', 'true');
      const section = btn.dataset.section;
      showSection(section);
      if (section === 'candidate') initCandidate();
      if (section === 'hr') initHR();
      if (section === 'transparency') initTransparency();
      if (section === 'admin') initAdmin();
    });
  });

  // Click first tab by default
  inner.querySelector('.tab-btn')?.click();
}

// ===========================================================================
// Auth helpers
// ===========================================================================

function saveAuth(data) {
  state.token = data.access_token;
  state.role = data.role;
  state.userId = String(data.user_id);
  state.userName = data.full_name;
  localStorage.setItem('ot_token', data.access_token);
  localStorage.setItem('ot_role', data.role);
  localStorage.setItem('ot_user_id', String(data.user_id));
  localStorage.setItem('ot_name', data.full_name);
}

function clearAuth() {
  ['ot_token', 'ot_role', 'ot_user_id', 'ot_name'].forEach(k => localStorage.removeItem(k));
  state.token = state.role = state.userId = state.userName = null;
}

function afterLogin() {
  document.getElementById('nav-username').textContent = `👋 ${state.userName}`;
  document.getElementById('nav-username').classList.remove('hidden');
  document.getElementById('btn-logout').classList.remove('hidden');
  document.getElementById('section-auth').classList.add('hidden');
  renderTabs(state.role);
}

// ===========================================================================
// Auth section
// ===========================================================================

function initAuthSection() {
  // Tab switcher
  const tabLogin = document.getElementById('tab-login');
  const tabReg = document.getElementById('tab-register');
  const panelLogin = document.getElementById('panel-login');
  const panelReg = document.getElementById('panel-register');

  tabLogin.addEventListener('click', () => {
    tabLogin.classList.add('bg-brand-600', 'text-white');
    tabLogin.classList.remove('text-gray-600');
    tabReg.classList.remove('bg-brand-600', 'text-white');
    tabReg.classList.add('text-gray-600');
    panelLogin.classList.remove('hidden');
    panelReg.classList.add('hidden');
    tabLogin.setAttribute('aria-selected', 'true');
    tabReg.setAttribute('aria-selected', 'false');
  });

  tabReg.addEventListener('click', () => {
    tabReg.classList.add('bg-brand-600', 'text-white');
    tabReg.classList.remove('text-gray-600');
    tabLogin.classList.remove('bg-brand-600', 'text-white');
    tabLogin.classList.add('text-gray-600');
    panelReg.classList.remove('hidden');
    panelLogin.classList.add('hidden');
    tabReg.setAttribute('aria-selected', 'true');
    tabLogin.setAttribute('aria-selected', 'false');
  });

  // Show company field for HR
  document.getElementById('reg-role').addEventListener('change', e => {
    document.getElementById('reg-company-row').classList.toggle('hidden', e.target.value !== 'hr');
  });

  // Demo buttons
  document.querySelectorAll('.demo-btn').forEach(btn => {
    btn.addEventListener('click', async () => {
      const email = btn.dataset.email;
      const pass = btn.dataset.pass;
      try {
        const data = await API.loginForm(email, pass);
        saveAuth(data);
        afterLogin();
        toast(`Welcome, ${data.full_name}!`, 'success');
      } catch (err) {
        toast(`Login failed: ${err.message}`, 'error');
      }
    });
  });

  // Login form
  document.getElementById('form-login').addEventListener('submit', async e => {
    e.preventDefault();
    const email = document.getElementById('login-email').value.trim();
    const pass = document.getElementById('login-password').value;
    const errEl = document.getElementById('login-error');
    errEl.classList.add('hidden');
    try {
      const data = await API.loginForm(email, pass);
      saveAuth(data);
      afterLogin();
    } catch (err) {
      errEl.textContent = err.message;
      errEl.classList.remove('hidden');
    }
  });

  // Register form
  document.getElementById('form-register').addEventListener('submit', async e => {
    e.preventDefault();
    const errEl = document.getElementById('reg-error');
    errEl.classList.add('hidden');
    const body = {
      email: document.getElementById('reg-email').value.trim(),
      full_name: document.getElementById('reg-name').value.trim(),
      password: document.getElementById('reg-password').value,
      role: document.getElementById('reg-role').value,
      company: document.getElementById('reg-company').value.trim() || null,
    };
    try {
      const data = await API.post('/api/auth/register', body);
      saveAuth(data);
      afterLogin();
      toast('Account created!', 'success');
    } catch (err) {
      errEl.textContent = err.message;
      errEl.classList.remove('hidden');
    }
  });

  // Logout
  document.getElementById('btn-logout').addEventListener('click', () => {
    clearAuth();
    document.getElementById('nav-username').classList.add('hidden');
    document.getElementById('btn-logout').classList.add('hidden');
    document.getElementById('dashboard-tabs').classList.add('hidden');
    showSection('auth');
    document.getElementById('dashboard-tabs').querySelector('div').innerHTML = '';
  });
}

// ===========================================================================
// Candidate dashboard
// ===========================================================================

function statusBadge(s) {
  const map = {
    pending: 'bg-yellow-100 text-yellow-800',
    verified: 'bg-green-100 text-green-700',
    rejected: 'bg-red-100 text-red-700',
    offered: 'bg-blue-100 text-blue-700',
    accepted: 'bg-emerald-100 text-emerald-700',
    declined: 'bg-gray-100 text-gray-600',
    withdrawn: 'bg-orange-100 text-orange-700',
    joined: 'bg-purple-100 text-purple-700',
  };
  return `<span class="badge ${map[s] || 'bg-gray-100 text-gray-700'}">${s}</span>`;
}

async function initCandidate() {
  loadMyOffers();

  document.getElementById('btn-refresh-offers').onclick = loadMyOffers;

  document.getElementById('form-upload').onsubmit = async (e) => {
    e.preventDefault();
    const msgEl = document.getElementById('upload-msg');
    msgEl.textContent = 'Uploading…';
    msgEl.className = 'text-sm text-gray-500';
    const fd = new FormData(e.target);
    try {
      await API.postForm('/api/candidate/offers/upload', fd);
      msgEl.textContent = '✅ Uploaded successfully!';
      msgEl.className = 'text-sm text-green-600';
      e.target.reset();
      loadMyOffers();
    } catch (err) {
      msgEl.textContent = `❌ ${err.message}`;
      msgEl.className = 'text-sm text-red-600';
    }
  };
}

async function loadMyOffers() {
  const container = document.getElementById('offers-list');
  container.innerHTML = '<p class="text-gray-400 text-sm">Loading…</p>';
  try {
    const offers = await API.get('/api/candidate/offers');
    if (!offers.length) {
      container.innerHTML = '<p class="text-gray-400 text-sm">No offers yet. Upload your first offer above!</p>';
      return;
    }
    container.innerHTML = offers.map(o => `
      <article role="listitem" class="border border-gray-100 rounded-xl p-4 hover:shadow-sm transition"
               aria-label="Offer from ${o.company} for ${o.role}">
        <div class="flex flex-wrap items-start justify-between gap-2">
          <div>
            <p class="font-semibold text-gray-800">${esc(o.company)} — <span class="text-brand-600">${esc(o.role)}</span></p>
            <p class="text-xs text-gray-400 mt-0.5">ID: ${esc(o.offer_uid)} · ${new Date(o.created_at).toLocaleDateString()}</p>
          </div>
          <div class="flex gap-2 flex-wrap">
            ${statusBadge(o.status)}
            ${o.is_duplicate ? '<span class="badge bg-red-100 text-red-700">⚠️ Duplicate</span>' : ''}
          </div>
        </div>

        <div class="mt-3 grid grid-cols-3 gap-3 text-center">
          <div class="bg-gray-50 rounded-lg p-2">
            <p class="text-xs text-gray-500">Total CTC</p>
            <p class="font-bold text-gray-800">${o.ctc_total != null ? `₹${o.ctc_total}L` : '—'}</p>
          </div>
          <div class="bg-gray-50 rounded-lg p-2">
            <p class="text-xs text-gray-500">Fixed</p>
            <p class="font-bold text-gray-800">${o.ctc_fixed != null ? `₹${o.ctc_fixed}L` : '—'}</p>
          </div>
          <div class="bg-gray-50 rounded-lg p-2">
            <p class="text-xs text-gray-500">Variable</p>
            <p class="font-bold text-gray-800">${o.ctc_variable != null ? `₹${o.ctc_variable}L` : '—'}</p>
          </div>
        </div>

        ${o.verification_note ? `<p class="text-xs text-gray-500 mt-2 italic">${esc(o.verification_note)}</p>` : ''}

        <div class="mt-3 flex flex-wrap items-center gap-3">
          <!-- Status update -->
          <label for="status-${o.id}" class="sr-only">Update status for offer ${o.offer_uid}</label>
          <select id="status-${o.id}" data-offer="${o.id}"
                  class="border border-gray-300 rounded-lg px-2 py-1 text-xs focus:outline-none status-select"
                  aria-label="Update offer status">
            ${['accepted','declined','withdrawn','joined'].map(s =>
              `<option value="${s}" ${o.status === s ? 'selected' : ''}>${s.charAt(0).toUpperCase() + s.slice(1)}</option>`
            ).join('')}
          </select>
          <button data-offer="${o.id}" data-current="${o.status}"
                  class="bg-brand-600 text-white px-3 py-1 rounded-lg text-xs font-semibold hover:bg-brand-700
                         focus:outline-none status-update-btn"
                  aria-label="Save status update">
            Update
          </button>

          <!-- Consent toggle -->
          <label class="flex items-center gap-2 cursor-pointer" aria-label="Share compensation data">
            <span class="text-xs text-gray-600">Share CTC</span>
            <div class="relative">
              <input type="checkbox" class="sr-only consent-checkbox" data-offer="${o.id}"
                     ${o.consent_to_share_comp ? 'checked' : ''}
                     aria-label="Allow HR to view your compensation data for this offer" />
              <div class="toggle-track w-10 h-5 rounded-full ${o.consent_to_share_comp ? 'bg-brand-600' : 'bg-gray-300'}"></div>
              <div class="absolute top-0.5 left-0.5 w-4 h-4 bg-white rounded-full shadow transition-transform
                          ${o.consent_to_share_comp ? 'translate-x-5' : ''}"></div>
            </div>
          </label>
        </div>
      </article>
    `).join('');

    // Bind status update buttons
    container.querySelectorAll('.status-update-btn').forEach(btn => {
      btn.addEventListener('click', async () => {
        const offerId = btn.dataset.offer;
        const sel = document.getElementById(`status-${offerId}`);
        try {
          await API.patch(`/api/candidate/offers/${offerId}/status`, { status: sel.value });
          toast('Status updated!', 'success');
          loadMyOffers();
        } catch (err) {
          toast(`Error: ${err.message}`, 'error');
        }
      });
    });

    // Bind consent toggles
    container.querySelectorAll('.consent-checkbox').forEach(cb => {
      cb.addEventListener('change', async () => {
        const offerId = cb.dataset.offer;
        try {
          await API.patch(`/api/candidate/offers/${offerId}/consent`, { consent: cb.checked });
          toast(`CTC sharing ${cb.checked ? 'enabled' : 'disabled'}`, 'success');
          loadMyOffers();
        } catch (err) {
          toast(`Error: ${err.message}`, 'error');
        }
      });
    });

  } catch (err) {
    container.innerHTML = `<p class="text-red-500 text-sm">${esc(err.message)}</p>`;
  }
}

// ===========================================================================
// HR dashboard
// ===========================================================================

async function initHR() {
  loadPendingOffers();
  document.getElementById('btn-refresh-pending').onclick = loadPendingOffers;

  document.getElementById('form-issue').onsubmit = async (e) => {
    e.preventDefault();
    const msgEl = document.getElementById('issue-msg');
    msgEl.textContent = 'Issuing…';
    const body = {
      candidate_email: document.getElementById('iss-email').value.trim(),
      company: document.getElementById('iss-company').value.trim(),
      role: document.getElementById('iss-role').value.trim(),
      ctc_total: parseFloat(document.getElementById('iss-ctc').value),
      ctc_fixed: parseFloat(document.getElementById('iss-fixed').value),
      ctc_variable: parseFloat(document.getElementById('iss-variable').value),
    };
    try {
      const res = await API.post('/api/hr/offers/issue', body);
      msgEl.textContent = `✅ Offer issued: ${res.offer_uid}`;
      msgEl.className = 'text-sm text-green-600';
      e.target.reset();
    } catch (err) {
      msgEl.textContent = `❌ ${err.message}`;
      msgEl.className = 'text-sm text-red-600';
    }
  };

  document.getElementById('form-check').onsubmit = async (e) => {
    e.preventDefault();
    const email = document.getElementById('check-email').value.trim();
    const result = document.getElementById('check-result');
    try {
      const data = await API.get(`/api/hr/candidate/${encodeURIComponent(email)}/offers`);
      if (!data.has_active_offer) {
        result.innerHTML = `<p class="text-green-600 text-sm font-semibold">✅ ${esc(data.candidate_name)} has no active offers.</p>`;
        return;
      }
      result.innerHTML = `
        <p class="font-semibold text-sm text-gray-800 mb-2">${esc(data.candidate_name)} has ${data.active_offers.length} active offer(s):</p>
        ${data.active_offers.map(o => `
          <div class="bg-gray-50 rounded-lg p-3 mb-2 text-sm">
            <p><strong>${esc(o.company)}</strong> — ${esc(o.role)} · ${statusBadge(o.status)}</p>
            ${o.consent_given
              ? `<p class="text-xs text-gray-600 mt-1">CTC: ₹${o.ctc_total}L (Fixed: ₹${o.ctc_fixed}L · Variable: ₹${o.ctc_variable}L)</p>`
              : `<p class="text-xs text-orange-600 mt-1">⛔ CTC hidden — candidate has not given consent</p>`}
          </div>
        `).join('')}
      `;
    } catch (err) {
      result.innerHTML = `<p class="text-red-500 text-sm">${esc(err.message)}</p>`;
    }
  };
}

async function loadPendingOffers() {
  const container = document.getElementById('pending-list');
  container.innerHTML = '<p class="text-gray-400 text-sm">Loading…</p>';
  try {
    const offers = await API.get('/api/hr/offers/pending');
    if (!offers.length) {
      container.innerHTML = '<p class="text-gray-400 text-sm">No pending offers to verify.</p>';
      return;
    }
    container.innerHTML = offers.map(o => `
      <div role="listitem" class="border rounded-xl p-4 flex flex-wrap items-center justify-between gap-3"
           aria-label="Pending offer from ${o.company}">
        <div>
          <p class="font-semibold text-sm text-gray-800">${esc(o.company)} — ${esc(o.role)}</p>
          <p class="text-xs text-gray-500">By: ${esc(o.candidate_name)} · ${o.file_name ? esc(o.file_name) : 'No file'}</p>
          ${o.is_duplicate ? `<span class="badge bg-red-100 text-red-700 mt-1">⚠️ Duplicate detected</span>` : ''}
        </div>
        <div class="flex gap-2">
          <button data-id="${o.id}" data-action="verify"
                  class="verify-btn bg-green-600 text-white px-3 py-1 rounded-lg text-xs font-semibold
                         hover:bg-green-700 focus:outline-none"
                  aria-label="Verify offer from ${o.company}">
            ✅ Verify
          </button>
          <button data-id="${o.id}" data-action="reject"
                  class="verify-btn bg-red-600 text-white px-3 py-1 rounded-lg text-xs font-semibold
                         hover:bg-red-700 focus:outline-none"
                  aria-label="Reject offer from ${o.company}">
            ❌ Reject
          </button>
        </div>
      </div>
    `).join('');

    container.querySelectorAll('.verify-btn').forEach(btn => {
      btn.addEventListener('click', async () => {
        const note = btn.dataset.action === 'reject'
          ? prompt('Rejection reason (required):') || 'Rejected by HR'
          : 'Verified by HR';
        try {
          await API.patch(`/api/hr/offers/${btn.dataset.id}/verify`, {
            action: btn.dataset.action,
            note,
          });
          toast(`Offer ${btn.dataset.action}d!`, 'success');
          loadPendingOffers();
        } catch (err) {
          toast(`Error: ${err.message}`, 'error');
        }
      });
    });
  } catch (err) {
    container.innerHTML = `<p class="text-red-500 text-sm">${esc(err.message)}</p>`;
  }
}

// ===========================================================================
// Transparency dashboard
// ===========================================================================

async function initTransparency() {
  try {
    const data = await API.get('/api/transparency/dashboard');
    const tbody = document.getElementById('transparency-tbody');
    if (!data.stats.length) {
      tbody.innerHTML = `<tr><td colspan="6" class="px-4 py-6 text-center text-gray-400 text-sm">No verified offers with compensation data yet.</td></tr>`;
    } else {
      tbody.innerHTML = data.stats.map((s, i) => `
        <tr class="${i % 2 === 0 ? 'bg-white' : 'bg-blue-50/40'}">
          <td class="px-4 py-2 font-medium text-gray-800">${esc(s.company)}</td>
          <td class="px-4 py-2 text-gray-600">${esc(s.role)}</td>
          <td class="px-4 py-2 text-center font-semibold">${s.offer_count}</td>
          <td class="px-4 py-2 text-center text-blue-700 font-bold">${s.avg_ctc ? `₹${s.avg_ctc}L` : '—'}</td>
          <td class="px-4 py-2 text-center text-gray-500">${s.min_ctc ? `₹${s.min_ctc}L` : '—'}</td>
          <td class="px-4 py-2 text-center text-gray-500">${s.max_ctc ? `₹${s.max_ctc}L` : '—'}</td>
        </tr>
      `).join('');
    }

    // Public blacklist
    const blData = await API.get('/api/transparency/blacklist');
    const blContainer = document.getElementById('blacklist-list');
    if (!blData.length) {
      blContainer.innerHTML = '<p class="text-gray-400 text-sm">No blacklisted companies.</p>';
    } else {
      blContainer.innerHTML = blData.map(e => `
        <div role="listitem" class="bg-red-50 border border-red-100 rounded-xl p-4"
             aria-label="Blacklisted company: ${esc(e.company_name)}">
          <p class="font-semibold text-red-700">⛔ ${esc(e.company_name)}</p>
          <p class="text-sm text-gray-600 mt-1">${esc(e.reason)}</p>
          <p class="text-xs text-gray-400 mt-1">Added: ${new Date(e.created_at).toLocaleDateString()}</p>
        </div>
      `).join('');
    }
  } catch (err) {
    toast(`Error loading dashboard: ${err.message}`, 'error');
  }
}

// ===========================================================================
// Admin dashboard
// ===========================================================================

async function initAdmin() {
  loadFraudReports();
  loadAdminBlacklist();
  document.getElementById('btn-refresh-fraud').onclick = loadFraudReports;
  document.getElementById('btn-refresh-blacklist').onclick = loadAdminBlacklist;

  document.getElementById('form-fraud').onsubmit = async (e) => {
    e.preventDefault();
    const msgEl = document.getElementById('fraud-submit-msg');
    try {
      await API.post('/api/fraud/report', {
        company_name: document.getElementById('fr-company').value.trim(),
        description: document.getElementById('fr-desc').value.trim(),
      });
      msgEl.textContent = '✅ Report submitted!';
      msgEl.className = 'text-sm text-green-600';
      e.target.reset();
      loadFraudReports();
    } catch (err) {
      msgEl.textContent = `❌ ${err.message}`;
      msgEl.className = 'text-sm text-red-600';
    }
  };
}

async function loadFraudReports() {
  const container = document.getElementById('fraud-list');
  container.innerHTML = '<p class="text-gray-400 text-sm">Loading…</p>';
  try {
    const reports = await API.get('/api/fraud/reports');
    if (!reports.length) {
      container.innerHTML = '<p class="text-gray-400 text-sm">No fraud reports.</p>';
      return;
    }
    container.innerHTML = reports.map(r => `
      <div role="listitem" class="border rounded-xl p-4" aria-label="Fraud report against ${r.company_name}">
        <div class="flex justify-between items-start">
          <div>
            <p class="font-semibold text-sm text-gray-800">${esc(r.company_name)}</p>
            <p class="text-xs text-gray-500">By: ${esc(r.reporter_name)} · ${new Date(r.created_at).toLocaleDateString()}</p>
            <p class="text-sm text-gray-600 mt-1">${esc(r.description)}</p>
            ${r.admin_note ? `<p class="text-xs text-orange-600 mt-1">Note: ${esc(r.admin_note)}</p>` : ''}
          </div>
          <span class="badge ${r.status === 'approved' ? 'bg-green-100 text-green-700' : r.status === 'rejected' ? 'bg-red-100 text-red-700' : 'bg-yellow-100 text-yellow-700'}">${r.status}</span>
        </div>
        ${r.status === 'pending' ? `
          <div class="mt-3 flex gap-2">
            <button data-id="${r.id}" data-action="approve"
                    class="fraud-review-btn bg-green-600 text-white px-3 py-1 rounded-lg text-xs font-semibold
                           hover:bg-green-700 focus:outline-none"
                    aria-label="Approve fraud report and blacklist company">
              ✅ Approve & Blacklist
            </button>
            <button data-id="${r.id}" data-action="reject"
                    class="fraud-review-btn bg-gray-500 text-white px-3 py-1 rounded-lg text-xs font-semibold
                           hover:bg-gray-600 focus:outline-none"
                    aria-label="Reject fraud report">
              ❌ Dismiss
            </button>
          </div>
        ` : ''}
      </div>
    `).join('');

    container.querySelectorAll('.fraud-review-btn').forEach(btn => {
      btn.addEventListener('click', async () => {
        const reason = prompt(`Reason for ${btn.dataset.action} (required):`);
        if (!reason) return;
        try {
          await API.patch(`/api/fraud/reports/${btn.dataset.id}/review`, {
            action: btn.dataset.action,
            reason,
          });
          toast(`Report ${btn.dataset.action}d!`, 'success');
          loadFraudReports();
          loadAdminBlacklist();
        } catch (err) {
          toast(`Error: ${err.message}`, 'error');
        }
      });
    });
  } catch (err) {
    container.innerHTML = `<p class="text-red-500 text-sm">${esc(err.message)}</p>`;
  }
}

async function loadAdminBlacklist() {
  const container = document.getElementById('admin-blacklist-list');
  container.innerHTML = '<p class="text-gray-400 text-sm">Loading…</p>';
  try {
    const entries = await API.get('/api/fraud/blacklist/admin');
    if (!entries.length) {
      container.innerHTML = '<p class="text-gray-400 text-sm">Blacklist is empty.</p>';
      return;
    }
    container.innerHTML = entries.map(e => `
      <div role="listitem" class="border rounded-xl p-4 ${e.is_active ? '' : 'opacity-50'}"
           aria-label="${e.company_name} blacklist entry">
        <div class="flex justify-between items-start">
          <div>
            <p class="font-semibold text-sm text-gray-800">
              ${e.is_active ? '⛔' : '✅'} ${esc(e.company_name)}
            </p>
            <p class="text-xs text-gray-600 mt-1">${esc(e.reason)}</p>
            ${e.contact_email ? `<p class="text-xs text-gray-400">${esc(e.contact_email)}</p>` : ''}
            ${e.appeal_text ? `
              <div class="mt-2 bg-yellow-50 rounded p-2">
                <p class="text-xs font-semibold text-yellow-700">📩 Appeal:</p>
                <p class="text-xs text-gray-600">${esc(e.appeal_text)}</p>
              </div>` : ''}
          </div>
          <div class="flex flex-col items-end gap-1">
            <span class="badge ${e.is_active ? 'bg-red-100 text-red-700' : 'bg-gray-100 text-gray-500'}">
              ${e.is_active ? 'Active' : 'Removed'}
            </span>
            ${e.appeal_status ? `<span class="badge bg-yellow-100 text-yellow-700">Appeal: ${e.appeal_status}</span>` : ''}
          </div>
        </div>
        ${e.appeal_status === 'pending' ? `
          <div class="mt-3 flex gap-2">
            <button data-id="${e.id}" data-action="uphold"
                    class="appeal-btn bg-orange-600 text-white px-3 py-1 rounded-lg text-xs font-semibold
                           hover:bg-orange-700 focus:outline-none"
                    aria-label="Uphold blacklist for ${e.company_name}">
              Uphold
            </button>
            <button data-id="${e.id}" data-action="overturn"
                    class="appeal-btn bg-green-600 text-white px-3 py-1 rounded-lg text-xs font-semibold
                           hover:bg-green-700 focus:outline-none"
                    aria-label="Overturn blacklist for ${e.company_name}">
              Overturn
            </button>
          </div>
        ` : ''}
      </div>
    `).join('');

    container.querySelectorAll('.appeal-btn').forEach(btn => {
      btn.addEventListener('click', async () => {
        const note = prompt(`Note for appeal decision (${btn.dataset.action}):`);
        if (!note) return;
        try {
          await API.patch(`/api/fraud/blacklist/${btn.dataset.id}/appeal/review`, {
            action: btn.dataset.action,
            note,
          });
          toast(`Appeal ${btn.dataset.action}d!`, 'success');
          loadAdminBlacklist();
        } catch (err) {
          toast(`Error: ${err.message}`, 'error');
        }
      });
    });
  } catch (err) {
    container.innerHTML = `<p class="text-red-500 text-sm">${esc(err.message)}</p>`;
  }
}

// ===========================================================================
// Utilities
// ===========================================================================

function esc(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

// ===========================================================================
// Bootstrap
// ===========================================================================

document.addEventListener('DOMContentLoaded', () => {
  initAuthSection();

  // Restore session if token is still in localStorage
  if (state.token && state.role) {
    afterLogin();
  } else {
    showSection('auth');
  }
});
