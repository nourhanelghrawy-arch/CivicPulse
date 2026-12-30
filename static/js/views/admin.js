// Admin Operations Dashboard, Incidents Manager, Duplicates, Users/Staff, Audit Log (Agent 6)
import { api } from '../core/api.js';
import { store } from '../core/store.js';
import { icon } from '../core/icons.js';
import { categoryLabel, debounce, esc, formatDateTime, roleLabel, timeAgo } from '../core/utils.js';
import { renderHorizontalBars, renderStatusDonut, renderTrendChart } from '../components/charts.js';
import { mountMap } from '../components/map.js';
import { aiBadge, emptyState, loadingSkeleton, openModal, severityBadge, statusBadge, toast } from '../components/ui.js';

export async function renderAdminDashboard(container) {
  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1>Operations Control Center</h1>
        <p class="page-subtitle">Real-time municipal infrastructure KPIs, hotspots, SLA performance, and verification queue.</p>
      </div>
      <div class="flex wrap gap-2">
        <a href="/api/incidents/export.csv" class="btn btn-secondary btn-sm">${icon('download', 14)} Export CSV</a>
        <a href="#/admin/incidents" class="btn btn-primary btn-sm">${icon('list', 14)} All Incidents</a>
      </div>
    </div>
    <div id="adm-dash">${loadingSkeleton(8)}</div>
  `;

  try {
    const [d, openInc] = await Promise.all([
      api.get('/api/analytics/dashboard'),
      api.get('/api/incidents?scope=all&sort=priority&limit=100'),
    ]);
    const k = d.kpis;
    container.querySelector('#adm-dash').innerHTML = `
      <div class="grid grid-kpi mb-6">
        <div class="kpi-card">
          <div class="kpi-top"><span class="kpi-label">Open Incidents</span><span class="kpi-icon">${icon('alert', 17)}</span></div>
          <div class="kpi-value">${k.open_incidents}</div>
          <div class="kpi-meta">${k.critical_open} critical · ${k.sla_overdue} SLA overdue</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span class="kpi-label">Needs Dispatch</span><span class="kpi-icon warning">${icon('clock', 17)}</span></div>
          <div class="kpi-value">${k.unassigned_queue}</div>
          <div class="kpi-meta"><a href="#/admin/incidents?status=triaged">Assign crews →</a></div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span class="kpi-label">Awaiting Verification</span><span class="kpi-icon purple">${icon('camera', 17)}</span></div>
          <div class="kpi-value">${k.awaiting_verification}</div>
          <div class="kpi-meta"><a href="#/admin/incidents?status=pending_verification">Review proof →</a></div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span class="kpi-label">AI Duplicate Flags</span><span class="kpi-icon ai">${icon('copy', 17)}</span></div>
          <div class="kpi-value">${k.pending_duplicates}</div>
          <div class="kpi-meta"><a href="#/admin/duplicates">Review matches →</a></div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span class="kpi-label">Resolution Rate</span><span class="kpi-icon success">${icon('checkCircle', 17)}</span></div>
          <div class="kpi-value">${k.resolution_rate_pct}%</div>
          <div class="kpi-meta">${k.resolved_incidents} of ${k.total_incidents} · Avg ${k.avg_resolution_hours}h</div>
        </div>
      </div>

      <div class="grid grid-sidebar-right mb-6">
        <div class="card card-padded">
          <div class="flex items-center justify-between mb-3">
            <h3>14-Day Volume Trend</h3>
            <span class="text-xs muted">Reported vs. Verified Resolved</span>
          </div>
          ${renderTrendChart(d.trend_14d)}
        </div>
        <div class="card card-padded">
          <h3 class="mb-3">Status Distribution</h3>
          ${renderStatusDonut(d.by_status)}
        </div>
      </div>

      <div class="grid grid-2 mb-6">
        <div class="card card-padded">
          <h3 class="mb-3">Incidents by Category</h3>
          ${renderHorizontalBars(d.by_category, 'label', 'count', '#2563eb')}
        </div>
        <div class="card card-padded">
          <h3 class="mb-3">District Breakdown</h3>
          ${renderHorizontalBars(d.by_district, 'district', 'total', '#4f46e5')}
        </div>
      </div>

      <div class="grid grid-sidebar-right">
        <div class="card">
          <div class="card-header"><h3>Geographic Hotspot Map</h3>${aiBadge('Spatial Clustering')}</div>
          <div style="padding:10px" id="adm-map"></div>
        </div>
        <div class="card">
          <div class="card-header"><h3>Staff Workload &amp; Performance</h3><a href="#/admin/users" class="text-xs font-semibold">Manage</a></div>
          <div class="table-wrap">
            <table class="data-table">
              <thead><tr><th>Staff</th><th>Active</th><th>Verifying</th><th>Resolved</th></tr></thead>
              <tbody>
                ${d.staff_performance.map((s) => `
                  <tr>
                    <td>
                      <div class="flex items-center gap-2">
                        <span class="avatar sm staff">${esc(s.avatar_initials)}</span>
                        <div><div class="font-semibold text-xs">${esc(s.full_name)}</div><div class="text-xs muted">${esc(s.department_name || '')}</div></div>
                      </div>
                    </td>
                    <td class="tabular font-semibold">${s.active_tasks || 0}</td>
                    <td class="tabular">${s.pending_verification || 0}</td>
                    <td class="tabular font-semibold" style="color:var(--success)">${s.resolved_tasks || 0}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div class="ai-panel mt-6 flex items-center justify-between wrap gap-3">
        <div class="text-sm"><strong>AI Engine Status:</strong> ${esc(d.ai_status.active_provider)} — ${esc(d.ai_status.disclosure)}</div>
        ${aiBadge(d.ai_status.mode.replace(/_/g, ' '))}
      </div>
    `;

    mountMap(container.querySelector('#adm-map'), {
      incidents: openInc.items,
      hotspots: d.hotspots,
      heightClass: 'compact',
      centerLat: store.meta.map_center?.lat ?? 40.7145,
      centerLng: store.meta.map_center?.lng ?? -74.0055,
    });
  } catch (err) {
    container.querySelector('#adm-dash').innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
  }
}

export async function renderAdminIncidents(container, queryStr = '') {
  const initParams = new URLSearchParams(queryStr);
  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1>All Reported Incidents</h1>
        <p class="page-subtitle">Filter, triage, assign field staff, inspect AI scores, and export records.</p>
      </div>
      <div class="flex gap-2">
        <a href="/api/incidents/export.csv" id="ai-export-csv" class="btn btn-secondary btn-sm">${icon('download', 14)} Export CSV</a>
        <a href="#/report" class="btn btn-primary btn-sm">${icon('plus', 14)} New Incident</a>
      </div>
    </div>
    <div class="card card-padded mb-4">
      <div class="filter-bar">
        <input id="ai-q" class="input search-input" placeholder="Search code, title, address…" />
        <select id="ai-status" class="select">
          <option value="">All Statuses</option>
          ${['submitted', 'triaged', 'assigned', 'in_progress', 'pending_verification', 'resolved', 'duplicate', 'rejected', 'reopened']
            .map((s) => `<option value="${s}" ${initParams.get('status') === s ? 'selected' : ''}>${s.replace(/_/g, ' ')}</option>`).join('')}
        </select>
        <select id="ai-cat" class="select">
          <option value="">All Categories</option>
          ${store.meta.categories.map((c) => `<option value="${esc(c.code)}">${esc(c.label)}</option>`).join('')}
        </select>
        <select id="ai-sev" class="select">
          <option value="">All Severities</option>
          <option value="critical">Critical</option><option value="high">High</option>
          <option value="medium">Medium</option><option value="low">Low</option>
        </select>
        <select id="ai-sort" class="select">
          <option value="priority">Sort: Priority</option>
          <option value="newest">Sort: Newest</option>
          <option value="upvotes">Sort: Most Supported</option>
        </select>
      </div>
    </div>
    <div id="ai-table">${loadingSkeleton(6)}</div>
  `;

  let pageOffset = 0;
  const pageSize = 50;

  async function load() {
    const p = new URLSearchParams({ scope: 'all', limit: String(pageSize), offset: String(pageOffset), sort: container.querySelector('#ai-sort').value });
    const exportP = new URLSearchParams();
    const q = container.querySelector('#ai-q').value.trim();
    const st = container.querySelector('#ai-status').value;
    const cat = container.querySelector('#ai-cat').value;
    const sev = container.querySelector('#ai-sev').value;
    if (q) { p.set('q', q); exportP.set('q', q); }
    if (st) { p.set('status', st); exportP.set('status', st); }
    if (cat) { p.set('category', cat); exportP.set('category', cat); }
    if (sev) { p.set('severity', sev); exportP.set('severity', sev); }
    const expLink = container.querySelector('#ai-export-csv');
    if (expLink) expLink.href = `/api/incidents/export.csv${exportP.toString() ? `?${exportP.toString()}` : ''}`;

    const res = await api.get(`/api/incidents?${p.toString()}`);
    const slot = container.querySelector('#ai-table');
    if (!res.items.length) {
      slot.innerHTML = emptyState({ title: 'No matching incidents', description: 'Try broadening your filters or search query.' });
      return;
    }
    const startIdx = pageOffset + 1;
    const endIdx = Math.min(pageOffset + res.items.length, res.total);
    slot.innerHTML = `
      <div class="card">
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Code</th><th>Issue</th><th>Severity</th><th>Priority</th><th>Status</th><th>Assigned To</th><th>Created</th></tr></thead>
            <tbody>
              ${res.items.map((i) => `
                <tr class="clickable" data-go="#/incidents/${i.id}">
                  <td class="mono text-xs font-semibold">${esc(i.tracking_code)}</td>
                  <td>
                    <div class="font-semibold">${esc(i.title)} ${i.pending_duplicates > 0 ? `<span class="badge sev-medium">Dup?</span>` : ''}</div>
                    <div class="text-xs muted">${esc(categoryLabel(i.category))} · ${esc(i.district)}</div>
                  </td>
                  <td>${severityBadge(i.severity)}</td>
                  <td class="mono font-bold">${i.priority_score}</td>
                  <td>${statusBadge(i.status)}</td>
                  <td class="text-sm">${esc(i.assigned_to_name || '—')}</td>
                  <td class="text-xs muted">${timeAgo(i.created_at)}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
        <div class="flex items-center justify-between" style="padding:12px 16px;border-top:1px solid var(--border-subtle)">
          <span class="text-xs muted">Showing ${startIdx}–${endIdx} of ${res.total}</span>
          <div class="flex gap-2">
            <button type="button" class="btn btn-secondary btn-sm" id="ai-prev" ${pageOffset === 0 ? 'disabled' : ''}>Previous</button>
            <button type="button" class="btn btn-secondary btn-sm" id="ai-next" ${endIdx >= res.total ? 'disabled' : ''}>Next</button>
          </div>
        </div>
      </div>
    `;
    slot.querySelectorAll('[data-go]').forEach((row) => row.addEventListener('click', () => { window.location.hash = row.dataset.go; }));
    slot.querySelector('#ai-prev')?.addEventListener('click', () => { pageOffset = Math.max(0, pageOffset - pageSize); load(); });
    slot.querySelector('#ai-next')?.addEventListener('click', () => { pageOffset += pageSize; load(); });
  }

  container.querySelector('#ai-q').addEventListener('input', debounce(() => { pageOffset = 0; load(); }, 250));
  ['#ai-status', '#ai-cat', '#ai-sev', '#ai-sort'].forEach((sel) => container.querySelector(sel).addEventListener('change', () => { pageOffset = 0; load(); }));
  await load();
}

export async function renderAdminDuplicates(container) {
  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1>AI Duplicate Review Queue</h1>
        <p class="page-subtitle">Human-in-the-loop verification for multimodal duplicate matches detected by CivicPulse AI.</p>
      </div>
    </div>
    <div class="tabs mb-4">
      <button class="tab active" data-tab="pending">Pending Review</button>
      <button class="tab" data-tab="confirmed">Confirmed Merges</button>
      <button class="tab" data-tab="dismissed">Dismissed</button>
    </div>
    <div id="dup-body">${loadingSkeleton(4)}</div>
  `;

  async function load(status) {
    const res = await api.get(`/api/duplicates?status=${status}`);
    const slot = container.querySelector('#dup-body');
    if (!res.items.length) {
      slot.innerHTML = emptyState({
        title: `No ${status} duplicate flags`,
        description: status === 'pending' ? 'All AI duplicate matches have been reviewed.' : 'Nothing recorded in this tab yet.',
        iconName: 'copy',
      });
      return;
    }
    slot.innerHTML = `<div class="flex-col gap-4">${res.items.map((f) => `
      <div class="card card-padded">
        <div class="flex items-center justify-between wrap gap-2 mb-3">
          <div class="flex items-center gap-2">${aiBadge(`${Math.round(f.similarity_score * 100)}% Similarity`)}<span class="badge badge-neutral">${f.distance_meters}m apart</span></div>
          <span class="text-xs muted">${timeAgo(f.created_at)}</span>
        </div>
        <div class="grid grid-2 mb-3">
          <div style="border:1px solid var(--border);border-radius:8px;padding:12px">
            <div class="text-xs muted mb-1">Newer Report</div>
            <a href="#/incidents/${f.incident_id}" class="font-semibold">${esc(f.incident_code)} · ${esc(f.incident_title)}</a>
            <div class="mt-2">${statusBadge(f.incident_status)}</div>
          </div>
          <div style="border:1px solid var(--border);border-radius:8px;padding:12px">
            <div class="text-xs muted mb-1">Matched Existing Report</div>
            <a href="#/incidents/${f.candidate_incident_id}" class="font-semibold">${esc(f.candidate_code)} · ${esc(f.candidate_title)}</a>
            <div class="mt-2">${statusBadge(f.candidate_status)}</div>
          </div>
        </div>
        <div class="text-xs secondary mb-3"><strong>Explainable signals:</strong> ${esc((f.reasons || []).join(' · '))}</div>
        ${f.status === 'pending' ? `
          <div class="flex gap-2">
            <button class="btn btn-primary btn-sm" data-id="${f.id}" data-dec="confirm">${icon('check', 14)} Confirm Duplicate &amp; Link</button>
            <button class="btn btn-secondary btn-sm" data-id="${f.id}" data-dec="dismiss">Dismiss (Not Duplicate)</button>
          </div>
        ` : `<div class="text-xs font-semibold muted">Status: ${esc(f.status)}</div>`}
      </div>
    `).join('')}</div>`;
    slot.querySelectorAll('[data-dec]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        try {
          await api.post(`/api/duplicates/${btn.dataset.id}/resolve`, { decision: btn.dataset.dec });
          toast(`Duplicate match ${btn.dataset.dec}ed.`, 'success');
          load(status);
        } catch (err) { toast(err.message, 'error'); }
      });
    });
  }

  container.querySelectorAll('.tab').forEach((tab) => {
    tab.addEventListener('click', () => {
      container.querySelectorAll('.tab').forEach((t) => t.classList.remove('active'));
      tab.classList.add('active');
      load(tab.dataset.tab);
    });
  });
  await load('pending');
}

export async function renderAdminUsers(container) {
  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1>Staff &amp; User Management</h1>
        <p class="page-subtitle">Provision maintenance staff, manage departments, roles, and account access.</p>
      </div>
      <button type="button" class="btn btn-primary" id="btn-add-user">${icon('plus', 16)} Add Staff / User</button>
    </div>
    <div id="usr-body">${loadingSkeleton(6)}</div>
  `;

  const deptsRes = await api.get('/api/departments');
  const depts = deptsRes.items || [];

  async function load() {
    const res = await api.get('/api/users');
    container.querySelector('#usr-body').innerHTML = `
      <div class="card">
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>User</th><th>Role</th><th>Department / Title</th><th>Activity</th><th>Status</th><th>Action</th></tr></thead>
            <tbody>
              ${res.items.map((u) => `
                <tr>
                  <td>
                    <div class="flex items-center gap-2">
                      <span class="avatar sm ${esc(u.role)}">${esc(u.avatar_initials)}</span>
                      <div><div class="font-semibold">${esc(u.full_name)}</div><div class="text-xs muted mono">${esc(u.email)}</div></div>
                    </div>
                  </td>
                  <td><span class="badge badge-neutral">${esc(roleLabel(u.role))}</span></td>
                  <td class="text-sm">${esc(u.department_name || '—')}<div class="text-xs muted">${esc(u.job_title || '')}</div></td>
                  <td class="text-xs muted">${u.role === 'staff' ? `${u.active_tasks || 0} active tasks` : `${u.reports_count || 0} reports`}</td>
                  <td>${u.is_active ? '<span class="badge status-resolved">Active</span>' : '<span class="badge status-rejected">Inactive</span>'}</td>
                  <td>
                    <div class="flex gap-1">
                      <button class="btn btn-sm btn-secondary" data-edit-uid="${u.id}">Edit</button>
                      ${u.id !== store.user.id
                        ? `<button class="btn btn-sm btn-ghost" data-toggle-uid="${u.id}" data-active="${u.is_active ? 0 : 1}">${u.is_active ? 'Deactivate' : 'Activate'}</button>`
                        : '<span class="text-xs muted" style="align-self:center">You</span>'}
                    </div>
                  </td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;
    container.querySelectorAll('[data-edit-uid]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const target = res.items.find((x) => x.id === Number(btn.dataset.editUid));
        if (!target) return;
        openModal({
          title: `Edit ${target.full_name}`,
          bodyHtml: `
            <form id="edit-user-form" class="form-grid">
              <div id="eu-err"></div>
              <div class="field"><label class="field-label">Full Name</label><input id="eu-name" class="input" value="${esc(target.full_name)}" required /></div>
              <div class="grid grid-2">
                <div class="field"><label class="field-label">Role</label>
                  <select id="eu-role" class="select" ${target.id === store.user.id ? 'disabled' : ''}>
                    <option value="citizen" ${target.role === 'citizen' ? 'selected' : ''}>Citizen</option>
                    <option value="staff" ${target.role === 'staff' ? 'selected' : ''}>Maintenance Staff</option>
                    <option value="admin" ${target.role === 'admin' ? 'selected' : ''}>Administrator</option>
                  </select>
                </div>
                <div class="field"><label class="field-label">Department</label>
                  <select id="eu-dept" class="select"><option value="">None</option>${depts.map((d) => `<option value="${d.id}" ${target.department_id === d.id ? 'selected' : ''}>${esc(d.name)}</option>`).join('')}</select>
                </div>
              </div>
              <div class="field"><label class="field-label">Job Title</label><input id="eu-title" class="input" value="${esc(target.job_title || '')}" /></div>
              <div class="field"><label class="field-label">Phone</label><input id="eu-phone" class="input" value="${esc(target.phone || '')}" /></div>
              <button type="submit" class="btn btn-primary w-full">Save Changes</button>
            </form>
          `,
          onMount: (modal, close) => {
            modal.querySelector('#edit-user-form').addEventListener('submit', async (ev) => {
              ev.preventDefault();
              try {
                const payload = {
                  full_name: modal.querySelector('#eu-name').value.trim(),
                  department_id: modal.querySelector('#eu-dept').value || null,
                  job_title: modal.querySelector('#eu-title').value.trim(),
                  phone: modal.querySelector('#eu-phone').value.trim(),
                };
                if (target.id !== store.user.id) payload.role = modal.querySelector('#eu-role').value;
                await api.patch(`/api/users/${target.id}`, payload);
                toast('User updated.', 'success');
                close();
                load();
              } catch (err) {
                modal.querySelector('#eu-err').innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
              }
            });
          },
        });
      });
    });
    container.querySelectorAll('[data-toggle-uid]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        try {
          await api.patch(`/api/users/${btn.dataset.toggleUid}`, { is_active: btn.dataset.active === '1' });
          toast('Account status updated.', 'success');
          load();
        } catch (err) { toast(err.message, 'error'); }
      });
    });
  }

  container.querySelector('#btn-add-user').addEventListener('click', () => {
    openModal({
      title: 'Create Staff or Admin Account',
      bodyHtml: `
        <form id="new-user-form" class="form-grid">
          <div id="nu-err"></div>
          <div class="field"><label class="field-label">Full Name *</label><input id="nu-name" class="input" required /></div>
          <div class="field"><label class="field-label">Email *</label><input id="nu-email" type="email" class="input" required /></div>
          <div class="field"><label class="field-label">Temporary Password *</label><input id="nu-pw" type="password" class="input" required minlength="8" placeholder="Min 8 chars, letter + number" /></div>
          <div class="grid grid-2">
            <div class="field"><label class="field-label">Role</label>
              <select id="nu-role" class="select"><option value="staff">Maintenance Staff</option><option value="admin">Administrator</option><option value="citizen">Citizen</option></select>
            </div>
            <div class="field"><label class="field-label">Department</label>
              <select id="nu-dept" class="select"><option value="">None</option>${depts.map((d) => `<option value="${d.id}">${esc(d.name)}</option>`).join('')}</select>
            </div>
          </div>
          <div class="field"><label class="field-label">Job Title</label><input id="nu-title" class="input" placeholder="e.g., Field Technician" /></div>
          <button type="submit" class="btn btn-primary w-full">Create Account</button>
        </form>
      `,
      onMount: (modal, close) => {
        modal.querySelector('#new-user-form').addEventListener('submit', async (e) => {
          e.preventDefault();
          try {
            await api.post('/api/users', {
              full_name: modal.querySelector('#nu-name').value.trim(),
              email: modal.querySelector('#nu-email').value.trim(),
              password: modal.querySelector('#nu-pw').value,
              role: modal.querySelector('#nu-role').value,
              department_id: modal.querySelector('#nu-dept').value || null,
              job_title: modal.querySelector('#nu-title').value.trim(),
            });
            toast('Account created successfully.', 'success');
            close();
            load();
          } catch (err) {
            modal.querySelector('#nu-err').innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
          }
        });
      },
    });
  });

  await load();
}

export async function renderAuditLogs(container) {
  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1>Security Audit &amp; Notification Deliveries</h1>
        <p class="page-subtitle">Immutable trail of authentication events, operations actions, and email/SMS delivery attempts.</p>
      </div>
    </div>
    <div class="tabs mb-4">
      <button class="tab active" data-atab="audit">Audit Logs</button>
      <button class="tab" data-atab="deliveries">Notification Deliveries</button>
    </div>
    <div id="aud-body">${loadingSkeleton(6)}</div>
  `;
  let offset = 0;
  const pageSize = 50;

  async function loadAudit() {
    const res = await api.get(`/api/audit-logs?limit=${pageSize}&offset=${offset}`);
    const end = Math.min(offset + res.items.length, res.total);
    container.querySelector('#aud-body').innerHTML = `
      <div class="card">
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Timestamp</th><th>Actor</th><th>Action</th><th>Entity</th><th>IP</th></tr></thead>
            <tbody>
              ${res.items.map((l) => `
                <tr>
                  <td class="mono text-xs muted">${formatDateTime(l.created_at)}</td>
                  <td class="text-sm">${esc(l.actor_name || 'Anonymous')} ${l.actor_role ? `<span class="badge badge-neutral">${esc(l.actor_role)}</span>` : ''}</td>
                  <td class="mono text-xs font-semibold">${esc(l.action)}</td>
                  <td class="mono text-xs">${esc(l.entity_type)}#${esc(l.entity_id)}</td>
                  <td class="mono text-xs muted">${esc(l.ip_address || '—')}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
        <div class="flex items-center justify-between" style="padding:12px 16px;border-top:1px solid var(--border-subtle)">
          <span class="text-xs muted">Showing ${res.total ? offset + 1 : 0}–${end} of ${res.total}</span>
          <div class="flex gap-2">
            <button type="button" class="btn btn-secondary btn-sm" id="aud-prev" ${offset === 0 ? 'disabled' : ''}>Previous</button>
            <button type="button" class="btn btn-secondary btn-sm" id="aud-next" ${end >= res.total ? 'disabled' : ''}>Next</button>
          </div>
        </div>
      </div>
    `;
    container.querySelector('#aud-prev')?.addEventListener('click', () => { offset = Math.max(0, offset - pageSize); loadAudit(); });
    container.querySelector('#aud-next')?.addEventListener('click', () => { offset += pageSize; loadAudit(); });
  }

  async function loadDeliveries() {
    const res = await api.get('/api/notifications/deliveries?scope=all');
    const items = res.items || [];
    container.querySelector('#aud-body').innerHTML = `
      <div class="card">
        <div class="card-header">
          <h3>Multi-Channel Delivery Queue (${items.length})</h3>
          <button type="button" class="btn btn-secondary btn-sm" id="btn-retry-deliv">Retry Pending</button>
        </div>
        ${items.length ? `
          <div class="table-wrap">
            <table class="data-table">
              <thead><tr><th>Time</th><th>Channel</th><th>Recipient</th><th>Subject</th><th>Status</th><th>Attempts</th></tr></thead>
              <tbody>
                ${items.map((d) => `
                  <tr>
                    <td class="mono text-xs muted">${formatDateTime(d.created_at)}</td>
                    <td><span class="badge badge-neutral">${esc(d.channel)}</span></td>
                    <td class="mono text-xs">${esc(d.recipient)}</td>
                    <td class="text-xs">${esc(d.subject)}${d.last_error ? `<div class="muted">${esc(d.last_error)}</div>` : ''}</td>
                    <td><span class="badge ${d.status === 'sent' ? 'status-resolved' : (d.status === 'failed' ? 'status-rejected' : 'sev-medium')}">${esc(d.status)}</span></td>
                    <td class="mono text-xs">${d.attempts}/${d.max_attempts}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        ` : `<div class="card-body">${emptyState({ title: 'No external deliveries logged yet', description: 'Email and SMS delivery records appear here when triggered.' })}</div>`}
      </div>
    `;
    container.querySelector('#btn-retry-deliv')?.addEventListener('click', async () => {
      try {
        const r = await api.post('/api/notifications/deliveries/retry', {});
        toast(`Processed ${r.processed}: ${r.sent} sent, ${r.failed} failed.`, 'info');
        loadDeliveries();
      } catch (err) { toast(err.message, 'error'); }
    });
  }

  container.querySelectorAll('[data-atab]').forEach((tab) => {
    tab.addEventListener('click', () => {
      container.querySelectorAll('[data-atab]').forEach((t) => t.classList.remove('active'));
      tab.classList.add('active');
      if (tab.dataset.atab === 'deliveries') loadDeliveries(); else loadAudit();
    });
  });
  await loadAudit();
}
