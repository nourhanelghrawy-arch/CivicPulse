// Shared Incident Detail View (Citizen / Staff / Admin contextual controls + Before/After Verification)
import { api } from '../core/api.js';
import { store } from '../core/store.js';
import { icon } from '../core/icons.js';
import { categoryLabel, esc, formatDateTime, roleLabel, statusLabel, timeAgo } from '../core/utils.js';
import { mountMap } from '../components/map.js';
import { aiBadge, errorState, loadingSkeleton, openLightbox, severityBadge, statusBadge, toast } from '../components/ui.js';

export async function renderIncidentDetail(container, id) {
  container.innerHTML = loadingSkeleton(8);
  let inc;
  let staffList = [];
  try {
    inc = await api.get(`/api/incidents/${id}`);
    if (store.user?.role === 'admin') {
      const s = await api.get('/api/staff');
      staffList = s.items || [];
    }
  } catch (err) {
    container.innerHTML = errorState(err.message);
    return;
  }

  const reportPhotos = (inc.photos || []).filter((p) => p.photo_type === 'report');
  const completionPhotos = (inc.photos || []).filter((p) => p.photo_type === 'completion' || p.photo_type === 'progress');
  const isAdmin = inc.can_manage;
  const canWork = inc.can_work;

  const verificationHtml = (reportPhotos.length && completionPhotos.length)
    ? `
      <div class="card card-padded mb-5">
        <div class="flex items-center justify-between mb-3">
          <h3>Before &amp; After Verification Evidence</h3>
          ${inc.status === 'resolved' ? `<span class="badge status-resolved">${icon('checkCircle', 12)} Verified</span>` : `<span class="badge status-pending_verification">Awaiting Review</span>`}
        </div>
        <div class="compare-grid">
          <div class="compare-box">
            <div class="compare-label"><span>Before (Citizen Report)</span><span class="muted">${esc(reportPhotos[0].uploaded_by_name || '')}</span></div>
            <img src="/api/photos/${esc(reportPhotos[0].storage_key)}" alt="Before repair" data-lightbox="/api/photos/${esc(reportPhotos[0].storage_key)}" data-caption="Before Repair — ${esc(inc.tracking_code)}" />
          </div>
          <div class="compare-box">
            <div class="compare-label"><span>After (Completion Evidence)</span><span class="muted">${esc(completionPhotos[completionPhotos.length - 1].uploaded_by_name || '')}</span></div>
            <img src="/api/photos/${esc(completionPhotos[completionPhotos.length - 1].storage_key)}" alt="After repair" data-lightbox="/api/photos/${esc(completionPhotos[completionPhotos.length - 1].storage_key)}" data-caption="After Repair — ${esc(inc.tracking_code)}" />
          </div>
        </div>
        ${inc.resolution_note ? `<div class="alert alert-success mt-3">${icon('checkCircle', 16)}<div><strong>Resolution note:</strong> ${esc(inc.resolution_note)}</div></div>` : ''}
      </div>
    `
    : '';

  const adminPanel = isAdmin ? `
    <div class="card card-padded mb-4">
      <h3 class="mb-3">Operations Dispatch &amp; Verification</h3>
      ${inc.status === 'pending_verification' ? `
        <div class="alert alert-info mb-4">
          ${icon('checkCircle', 18)}
          <div style="flex:1">
            <strong>Completion evidence submitted!</strong> Review the before/after photos and approve or request rework.
            <div class="mt-2 field">
              <input id="ver-note" class="input" placeholder="Optional verification note…" />
            </div>
            <div class="flex gap-2 mt-2">
              <button type="button" class="btn btn-success btn-sm" id="btn-verify-approve">${icon('check', 14)} Verify &amp; Close</button>
              <button type="button" class="btn btn-danger btn-sm" id="btn-verify-rework">Request Rework</button>
            </div>
          </div>
        </div>
      ` : ''}
      <form id="assign-form" class="form-grid">
        <div class="field">
          <label class="field-label" for="asg-staff">Assign Maintenance Staff</label>
          <select id="asg-staff" class="select" required>
            <option value="">Select staff member…</option>
            ${staffList.filter((s) => s.is_active).map((s) => `
              <option value="${s.id}" ${inc.assigned_to_id === s.id ? 'selected' : ''}>
                ${esc(s.full_name)} — ${esc(s.department_name || 'General')} (${s.active_tasks || 0} active)
              </option>
            `).join('')}
          </select>
        </div>
        <div class="grid grid-2">
          <div class="field">
            <label class="field-label" for="asg-sev">Severity</label>
            <select id="asg-sev" class="select">
              ${['low', 'medium', 'high', 'critical'].map((sv) => `<option value="${sv}" ${inc.severity === sv ? 'selected' : ''}>${sv.toUpperCase()}</option>`).join('')}
            </select>
          </div>
          <div class="field">
            <label class="field-label" for="asg-prio">Priority (1–100)</label>
            <input id="asg-prio" type="number" min="1" max="100" class="input mono" value="${inc.priority_score}" />
          </div>
        </div>
        <div class="field">
          <label class="field-label" for="asg-note">Dispatch Note</label>
          <input id="asg-note" class="input" placeholder="Instructions for field crew…" />
        </div>
        <div class="flex wrap gap-2">
          <button type="submit" class="btn btn-primary btn-sm">Assign / Update Task</button>
          <button type="button" class="btn btn-secondary btn-sm" id="btn-toggle-vis">${inc.is_public ? 'Make Private' : 'Make Public'}</button>
          ${inc.status === 'resolved' ? `<button type="button" class="btn btn-secondary btn-sm" id="btn-reopen">Reopen Incident</button>` : ''}
          ${inc.status !== 'resolved' && inc.status !== 'rejected' ? `<button type="button" class="btn btn-ghost btn-sm" id="btn-reject" style="color:var(--danger)">Reject</button>` : ''}
        </div>
      </form>
    </div>
  ` : '';

  const staffPanel = (canWork && !isAdmin) ? `
    <div class="card card-padded mb-4">
      <h3 class="mb-3">${icon('wrench', 16)} Field Maintenance Actions</h3>
      <div class="flex-col gap-3">
        ${inc.status === 'assigned' ? `
          <button type="button" class="btn btn-primary w-full" id="btn-start-work">Start Work (Mark In Progress)</button>
        ` : ''}
        ${['assigned', 'in_progress', 'reopened'].includes(inc.status) ? `
          <form id="complete-form" class="form-grid">
            <div class="field">
              <label class="field-label" for="comp-photo">Upload Completion Photo</label>
              <input id="comp-photo" type="file" accept="image/jpeg,image/png,image/webp,image/gif" class="input" />
            </div>
            <div class="field">
              <label class="field-label" for="comp-note">Work Summary / Resolution Note</label>
              <textarea id="comp-note" class="textarea" placeholder="Describe the repair completed and materials used…"></textarea>
            </div>
            <button type="submit" class="btn btn-success w-full">${icon('checkCircle', 16)} Submit Completion for Verification</button>
          </form>
        ` : `<div class="alert alert-info">Current task status: <strong>${esc(statusLabel(inc.status))}</strong></div>`}
      </div>
    </div>
  ` : '';

  const dupFlagsHtml = (isAdmin && (inc.duplicate_flags || []).length) ? `
    <div class="card card-padded mb-4">
      <h3 class="mb-2">AI Duplicate Flags</h3>
      <div class="flex-col gap-2">
        ${inc.duplicate_flags.map((df) => `
          <div class="dup-card text-xs">
            <div class="flex justify-between gap-2 font-semibold">
              <a href="#/incidents/${df.candidate_incident_id}">${esc(df.candidate_tracking_code)} · ${esc(df.candidate_title)}</a>
              <span class="mono">${Math.round(df.similarity_score * 100)}%</span>
            </div>
            <div class="muted mt-1">${esc(df.reasons.join(' · '))}</div>
            ${df.status === 'pending' ? `
              <div class="flex gap-2 mt-2">
                <button class="btn btn-sm btn-secondary" data-dup-id="${df.id}" data-dup-dec="confirm">Confirm Duplicate</button>
                <button class="btn btn-sm btn-ghost" data-dup-id="${df.id}" data-dup-dec="dismiss">Dismiss</button>
              </div>
            ` : `<div class="mt-1 font-semibold">Reviewed: ${esc(df.status)}</div>`}
          </div>
        `).join('')}
      </div>
    </div>
  ` : '';

  container.innerHTML = `
    <div class="page-header">
      <div>
        <div class="flex items-center gap-2 mb-2 flex-wrap">
          <button type="button" class="btn btn-ghost btn-sm" id="back-btn">${icon('arrowLeft', 14)} Back</button>
          <span class="mono font-bold text-sm muted">${esc(inc.tracking_code)}</span>
          ${statusBadge(inc.status)}
          ${severityBadge(inc.severity)}
          <span class="badge badge-neutral">Priority ${inc.priority_score}</span>
        </div>
        <h1>${esc(inc.title)}</h1>
        <p class="page-subtitle">${esc(categoryLabel(inc.category))} · ${esc(inc.address || inc.district)} · Reported ${timeAgo(inc.created_at)}</p>
      </div>
      <div class="flex items-center gap-2">
        ${store.user ? `
          <button type="button" class="btn ${inc.user_has_upvoted ? 'btn-primary' : 'btn-secondary'} btn-sm" id="upvote-btn">
            ${icon('thumbUp', 14)} <span id="upvote-cnt">${inc.upvote_count}</span>
          </button>
        ` : `<span class="badge badge-neutral">${icon('thumbUp', 12)} ${inc.upvote_count}</span>`}
      </div>
    </div>

    ${verificationHtml}

    <div class="grid grid-sidebar-right">
      <div class="flex-col gap-5">
        <div class="card card-padded">
          <h3 class="mb-2">Description</h3>
          <p class="secondary" style="white-space:pre-wrap;line-height:1.65">${esc(inc.description)}</p>
          <div class="grid grid-3 mt-4" style="border-top:1px solid var(--border-subtle);padding-top:14px">
            <div><div class="text-xs muted">District</div><div class="font-semibold text-sm">${esc(inc.district)}</div></div>
            <div><div class="text-xs muted">Department</div><div class="font-semibold text-sm">${esc(inc.department_name || 'Public Works')}</div></div>
            <div><div class="text-xs muted">Assigned Staff</div><div class="font-semibold text-sm">${esc(inc.assigned_to_name || 'Unassigned')}</div></div>
            <div><div class="text-xs muted">Coordinates</div><div class="mono text-xs">${inc.latitude}, ${inc.longitude}</div></div>
            <div><div class="text-xs muted">Reported By</div><div class="font-semibold text-sm">${esc(inc.reporter_name || 'Resident')}</div></div>
            <div><div class="text-xs muted">SLA Due</div><div class="text-sm">${formatDateTime(inc.due_date)}</div></div>
          </div>
        </div>

        ${inc.photos.length ? `
          <div class="card card-padded">
            <h3 class="mb-3">Attached Photographs (${inc.photos.length})</h3>
            <div class="photo-grid">
              ${inc.photos.map((p) => `
                <div class="photo-card">
                  <img src="/api/photos/${esc(p.storage_key)}" alt="${esc(p.original_name)}" data-lightbox="/api/photos/${esc(p.storage_key)}" data-caption="${esc(p.photo_type.toUpperCase())} — ${esc(p.original_name)}" />
                  <div class="photo-card-meta">
                    <span class="font-semibold">${esc(p.photo_type)}</span>
                    <span>${Math.round(p.size_bytes / 1024)} KB</span>
                  </div>
                </div>
              `).join('')}
            </div>
          </div>
        ` : ''}

        <div class="card card-padded">
          <h3 class="mb-3">Updates &amp; Comments</h3>
          <div class="flex-col gap-3 mb-4" id="comments-list">
            ${(inc.comments || []).length ? inc.comments.map((c) => `
              <div style="border:1px solid ${c.is_internal ? 'var(--warning-border)' : 'var(--border-subtle)'};background:${c.is_internal ? 'var(--warning-soft)' : 'var(--bg-hover)'};border-radius:10px;padding:11px 13px">
                <div class="flex items-center justify-between gap-2 mb-1">
                  <div class="flex items-center gap-2">
                    <span class="avatar sm ${esc(c.author_role)}">${esc(c.avatar_initials || 'CP')}</span>
                    <span class="font-semibold text-xs">${esc(c.author_name)}</span>
                    <span class="badge badge-neutral">${esc(roleLabel(c.author_role))}</span>
                    ${c.is_internal ? `<span class="badge sev-medium">Internal Note</span>` : ''}
                  </div>
                  <span class="text-xs muted">${timeAgo(c.created_at)}</span>
                </div>
                <div class="text-sm secondary">${esc(c.body)}</div>
              </div>
            `).join('') : '<div class="muted text-sm">No updates posted yet.</div>'}
          </div>
          ${store.user ? `
            <form id="comment-form" class="form-grid">
              <textarea id="comment-body" class="textarea" style="min-height:74px" placeholder="Write a status update or question…" required></textarea>
              <div class="flex items-center justify-between wrap gap-2">
                ${(store.user.role === 'staff' || store.user.role === 'admin')
                  ? `<label class="flex items-center gap-2 text-xs font-semibold"><input type="checkbox" id="comment-internal" /> Internal staff note (hidden from citizen)</label>`
                  : '<span></span>'}
                <button type="submit" class="btn btn-primary btn-sm">Post Update</button>
              </div>
            </form>
          ` : '<div class="text-xs muted"><a href="#/login">Sign in</a> to comment on this report.</div>'}
        </div>

        <div class="card card-padded">
          <h3 class="mb-4">Status Audit Timeline</h3>
          <div class="timeline">
            ${(inc.history || []).map((h) => `
              <div class="timeline-item">
                <div class="timeline-dot ${h.to_status === 'resolved' ? 'resolved' : (h.to_status === 'pending_verification' ? 'warning' : '')}"></div>
                <div>
                  <div class="text-sm font-semibold">${esc(statusLabel(h.to_status))} <span class="muted text-xs font-normal">· ${formatDateTime(h.created_at)}</span></div>
                  <div class="text-xs secondary">${esc(h.note)}</div>
                  <div class="text-xs muted mt-1">${esc(h.changed_by_name || 'System')} ${h.changed_by_role ? `(${esc(roleLabel(h.changed_by_role))})` : ''}</div>
                </div>
              </div>
            `).join('')}
          </div>
        </div>
      </div>

      <div>
        ${adminPanel}
        ${staffPanel}
        ${dupFlagsHtml}

        <div class="ai-panel mb-4">
          <div class="flex items-center justify-between gap-2 mb-2">
            <span class="font-bold text-sm" style="color:var(--ai)">${icon('sparkle', 15)} AI Intelligence</span>
            ${aiBadge(inc.ai_provider || 'local-xai')}
          </div>
          <div class="flex items-center justify-between text-xs mb-1">
            <span class="muted">Confidence</span>
            <strong class="mono">${Math.round((inc.ai_confidence || 0) * 100)}%</strong>
          </div>
          <div class="meter mb-3"><div class="meter-fill ai" style="width:${Math.round((inc.ai_confidence || 0) * 100)}%"></div></div>
          <div class="flex items-center justify-between text-xs mb-2">
            <span class="muted">Urgency Score</span>
            <strong class="mono">${inc.urgency_score} / 100</strong>
          </div>
          <ul class="text-xs secondary" style="padding-left:16px;margin:0">
            ${(inc.ai_explanation || []).map((e) => `<li style="margin-bottom:4px">${esc(e)}</li>`).join('')}
          </ul>
          ${isAdmin ? `<button type="button" class="btn btn-secondary btn-sm w-full mt-3" id="btn-reanalyze">${icon('sparkle', 13)} Re-run AI Analysis</button>` : ''}
        </div>

        <div class="card" style="padding:10px" id="detail-map"></div>
      </div>
    </div>
  `;

  container.querySelector('#back-btn').addEventListener('click', () => history.back());
  container.querySelectorAll('[data-lightbox]').forEach((img) => {
    img.addEventListener('click', () => openLightbox(img.dataset.lightbox, img.dataset.caption));
  });

  mountMap(container.querySelector('#detail-map'), {
    incidents: [inc],
    centerLat: inc.latitude,
    centerLng: inc.longitude,
    zoom: 15,
    heightClass: 'compact',
  });

  const uvBtn = container.querySelector('#upvote-btn');
  if (uvBtn) {
    uvBtn.addEventListener('click', async () => {
      const r = await api.post(`/api/incidents/${id}/upvote`);
      container.querySelector('#upvote-cnt').textContent = r.upvote_count;
      uvBtn.className = `btn ${r.upvoted ? 'btn-primary' : 'btn-secondary'} btn-sm`;
    });
  }

  const cForm = container.querySelector('#comment-form');
  if (cForm) {
    cForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        await api.post(`/api/incidents/${id}/comments`, {
          body: container.querySelector('#comment-body').value.trim(),
          is_internal: Boolean(container.querySelector('#comment-internal')?.checked),
        });
        toast('Update posted.', 'success');
        renderIncidentDetail(container, id);
      } catch (err) { toast(err.message, 'error'); }
    });
  }

  const asgForm = container.querySelector('#assign-form');
  if (asgForm) {
    asgForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        await api.post(`/api/incidents/${id}/assign`, {
          assigned_to_id: Number(container.querySelector('#asg-staff').value),
          severity: container.querySelector('#asg-sev').value,
          priority_score: Number(container.querySelector('#asg-prio').value),
          note: container.querySelector('#asg-note').value.trim(),
        });
        toast('Task assigned & notifications sent.', 'success');
        renderIncidentDetail(container, id);
      } catch (err) { toast(err.message, 'error'); }
    });
  }

  const approveBtn = container.querySelector('#btn-verify-approve');
  if (approveBtn) {
    approveBtn.addEventListener('click', async () => {
      try {
        await api.post(`/api/incidents/${id}/verify`, { decision: 'approve', note: container.querySelector('#ver-note').value.trim() });
        toast('Incident verified & closed!', 'success');
        renderIncidentDetail(container, id);
      } catch (err) { toast(err.message, 'error'); }
    });
  }
  const reworkBtn = container.querySelector('#btn-verify-rework');
  if (reworkBtn) {
    reworkBtn.addEventListener('click', async () => {
      try {
        await api.post(`/api/incidents/${id}/verify`, { decision: 'rework', note: container.querySelector('#ver-note').value.trim() });
        toast('Rework requested.', 'warning');
        renderIncidentDetail(container, id);
      } catch (err) { toast(err.message, 'error'); }
    });
  }
  const visBtn = container.querySelector('#btn-toggle-vis');
  if (visBtn) {
    visBtn.addEventListener('click', async () => {
      try {
        await api.patch(`/api/incidents/${id}`, { is_public: !inc.is_public });
        toast(`Incident marked ${inc.is_public ? 'private' : 'public'}.`, 'info');
        renderIncidentDetail(container, id);
      } catch (err) { toast(err.message, 'error'); }
    });
  }
  const reopenBtn = container.querySelector('#btn-reopen');
  if (reopenBtn) {
    reopenBtn.addEventListener('click', async () => {
      try {
        await api.post(`/api/incidents/${id}/transition`, { status: 'reopened', note: 'Reopened by administrator.' });
        toast('Incident reopened.', 'info');
        renderIncidentDetail(container, id);
      } catch (err) { toast(err.message, 'error'); }
    });
  }
  const rejectBtn = container.querySelector('#btn-reject');
  if (rejectBtn) {
    rejectBtn.addEventListener('click', async () => {
      try {
        await api.post(`/api/incidents/${id}/transition`, { status: 'rejected', note: 'Rejected by administrator.' });
        toast('Incident marked rejected.', 'info');
        renderIncidentDetail(container, id);
      } catch (err) { toast(err.message, 'error'); }
    });
  }
  const reanBtn = container.querySelector('#btn-reanalyze');
  if (reanBtn) {
    reanBtn.addEventListener('click', async () => {
      try {
        await api.post(`/api/ai/reanalyze/${id}`);
        toast('AI analysis refreshed.', 'success');
        renderIncidentDetail(container, id);
      } catch (err) { toast(err.message, 'error'); }
    });
  }

  container.querySelectorAll('[data-dup-id]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      try {
        await api.post(`/api/duplicates/${btn.dataset.dupId}/resolve`, { decision: btn.dataset.dupDec });
        toast(`Duplicate flag ${btn.dataset.dupDec}ed.`, 'success');
        renderIncidentDetail(container, id);
      } catch (err) { toast(err.message, 'error'); }
    });
  });

  const startBtn = container.querySelector('#btn-start-work');
  if (startBtn) {
    startBtn.addEventListener('click', async () => {
      try {
        await api.post(`/api/incidents/${id}/transition`, { status: 'in_progress', note: 'Crew arrived on site and started work.' });
        toast('Task marked In Progress.', 'success');
        renderIncidentDetail(container, id);
      } catch (err) { toast(err.message, 'error'); }
    });
  }

  const compForm = container.querySelector('#complete-form');
  if (compForm) {
    compForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        const fileIn = container.querySelector('#comp-photo');
        if (fileIn.files && fileIn.files[0]) {
          const fd = new FormData();
          fd.append('photo_type', 'completion');
          fd.append('photo', fileIn.files[0]);
          await api.postForm(`/api/incidents/${id}/photos`, fd);
        }
        await api.post(`/api/incidents/${id}/transition`, {
          status: 'pending_verification',
          note: container.querySelector('#comp-note').value.trim() || 'Repair completed and submitted for admin verification.',
        });
        toast('Completion evidence submitted for verification!', 'success');
        renderIncidentDetail(container, id);
      } catch (err) { toast(err.message, 'error'); }
    });
  }
}
