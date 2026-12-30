// CivicPulse SPA Router, Authenticated Shell, and Notification Popover (Agent 5 & Agent 6)
import { api } from './core/api.js';
import { setState, store } from './core/store.js';
import { icon } from './core/icons.js';
import { esc, roleLabel, timeAgo } from './core/utils.js';
import { toast } from './components/ui.js';
import {
  renderForgotPassword,
  renderLanding,
  renderLogin,
  renderPublicMap,
  renderRegister,
  renderResetPassword,
  renderVerifyEmail,
} from './views/public.js';
import { renderCitizenDashboard, renderMyReports, renderReportForm } from './views/citizen.js';
import { renderStaffDashboard } from './views/staff.js';
import { renderAdminDashboard, renderAdminDuplicates, renderAdminIncidents, renderAdminUsers, renderAuditLogs } from './views/admin.js';
import { renderIncidentDetail } from './views/incident_detail.js';
import { renderProfile } from './views/profile.js';

const appRoot = document.getElementById('app');

function navItemsForRole(role) {
  const common = [
    { href: '#/dashboard', label: 'Dashboard', icon: 'dashboard' },
    { href: '#/map', label: 'Issue Map', icon: 'map' },
    { href: '#/report', label: 'Report Issue', icon: 'plus' },
  ];
  if (role === 'admin') {
    return [
      { section: 'Operations' },
      { href: '#/dashboard', label: 'Control Center', icon: 'barChart' },
      { href: '#/admin/incidents', label: 'All Incidents', icon: 'list' },
      { href: '#/admin/duplicates', label: 'Duplicate Queue', icon: 'copy' },
      { href: '#/map', label: 'Live Map', icon: 'map' },
      { section: 'Administration' },
      { href: '#/admin/users', label: 'Staff & Users', icon: 'users' },
      { href: '#/admin/audit', label: 'Audit & Deliveries', icon: 'shield' },
      { section: 'Account' },
      { href: '#/report', label: 'Submit Report', icon: 'plus' },
      { href: '#/profile', label: 'Profile & Security', icon: 'shield' },
    ];
  }
  if (role === 'staff') {
    return [
      { section: 'Field Operations' },
      { href: '#/dashboard', label: 'Assigned Tasks', icon: 'clipboard' },
      { href: '#/map', label: 'City Issue Map', icon: 'map' },
      { section: 'Account' },
      { href: '#/report', label: 'Report Issue', icon: 'plus' },
      { href: '#/my-reports', label: 'My Reports', icon: 'list' },
      { href: '#/profile', label: 'Profile & Security', icon: 'shield' },
    ];
  }
  return [
    { section: 'Citizen Portal' },
    ...common,
    { href: '#/my-reports', label: 'My Reports', icon: 'clipboard' },
    { section: 'Account' },
    { href: '#/profile', label: 'Profile & Security', icon: 'shield' },
  ];
}

function renderWorkspaceShell(activePath, title) {
  const u = store.user;
  const items = navItemsForRole(u.role);
  const unread = store.unreadNotifications || 0;
  const mfaBanner = (store.meta.require_admin_mfa && u.role === 'admin' && !u.mfa_enabled)
    ? `<div class="alert alert-warning mb-4">${icon('shield', 16)}<span><strong>Security recommendation:</strong> Enable TOTP two-factor authentication in <a href="#/profile">Profile &amp; Security</a>.</span></div>`
    : '';

  appRoot.innerHTML = `
    <div class="app-shell">
      <div class="sidebar-backdrop ${store.sidebarOpen ? 'open' : ''}" id="sb-backdrop"></div>
      <aside class="sidebar ${store.sidebarOpen ? 'open' : ''}" aria-label="Workspace Navigation">
        <div class="sidebar-brand" id="sb-home">
          <span class="brand-mark">${icon('pulse', 18)}</span>
          <span>CivicPulse</span>
        </div>
        <nav class="sidebar-nav">
          ${items.map((it) => it.section
            ? `<div class="nav-section-label">${esc(it.section)}</div>`
            : `<button type="button" class="nav-item ${activePath === it.href.slice(1) ? 'active' : ''}" data-nav="${esc(it.href)}">
                 ${icon(it.icon, 17)} <span>${esc(it.label)}</span>
               </button>`
          ).join('')}
        </nav>
        <div class="sidebar-footer">
          <div class="flex items-center gap-2 mb-3" style="cursor:pointer" id="sb-profile-card">
            <span class="avatar ${esc(u.role)}">${esc(u.avatar_initials)}</span>
            <div style="min-width:0;flex:1">
              <div class="text-sm font-semibold truncate" style="color:#fff">${esc(u.full_name)}</div>
              <div class="text-xs truncate" style="color:#94a3b8">${esc(roleLabel(u.role))}</div>
            </div>
          </div>
          <button type="button" class="nav-item" id="btn-logout" style="padding:8px 10px">
            ${icon('logout', 16)} <span>Sign Out</span>
          </button>
        </div>
      </aside>
      <div class="main-area">
        <header class="topbar">
          <div class="flex items-center gap-3">
            <button type="button" class="menu-toggle" id="btn-menu" aria-label="Toggle navigation">${icon('menu', 18)}</button>
            <span class="topbar-title">${esc(title)}</span>
          </div>
          <div class="flex items-center gap-3" style="position:relative">
            <span class="badge badge-ai" title="Active AI provider">${icon('sparkle', 12)} ${esc(store.meta.ai_status?.active_provider || 'local-xai')}</span>
            <button type="button" class="btn btn-ghost btn-icon notif-btn" id="btn-notif" aria-label="Notifications">
              ${icon('bell', 18)}
              ${unread > 0 ? `<span class="notif-dot" id="notif-badge">${unread > 99 ? '99+' : unread}</span>` : ''}
            </button>
            <div id="notif-popover-slot"></div>
          </div>
        </header>
        <main class="content">${mfaBanner}<div id="main-content"></div></main>
      </div>
    </div>
  `;

  appRoot.querySelector('#sb-home').addEventListener('click', () => { window.location.hash = '#/dashboard'; });
  appRoot.querySelector('#sb-profile-card').addEventListener('click', () => { window.location.hash = '#/profile'; });
  appRoot.querySelectorAll('[data-nav]').forEach((btn) => {
    btn.addEventListener('click', () => {
      setState({ sidebarOpen: false });
      window.location.hash = btn.dataset.nav;
    });
  });
  appRoot.querySelector('#btn-menu').addEventListener('click', () => {
    appRoot.querySelector('.sidebar').classList.toggle('open');
    appRoot.querySelector('#sb-backdrop').classList.toggle('open');
  });
  appRoot.querySelector('#sb-backdrop').addEventListener('click', () => {
    appRoot.querySelector('.sidebar').classList.remove('open');
    appRoot.querySelector('#sb-backdrop').classList.remove('open');
  });
  appRoot.querySelector('#btn-logout').addEventListener('click', async () => {
    try { await api.post('/api/auth/logout'); } catch { /* ignore */ }
    setState({ user: null, csrfToken: null, unreadNotifications: 0 });
    toast('Signed out.', 'info');
    window.location.hash = '#/';
  });

  // Notifications popover
  let notifOpen = false;
  appRoot.querySelector('#btn-notif').addEventListener('click', async (e) => {
    e.stopPropagation();
    const slot = appRoot.querySelector('#notif-popover-slot');
    notifOpen = !notifOpen;
    if (!notifOpen) { slot.innerHTML = ''; return; }
    const data = await api.get('/api/notifications');
    setState({ unreadNotifications: data.unread_count });
    slot.innerHTML = `
      <div class="popover" role="region" aria-label="Notifications">
        <div class="flex items-center justify-between" style="padding:12px 16px;border-bottom:1px solid var(--border)">
          <strong class="text-sm">Notifications (${data.unread_count})</strong>
          <div class="flex gap-1">
            ${data.unread_count ? `<button type="button" class="btn btn-ghost btn-sm" id="mark-all-read">Mark all</button>` : ''}
            <a href="#/profile" class="btn btn-ghost btn-sm" id="notif-prefs-link">Prefs</a>
          </div>
        </div>
        <div style="max-height:360px;overflow-y:auto">
          ${data.items.length ? data.items.map((n) => `
            <div class="notif-item ${n.is_read ? '' : 'unread'}" data-nid="${n.id}" data-inc="${n.incident_id || ''}">
              <div class="font-semibold text-xs">${esc(n.title)}</div>
              <div class="text-xs secondary mt-1">${esc(n.body)}</div>
              <div class="text-xs muted mt-1">${timeAgo(n.created_at)}</div>
            </div>
          `).join('') : '<div class="muted text-xs" style="padding:24px;text-align:center">You are all caught up.</div>'}
        </div>
      </div>
    `;
    slot.querySelector('#mark-all-read')?.addEventListener('click', async () => {
      await api.post('/api/notifications/read', { all: true });
      setState({ unreadNotifications: 0 });
      appRoot.querySelector('#notif-badge')?.remove();
      slot.innerHTML = '';
      notifOpen = false;
    });
    slot.querySelector('#notif-prefs-link')?.addEventListener('click', () => { slot.innerHTML = ''; notifOpen = false; });
    slot.querySelectorAll('[data-nid]').forEach((el) => {
      el.addEventListener('click', async () => {
        await api.post('/api/notifications/read', { id: Number(el.dataset.nid) });
        slot.innerHTML = '';
        notifOpen = false;
        if (el.dataset.inc) window.location.hash = `#/incidents/${el.dataset.inc}`;
      });
    });
    const dismiss = (ev) => {
      if (!slot.contains(ev.target)) { slot.innerHTML = ''; notifOpen = false; document.removeEventListener('click', dismiss); }
    };
    setTimeout(() => document.addEventListener('click', dismiss), 0);
  });

  return appRoot.querySelector('#main-content');
}

async function route() {
  const rawHash = window.location.hash.slice(1) || '/';
  const [path, queryStr = ''] = rawHash.split('?');
  setState({ route: path });

  // Public routes
  if (path === '/' || path === '') return renderLanding(appRoot);
  if (path === '/login') {
    if (store.user) { window.location.hash = '#/dashboard'; return; }
    return renderLogin(appRoot);
  }
  if (path === '/register') {
    if (store.user) { window.location.hash = '#/dashboard'; return; }
    return renderRegister(appRoot);
  }
  if (path === '/forgot-password') return renderForgotPassword(appRoot);
  if (path === '/reset-password') return renderResetPassword(appRoot, queryStr);
  if (path === '/verify-email') return renderVerifyEmail(appRoot, queryStr);
  if (path === '/map' && !store.user) return renderPublicMap(appRoot, false);

  const incMatch = path.match(/^\/incidents\/(\d+)$/);
  if (incMatch && !store.user) {
    appRoot.innerHTML = `<div class="public-container section" id="main-content"></div>`;
    return renderIncidentDetail(appRoot.querySelector('#main-content'), Number(incMatch[1]));
  }

  // Protected routes
  if (!store.user) {
    window.location.hash = '#/login';
    return;
  }

  const role = store.user.role;
  if (path === '/dashboard') {
    if (role === 'admin') return renderAdminDashboard(renderWorkspaceShell('/dashboard', 'Operations Control Center'));
    if (role === 'staff') return renderStaffDashboard(renderWorkspaceShell('/dashboard', 'Maintenance Workspace'));
    return renderCitizenDashboard(renderWorkspaceShell('/dashboard', 'Citizen Dashboard'));
  }
  if (path === '/report') return renderReportForm(renderWorkspaceShell('/report', 'Report Issue'));
  if (path === '/my-reports') return renderMyReports(renderWorkspaceShell('/my-reports', 'My Reports'));
  if (path === '/profile') return renderProfile(renderWorkspaceShell('/profile', 'Profile & Security'));
  if (path === '/map') return renderPublicMap(renderWorkspaceShell('/map', 'Live Issue Map'), true);
  if (incMatch) return renderIncidentDetail(renderWorkspaceShell('', 'Incident Details'), Number(incMatch[1]));

  // Admin routes
  if (path.startsWith('/admin/')) {
    if (role !== 'admin') {
      toast('Administrator access required.', 'error');
      window.location.hash = '#/dashboard';
      return;
    }
    if (path === '/admin/incidents') return renderAdminIncidents(renderWorkspaceShell('/admin/incidents', 'All Incidents'), queryStr);
    if (path === '/admin/duplicates') return renderAdminDuplicates(renderWorkspaceShell('/admin/duplicates', 'AI Duplicate Queue'));
    if (path === '/admin/users') return renderAdminUsers(renderWorkspaceShell('/admin/users', 'Staff & User Management'));
    if (path === '/admin/audit') return renderAuditLogs(renderWorkspaceShell('/admin/audit', 'Audit & Delivery Logs'));
  }

  window.location.hash = '#/dashboard';
}

async function boot() {
  try {
    await Promise.all([api.loadMeta(), api.refreshAuth()]);
  } catch (err) {
    toast(`Initialization warning: ${err.message}`, 'warning');
  }
  window.addEventListener('hashchange', route);
  route();
}

boot();
