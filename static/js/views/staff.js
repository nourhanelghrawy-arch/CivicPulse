// Maintenance Staff Dashboard & Assigned Task Workspace with Filtering (Agent 6)
import { api } from '../core/api.js';
import { store } from '../core/store.js';
import { icon } from '../core/icons.js';
import { categoryLabel, debounce, esc, formatDate } from '../core/utils.js';
import { mountMap } from '../components/map.js';
import { emptyState, loadingSkeleton, severityBadge, statusBadge } from '../components/ui.js';

export async function renderStaffDashboard(container) {
  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1>Maintenance Task Workspace</h1>
        <p class="page-subtitle">${esc(store.user.full_name)} · ${esc(store.user.job_title || 'Field Crew')} · ${esc(store.user.department_name || 'Operations')}</p>
      </div>
      <a href="#/map" class="btn btn-secondary">${icon('map', 16)} Full City Map</a>
    </div>
    <div id="st-kpis" class="mb-4">${loadingSkeleton(3)}</div>
    <div class="card card-padded mb-4">
      <div class="filter-bar">
        <input id="st-q" class="input search-input" placeholder="Search code, title, address…" />
        <select id="st-status" class="select">
          <option value="">All Statuses</option>
          <option value="assigned">Assigned</option>
          <option value="in_progress">In Progress</option>
          <option value="pending_verification">Awaiting Verification</option>
          <option value="reopened">Reopened</option>
          <option value="resolved">Resolved</option>
        </select>
        <select id="st-sev" class="select">
          <option value="">All Severities</option>
          <option value="critical">Critical</option>
          <option value="high">High</option>
          <option value="medium">Medium</option>
          <option value="low">Low</option>
        </select>
        <select id="st-sort" class="select">
          <option value="priority">Sort: Priority</option>
          <option value="newest">Sort: Newest</option>
        </select>
      </div>
    </div>
    <div class="grid grid-sidebar-right">
      <div id="st-table">${loadingSkeleton(5)}</div>
      <div class="card" style="padding:10px" id="st-map"></div>
    </div>
  `;

  const mapInst = mountMap(container.querySelector('#st-map'), {
    incidents: [],
    heightClass: 'compact',
    centerLat: store.meta.map_center?.lat ?? 40.7145,
    centerLng: store.meta.map_center?.lng ?? -74.0055,
  });

  async function refreshKpis() {
    const allRes = await api.get('/api/incidents?scope=assigned&sort=priority&limit=200');
    const tasks = allRes.items;
    const assigned = tasks.filter((t) => t.status === 'assigned').length;
    const inProg = tasks.filter((t) => t.status === 'in_progress').length;
    const pendingVer = tasks.filter((t) => t.status === 'pending_verification').length;
    const done = tasks.filter((t) => t.status === 'resolved').length;
    container.querySelector('#st-kpis').innerHTML = `
      <div class="grid grid-kpi">
        <div class="kpi-card">
          <div class="kpi-top"><span class="kpi-label">New Assigned</span><span class="kpi-icon">${icon('clipboard', 17)}</span></div>
          <div class="kpi-value">${assigned}</div>
          <div class="kpi-meta">Ready to start</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span class="kpi-label">In Progress</span><span class="kpi-icon warning">${icon('wrench', 17)}</span></div>
          <div class="kpi-value">${inProg}</div>
          <div class="kpi-meta">Active on site</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span class="kpi-label">Awaiting Verification</span><span class="kpi-icon purple">${icon('camera', 17)}</span></div>
          <div class="kpi-value">${pendingVer}</div>
          <div class="kpi-meta">Proof submitted</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span class="kpi-label">Completed &amp; Verified</span><span class="kpi-icon success">${icon('checkCircle', 17)}</span></div>
          <div class="kpi-value">${done}</div>
          <div class="kpi-meta">Closed by admin</div>
        </div>
      </div>
    `;
  }

  async function loadTasks() {
    try {
      const p = new URLSearchParams({
        scope: 'assigned',
        sort: container.querySelector('#st-sort').value,
        limit: '150',
      });
      const q = container.querySelector('#st-q').value.trim();
      const st = container.querySelector('#st-status').value;
      const sev = container.querySelector('#st-sev').value;
      if (q) p.set('q', q);
      if (st) p.set('status', st);
      if (sev) p.set('severity', sev);
      const res = await api.get(`/api/incidents?${p.toString()}`);
      const tasks = res.items;

      container.querySelector('#st-table').innerHTML = `
        <div class="card">
          <div class="card-header"><h3>My Assigned Tasks</h3><span class="badge badge-neutral">${tasks.length}</span></div>
          ${tasks.length ? `
            <div class="table-wrap">
              <table class="data-table">
                <thead><tr><th>Code</th><th>Task</th><th>Priority</th><th>Severity</th><th>Status</th><th>Due</th></tr></thead>
                <tbody>
                  ${tasks.map((t) => `
                    <tr class="clickable" data-go="#/incidents/${t.id}">
                      <td class="mono text-xs font-semibold">${esc(t.tracking_code)}</td>
                      <td>
                        <div class="font-semibold">${esc(t.title)}</div>
                        <div class="text-xs muted">${esc(categoryLabel(t.category))} · ${esc(t.address || t.district)}</div>
                      </td>
                      <td class="mono font-bold">${t.priority_score}</td>
                      <td>${severityBadge(t.severity)}</td>
                      <td>${statusBadge(t.status)}</td>
                      <td class="text-xs muted">${formatDate(t.due_date)}</td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          ` : `<div class="card-body">${emptyState({
            title: 'No matching tasks',
            description: 'When operations assigns matching work orders to you, they will appear here with locations and instructions.',
            iconName: 'checkCircle',
          })}</div>`}
        </div>
      `;
      container.querySelectorAll('[data-go]').forEach((row) => {
        row.addEventListener('click', () => { window.location.hash = row.dataset.go; });
      });
      mapInst.update({ incidents: tasks });
    } catch (err) {
      container.querySelector('#st-table').innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
    }
  }

  container.querySelector('#st-q').addEventListener('input', debounce(loadTasks, 250));
  ['#st-status', '#st-sev', '#st-sort'].forEach((sel) => container.querySelector(sel).addEventListener('change', loadTasks));
  await Promise.all([refreshKpis(), loadTasks()]);
}
