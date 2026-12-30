// Public Landing, Login, Register, and Public Map Views (Agent 6)
import { api } from '../core/api.js';
import { setState, store } from '../core/store.js';
import { icon } from '../core/icons.js';
import { categoryLabel, esc, timeAgo } from '../core/utils.js';
import { mountMap } from '../components/map.js';
import { loadingSkeleton, severityBadge, statusBadge, toast } from '../components/ui.js';

function publicNavbar(active = '') {
  return `
    <header class="public-nav">
      <div class="public-nav-inner">
        <a href="#/" class="flex items-center gap-2" style="color:var(--text-primary);font-weight:700;font-size:1.1rem;text-decoration:none">
          <span class="brand-mark">${icon('pulse', 19)}</span>
          <span>CivicPulse</span>
        </a>
        <nav class="public-nav-links flex items-center gap-5 text-sm font-semibold" aria-label="Primary">
          <a href="#/map" style="color:${active === 'map' ? 'var(--brand)' : 'var(--text-secondary)'}">Live Issue Map</a>
          <a href="#/login" style="color:${active === 'login' ? 'var(--brand)' : 'var(--text-secondary)'}">Staff &amp; Admin</a>
        </nav>
        <div class="flex items-center gap-2">
          ${store.user
            ? `<a href="#/dashboard" class="btn btn-primary btn-sm">Open Workspace ${icon('arrowRight', 14)}</a>`
            : `<a href="#/login" class="btn btn-secondary btn-sm">Sign In</a>
               <a href="#/register" class="btn btn-primary btn-sm">Report an Issue</a>`
          }
        </div>
      </div>
    </header>
  `;
}

export async function renderLanding(container) {
  container.innerHTML = `
    ${publicNavbar('home')}
    <main id="main-content">
      <section class="hero">
        <div class="public-container hero-grid">
          <div>
            <div class="hero-kicker">${icon('sparkle', 14)} Explainable AI Civic Operations</div>
            <h1>Fix city infrastructure faster, together.</h1>
            <p class="hero-lead">
              CivicPulse connects residents, field maintenance crews, and city operations in one closed-loop platform—with photo-verified repairs, explainable AI triage, duplicate detection, and live hotspot mapping.
            </p>
            <div class="flex wrap gap-3">
              <a href="${store.user ? '#/report' : '#/register'}" class="btn btn-primary btn-lg">${icon('plus', 18)} Report an Issue</a>
              <a href="#/map" class="btn btn-secondary btn-lg" style="background:rgba(255,255,255,0.08);border-color:rgba(255,255,255,0.22);color:#fff">${icon('map', 18)} Explore Live Map</a>
            </div>
          </div>
          <div class="hero-stats-card" id="hero-stats">
            <div class="flex items-center justify-between mb-4">
              <span class="text-sm font-semibold" style="color:#e2e8f0">Live Municipal Pulse</span>
              <span class="badge badge-ai" style="background:rgba(99,102,241,0.25);border-color:rgba(165,180,252,0.35);color:#e0e7ff">Real-time DB</span>
            </div>
            <div class="hero-stat-grid">
              <div class="hero-stat-box"><div class="hero-stat-num" id="hs-total">—</div><div class="hero-stat-label">Public Reports</div></div>
              <div class="hero-stat-box"><div class="hero-stat-num" id="hs-resolved" style="color:#34d399">—</div><div class="hero-stat-label">Verified Resolved</div></div>
              <div class="hero-stat-box"><div class="hero-stat-num" id="hs-active" style="color:#60a5fa">—</div><div class="hero-stat-label">Active Queue</div></div>
              <div class="hero-stat-box"><div class="hero-stat-num" id="hs-rate">—</div><div class="hero-stat-label">Resolution Rate</div></div>
            </div>
            <div class="text-xs mt-4" style="color:#94a3b8" id="hs-ai-note">Checking AI intelligence engine…</div>
          </div>
        </div>
      </section>

      <section class="section">
        <div class="public-container">
          <div class="flex items-end justify-between wrap gap-3 mb-6">
            <div>
              <h2>Live Infrastructure Map</h2>
              <p class="page-subtitle">Browse reported potholes, leaks, outages, and verified repairs across all districts.</p>
            </div>
            <a href="#/map" class="btn btn-secondary btn-sm">Full-Screen Map ${icon('arrowRight', 14)}</a>
          </div>
          <div class="grid grid-sidebar-right">
            <div class="card card-padded" style="padding:10px" id="landing-map"></div>
            <div class="card">
              <div class="card-header"><h3>Recent Activity</h3><span class="text-xs muted">Public feed</span></div>
              <div id="landing-recent" class="card-body">${loadingSkeleton(4)}</div>
            </div>
          </div>
        </div>
      </section>

      <section class="section section-white">
        <div class="public-container">
          <div style="text-align:center;max-width:640px;margin:0 auto 40px">
            <h2>Built for every stakeholder in the repair loop</h2>
            <p class="page-subtitle">No more "black hole" 311 tickets—every report flows from citizen photo to verified field completion.</p>
          </div>
          <div class="grid grid-3">
            <div class="card card-padded">
              <div class="feature-icon-box">${icon('camera', 20)}</div>
              <h3>Citizens</h3>
              <p class="muted text-sm mt-2">Pin hazards on the map, attach photos, get instant AI categorization and tracking codes, and receive notifications at every milestone.</p>
            </div>
            <div class="card card-padded">
              <div class="feature-icon-box ai">${icon('sparkle', 20)}</div>
              <h3>Explainable AI Triage</h3>
              <p class="muted text-sm mt-2">Automatically classifies reports, scores urgency and equity-adjusted priority, flags nearby duplicates with percentage reasoning, and exposes hotspots.</p>
            </div>
            <div class="card card-padded">
              <div class="feature-icon-box success">${icon('checkCircle', 20)}</div>
              <h3>Verified Closure</h3>
              <p class="muted text-sm mt-2">Field crews upload after-repair photos before closing. Administrators verify before-vs-after evidence side-by-side to keep KPIs honest.</p>
            </div>
          </div>
        </div>
      </section>

      <footer style="padding:28px 0;color:var(--text-muted);font-size:12.5px">
        <div class="public-container flex items-center justify-between wrap gap-3">
          <span><strong>CivicPulse</strong> · AI-Powered Civic Infrastructure Platform</span>
          <span>Open311 GeoReport v2 read-only endpoint: <a href="/api/open311/v2/requests.json" target="_blank" rel="noopener">/api/open311/v2/requests.json</a></span>
        </div>
      </footer>
    </main>
  `;

  try {
    const [summary, list, hotspots] = await Promise.all([
      api.get('/api/analytics/public'),
      api.get('/api/incidents?scope=public&sort=newest&limit=50'),
      api.get('/api/ai/hotspots'),
    ]);
    const el = (id) => container.querySelector(`#${id}`);
    if (el('hs-total')) el('hs-total').textContent = summary.total_reports;
    if (el('hs-resolved')) el('hs-resolved').textContent = summary.resolved_count;
    if (el('hs-active')) el('hs-active').textContent = summary.active_count;
    if (el('hs-rate')) el('hs-rate').textContent = `${summary.resolution_rate_pct}%`;
    if (el('hs-ai-note')) el('hs-ai-note').textContent = `AI Engine: ${summary.ai_status.active_provider} (${summary.ai_status.mode.replace(/_/g, ' ')})`;

    const mapEl = container.querySelector('#landing-map');
    if (mapEl) {
      mountMap(mapEl, {
        incidents: list.items,
        hotspots: hotspots.items,
        heightClass: '',
        centerLat: store.meta.map_center?.lat ?? 40.7145,
        centerLng: store.meta.map_center?.lng ?? -74.0055,
      });
    }
    const recentEl = container.querySelector('#landing-recent');
    if (recentEl) {
      if (!list.items.length) {
        recentEl.innerHTML = '<div class="muted text-sm">No reports yet. Be the first to report an issue!</div>';
      } else {
        recentEl.innerHTML = `<div class="flex-col gap-3">${list.items.slice(0, 5).map((i) => `
          <a href="#/incidents/${i.id}" class="recent-item-link" style="text-decoration:none;color:inherit;border:1px solid var(--border-subtle);border-radius:10px;padding:11px 12px;display:block">
            <div class="flex items-center justify-between gap-2 mb-1">
              <span class="mono text-xs muted">${esc(i.tracking_code)}</span>
              ${statusBadge(i.status)}
            </div>
            <div class="font-semibold text-sm truncate">${esc(i.title)}</div>
            <div class="text-xs muted mt-1">${esc(categoryLabel(i.category))} · ${esc(i.district)} · ${timeAgo(i.created_at)}</div>
          </a>
        `).join('')}</div>`;
      }
    }
  } catch (err) {
    toast(`Failed to load live summary: ${err.message}`, 'error');
  }
}

export async function renderLogin(container) {
  container.innerHTML = `
    ${publicNavbar('login')}
    <main id="main-content" class="auth-wrap">
      <div class="auth-card">
        <div class="flex items-center gap-2 mb-2">
          <span class="brand-mark">${icon('pulse', 18)}</span>
          <h2>Sign in to CivicPulse</h2>
        </div>
        <p class="muted text-sm mb-6">Citizens, maintenance staff, and administrators sign in here.</p>
        <div id="auth-err"></div>
        <form id="login-form" class="form-grid" novalidate>
          <div class="field">
            <label class="field-label" for="login-email">Email Address</label>
            <input id="login-email" name="email" type="email" class="input" required autocomplete="email" placeholder="you@example.com" />
          </div>
          <div class="field">
            <label class="field-label" for="login-password">Password</label>
            <input id="login-password" name="password" type="password" class="input" required autocomplete="current-password" placeholder="••••••••" />
          </div>
          <button type="submit" class="btn btn-primary w-full" id="login-btn">Sign In</button>
        </form>
        <p class="text-sm muted mt-4" style="text-align:center">
          <a href="#/forgot-password" class="font-semibold">Forgot password?</a> ·
          New citizen? <a href="#/register" class="font-semibold">Create an account</a>
        </p>

        ${store.meta.seed_demo_enabled ? `
        <div class="demo-cred-box">
          <div class="font-semibold mb-1">Evaluation Demo Accounts (password: <span class="mono">CivicPulse123!</span>)</div>
          <button type="button" class="demo-cred-btn" data-demo="citizen@civicpulse.local">
            <span><strong>Citizen</strong> · Maya Chen</span><span class="mono muted">citizen@civicpulse.local</span>
          </button>
          <button type="button" class="demo-cred-btn" data-demo="staff.roads@civicpulse.local">
            <span><strong>Staff (Roads)</strong> · Marcus Rivera</span><span class="mono muted">staff.roads@civicpulse.local</span>
          </button>
          <button type="button" class="demo-cred-btn" data-demo="admin@civicpulse.local">
            <span><strong>Administrator</strong> · Elena Vance</span><span class="mono muted">admin@civicpulse.local</span>
          </button>
        </div>` : ''}
      </div>
    </main>
  `;

  const emailIn = container.querySelector('#login-email');
  const pwIn = container.querySelector('#login-password');
  container.querySelectorAll('[data-demo]').forEach((btn) => {
    btn.addEventListener('click', () => {
      emailIn.value = btn.dataset.demo;
      pwIn.value = 'CivicPulse123!';
      container.querySelector('#login-form').requestSubmit();
    });
  });

  container.querySelector('#login-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const errBox = container.querySelector('#auth-err');
    const btn = container.querySelector('#login-btn');
    errBox.innerHTML = '';
    btn.disabled = true;
    btn.textContent = 'Signing in…';
    try {
      const res = await api.post('/api/auth/login', {
        email: emailIn.value.trim(),
        password: pwIn.value,
      });
      if (res.mfa_required) {
        container.querySelector('.auth-card').innerHTML = `
          <div class="flex items-center gap-2 mb-2">
            <span class="brand-mark">${icon('shield', 18)}</span>
            <h2>Two-Factor Verification</h2>
          </div>
          <p class="muted text-sm mb-4">Enter the 6-digit code from your authenticator app or a recovery backup code for <strong>${esc(res.email)}</strong>.</p>
          <div id="mfa-login-err"></div>
          <form id="mfa-login-form" class="form-grid">
            <div class="field">
              <label class="field-label" for="mfa-login-code">Authentication Code</label>
              <input id="mfa-login-code" class="input mono" required placeholder="123456 or AB12-CD34" autocomplete="one-time-code" />
            </div>
            <button type="submit" class="btn btn-primary w-full">Verify &amp; Sign In</button>
            <a href="#/login" class="btn btn-ghost btn-sm w-full" style="text-align:center">Back to Sign In</a>
          </form>
        `;
        container.querySelector('#mfa-login-form').addEventListener('submit', async (ev) => {
          ev.preventDefault();
          try {
            const verified = await api.post('/api/auth/login/mfa', {
              mfa_token: res.mfa_token,
              code: container.querySelector('#mfa-login-code').value.trim(),
            });
            setState({ user: verified.user, csrfToken: verified.csrf_token });
            await api.refreshAuth();
            toast(`Welcome back, ${verified.user.full_name}!`, 'success');
            window.location.hash = '#/dashboard';
          } catch (mErr) {
            container.querySelector('#mfa-login-err').innerHTML = `<div class="alert alert-danger mb-3">${esc(mErr.message)}</div>`;
          }
        });
        return;
      }
      setState({ user: res.user, csrfToken: res.csrf_token });
      await api.refreshAuth();
      toast(`Welcome back, ${res.user.full_name}!`, 'success');
      window.location.hash = '#/dashboard';
    } catch (err) {
      errBox.innerHTML = `<div class="alert alert-danger mb-4">${icon('alert', 16)}<span>${esc(err.message)}</span></div>`;
      btn.disabled = false;
      btn.textContent = 'Sign In';
    }
  });
}

export async function renderForgotPassword(container) {
  container.innerHTML = `
    ${publicNavbar('login')}
    <main id="main-content" class="auth-wrap">
      <div class="auth-card">
        <h2 class="mb-2">Reset Your Password</h2>
        <p class="muted text-sm mb-5">Enter your account email and we will send you a single-use password reset link.</p>
        <div id="fp-msg"></div>
        <form id="fp-form" class="form-grid">
          <div class="field">
            <label class="field-label" for="fp-email">Email Address</label>
            <input id="fp-email" type="email" class="input" required placeholder="you@example.com" />
          </div>
          <button type="submit" class="btn btn-primary w-full">Send Reset Link</button>
        </form>
        <p class="text-sm muted mt-4" style="text-align:center"><a href="#/login">Back to Sign In</a></p>
      </div>
    </main>
  `;
  container.querySelector('#fp-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      const r = await api.post('/api/auth/forgot-password', { email: container.querySelector('#fp-email').value.trim() });
      const devHtml = r.dev_token
        ? `<div class="mt-2">Dev reset link: <a href="#/reset-password?token=${encodeURIComponent(r.dev_token)}">Reset password now →</a></div>`
        : '';
      container.querySelector('#fp-msg').innerHTML = `<div class="alert alert-info mb-4"><div>${esc(r.message)}${devHtml}</div></div>`;
    } catch (err) {
      container.querySelector('#fp-msg').innerHTML = `<div class="alert alert-danger mb-4">${esc(err.message)}</div>`;
    }
  });
}

export async function renderResetPassword(container, queryStr = '') {
  const params = new URLSearchParams(queryStr);
  const token = params.get('token') || '';
  container.innerHTML = `
    ${publicNavbar('login')}
    <main id="main-content" class="auth-wrap">
      <div class="auth-card">
        <h2 class="mb-2">Set New Password</h2>
        <p class="muted text-sm mb-5">Choose a strong password (at least 8 characters, including a letter and a number).</p>
        <div id="rp-msg"></div>
        <form id="rp-form" class="form-grid">
          <div class="field">
            <label class="field-label" for="rp-token">Reset Token</label>
            <input id="rp-token" class="input mono" value="${esc(token)}" required />
          </div>
          <div class="field">
            <label class="field-label" for="rp-pw">New Password</label>
            <input id="rp-pw" type="password" class="input" required minlength="8" autocomplete="new-password" />
          </div>
          <button type="submit" class="btn btn-primary w-full">Reset Password</button>
        </form>
      </div>
    </main>
  `;
  container.querySelector('#rp-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      const r = await api.post('/api/auth/reset-password', {
        token: container.querySelector('#rp-token').value.trim(),
        password: container.querySelector('#rp-pw').value,
      });
      toast(r.message, 'success');
      window.location.hash = '#/login';
    } catch (err) {
      container.querySelector('#rp-msg').innerHTML = `<div class="alert alert-danger mb-4">${esc(err.message)}</div>`;
    }
  });
}

export async function renderVerifyEmail(container, queryStr = '') {
  const params = new URLSearchParams(queryStr);
  const token = params.get('token') || '';
  container.innerHTML = `
    ${publicNavbar('login')}
    <main id="main-content" class="auth-wrap">
      <div class="auth-card" style="text-align:center">
        <h2 class="mb-3">Email Verification</h2>
        <div id="ve-msg" class="text-sm muted">Verifying token…</div>
      </div>
    </main>
  `;
  try {
    await api.post('/api/auth/verify-email', { token });
    container.querySelector('#ve-msg').innerHTML = `
      <div class="alert alert-success mb-4">${icon('checkCircle', 16)}<span>Your email address has been verified!</span></div>
      <a href="${store.user ? '#/profile' : '#/login'}" class="btn btn-primary">Continue</a>
    `;
  } catch (err) {
    container.querySelector('#ve-msg').innerHTML = `
      <div class="alert alert-danger mb-4">${esc(err.message)}</div>
      <a href="#/login" class="btn btn-secondary">Back to Sign In</a>
    `;
  }
}

export async function renderRegister(container) {
  container.innerHTML = `
    ${publicNavbar('register')}
    <main id="main-content" class="auth-wrap">
      <div class="auth-card">
        <div class="flex items-center gap-2 mb-2">
          <span class="brand-mark">${icon('pulse', 18)}</span>
          <h2>Create Citizen Account</h2>
        </div>
        <p class="muted text-sm mb-6">Submit infrastructure reports, track live repairs, and receive status alerts.</p>
        <div id="reg-err"></div>
        <form id="reg-form" class="form-grid" novalidate>
          <div class="field">
            <label class="field-label" for="reg-name">Full Name</label>
            <input id="reg-name" type="text" class="input" required placeholder="Alex Morgan" />
          </div>
          <div class="field">
            <label class="field-label" for="reg-email">Email Address</label>
            <input id="reg-email" type="email" class="input" required placeholder="alex@example.com" />
          </div>
          <div class="field">
            <label class="field-label" for="reg-phone">Phone (optional)</label>
            <input id="reg-phone" type="tel" class="input" placeholder="555-0199" />
          </div>
          <div class="field">
            <label class="field-label" for="reg-pw">Password</label>
            <input id="reg-pw" type="password" class="input" required minlength="8" placeholder="Min 8 chars, include a letter & number" />
          </div>
          <button type="submit" class="btn btn-primary w-full" id="reg-btn">Create Account</button>
        </form>
        <p class="text-sm muted mt-4" style="text-align:center">Already have an account? <a href="#/login" class="font-semibold">Sign in</a></p>
      </div>
    </main>
  `;

  container.querySelector('#reg-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const errBox = container.querySelector('#reg-err');
    const btn = container.querySelector('#reg-btn');
    errBox.innerHTML = '';
    btn.disabled = true;
    btn.textContent = 'Creating account…';
    try {
      const res = await api.post('/api/auth/register', {
        full_name: container.querySelector('#reg-name').value.trim(),
        email: container.querySelector('#reg-email').value.trim(),
        phone: container.querySelector('#reg-phone').value.trim(),
        password: container.querySelector('#reg-pw').value,
      });
      setState({ user: res.user, csrfToken: res.csrf_token });
      toast('Account created! Welcome to CivicPulse.', 'success');
      window.location.hash = '#/dashboard';
    } catch (err) {
      errBox.innerHTML = `<div class="alert alert-danger mb-4">${icon('alert', 16)}<span>${esc(err.message)}</span></div>`;
      btn.disabled = false;
      btn.textContent = 'Create Account';
    }
  });
}

export async function renderPublicMap(container, embedded = false) {
  container.innerHTML = `
    ${embedded ? '' : publicNavbar('map')}
    <div class="${embedded ? '' : 'public-container section'}" style="${embedded ? '' : 'padding-top:28px'}">
      <div class="page-header">
        <div>
          <h1>Community Issue Map</h1>
          <p class="page-subtitle">Explore reported infrastructure problems and active hotspot concentrations.</p>
        </div>
        <a href="${store.user ? '#/report' : '#/register'}" class="btn btn-primary">${icon('plus', 16)} Report an Issue</a>
      </div>
      <div class="card card-padded mb-4">
        <div class="filter-bar">
          <input class="input search-input" id="pm-q" placeholder="Search title, code, or address…" />
          <select class="select" id="pm-cat">
            <option value="">All Categories</option>
            ${store.meta.categories.map((c) => `<option value="${esc(c.code)}">${esc(c.label)}</option>`).join('')}
          </select>
          <select class="select" id="pm-sev">
            <option value="">All Severities</option>
            <option value="critical">Critical</option><option value="high">High</option>
            <option value="medium">Medium</option><option value="low">Low</option>
          </select>
        </div>
      </div>
      <div class="grid grid-sidebar-right">
        <div class="card" style="padding:10px" id="pm-map"></div>
        <div class="card">
          <div class="card-header"><h3>Visible Incidents</h3><span class="badge badge-neutral" id="pm-count">0</span></div>
          <div class="card-body" id="pm-list" style="max-height:520px;overflow-y:auto">${loadingSkeleton(5)}</div>
        </div>
      </div>
    </div>
  `;

  const mapInst = mountMap(container.querySelector('#pm-map'), {
    heightClass: 'tall',
    centerLat: store.meta.map_center?.lat ?? 40.7145,
    centerLng: store.meta.map_center?.lng ?? -74.0055,
  });

  async function load() {
    const q = container.querySelector('#pm-q').value.trim();
    const cat = container.querySelector('#pm-cat').value;
    const sev = container.querySelector('#pm-sev').value;
    const params = new URLSearchParams({ scope: 'public', sort: 'priority', limit: '150' });
    if (q) params.set('q', q);
    if (cat) params.set('category', cat);
    if (sev) params.set('severity', sev);
    const [data, hs] = await Promise.all([
      api.get(`/api/incidents?${params.toString()}`),
      api.get('/api/ai/hotspots'),
    ]);
    container.querySelector('#pm-count').textContent = data.items.length;
    mapInst.update({ incidents: data.items, hotspots: hs.items });
    const listEl = container.querySelector('#pm-list');
    if (!data.items.length) {
      listEl.innerHTML = '<div class="muted text-sm" style="text-align:center;padding:24px">No matching incidents found.</div>';
      return;
    }
    listEl.innerHTML = `<div class="flex-col gap-3">${data.items.map((i) => `
      <a href="#/incidents/${i.id}" style="text-decoration:none;color:inherit;border:1px solid var(--border-subtle);border-radius:10px;padding:11px;display:block">
        <div class="flex items-center justify-between gap-2 mb-1">
          <span class="mono text-xs muted">${esc(i.tracking_code)}</span>
          ${severityBadge(i.severity)}
        </div>
        <div class="font-semibold text-sm">${esc(i.title)}</div>
        <div class="flex items-center justify-between mt-2">
          <span class="text-xs muted">${esc(i.district)}</span>
          ${statusBadge(i.status)}
        </div>
      </a>
    `).join('')}</div>`;
  }

  container.querySelector('#pm-q').addEventListener('input', () => load());
  container.querySelector('#pm-cat').addEventListener('change', load);
  container.querySelector('#pm-sev').addEventListener('change', load);
  await load();
}
