// Citizen Dashboard, Report Submission Wizard (with Live AI Preview), and My Reports (Agent 6)
import { api } from '../core/api.js';
import { store } from '../core/store.js';
import { icon } from '../core/icons.js';
import { categoryLabel, debounce, esc, formatDate, timeAgo } from '../core/utils.js';
import { mountMap } from '../components/map.js';
import { aiBadge, emptyState, loadingSkeleton, severityBadge, statusBadge, toast } from '../components/ui.js';

export async function renderCitizenDashboard(container) {
  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1>Welcome, ${esc(store.user.full_name.split(' ')[0])}</h1>
        <p class="page-subtitle">Track your submitted infrastructure reports and stay updated on neighborhood repairs.</p>
      </div>
      <div class="flex gap-2">
        <a href="#/map" class="btn btn-secondary">${icon('map', 16)} Nearby Map</a>
        <a href="#/report" class="btn btn-primary">${icon('plus', 16)} New Report</a>
      </div>
    </div>
    <div id="cit-body">${loadingSkeleton(6)}</div>
  `;

  try {
    const [mine, pub] = await Promise.all([
      api.get('/api/incidents?scope=mine&sort=newest&limit=50'),
      api.get('/api/incidents?scope=public&sort=newest&limit=30'),
    ]);
    const items = mine.items;
    const active = items.filter((i) => !['resolved', 'duplicate', 'rejected'].includes(i.status)).length;
    const resolved = items.filter((i) => i.status === 'resolved').length;
    const pending = items.filter((i) => ['submitted', 'triaged'].includes(i.status)).length;

    container.querySelector('#cit-body').innerHTML = `
      <div class="grid grid-kpi mb-6">
        <div class="kpi-card">
          <div class="kpi-top"><span class="kpi-label">My Reports</span><span class="kpi-icon">${icon('list', 17)}</span></div>
          <div class="kpi-value">${items.length}</div>
          <div class="kpi-meta">Total submitted</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span class="kpi-label">Active Repairs</span><span class="kpi-icon warning">${icon('clock', 17)}</span></div>
          <div class="kpi-value">${active}</div>
          <div class="kpi-meta">In progress or queued</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span class="kpi-label">Awaiting Dispatch</span><span class="kpi-icon ai">${icon('sparkle', 17)}</span></div>
          <div class="kpi-value">${pending}</div>
          <div class="kpi-meta">Triaged for assignment</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top"><span class="kpi-label">Verified Resolved</span><span class="kpi-icon success">${icon('checkCircle', 17)}</span></div>
          <div class="kpi-value">${resolved}</div>
          <div class="kpi-meta">Closed with proof</div>
        </div>
      </div>

      <div class="grid grid-sidebar-right">
        <div class="card">
          <div class="card-header">
            <h3>My Recent Reports</h3>
            <a href="#/my-reports" class="text-xs font-semibold">View all</a>
          </div>
          ${items.length ? `
            <div class="table-wrap">
              <table class="data-table">
                <thead><tr><th>Code</th><th>Issue</th><th>Severity</th><th>Status</th><th>Updated</th></tr></thead>
                <tbody>
                  ${items.slice(0, 6).map((i) => `
                    <tr class="clickable" data-go="#/incidents/${i.id}">
                      <td class="mono text-xs font-semibold">${esc(i.tracking_code)}</td>
                      <td>
                        <div class="font-semibold">${esc(i.title)}</div>
                        <div class="text-xs muted">${esc(categoryLabel(i.category))} · ${esc(i.district)}</div>
                      </td>
                      <td>${severityBadge(i.severity)}</td>
                      <td>${statusBadge(i.status)}</td>
                      <td class="text-xs muted">${timeAgo(i.updated_at)}</td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          ` : `<div class="card-body">${emptyState({
            title: 'No reports yet',
            description: 'Spot a pothole, broken streetlight, or water leak? Submit your first report in under a minute.',
            iconName: 'camera',
            actionHtml: `<a href="#/report" class="btn btn-primary btn-sm">${icon('plus', 14)} Report an Issue</a>`,
          })}</div>`}
        </div>

        <div class="card" style="padding:10px" id="cit-map"></div>
      </div>
    `;

    container.querySelectorAll('[data-go]').forEach((row) => {
      row.addEventListener('click', () => { window.location.hash = row.dataset.go; });
    });
    mountMap(container.querySelector('#cit-map'), {
      incidents: pub.items,
      heightClass: 'compact',
      centerLat: store.meta.map_center?.lat ?? 40.7145,
      centerLng: store.meta.map_center?.lng ?? -74.0055,
    });
  } catch (err) {
    container.querySelector('#cit-body').innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
  }
}

export async function renderMyReports(container) {
  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1>My Submitted Reports</h1>
        <p class="page-subtitle">Follow every status change, crew note, and verification photo.</p>
      </div>
      <a href="#/report" class="btn btn-primary">${icon('plus', 16)} Report an Issue</a>
    </div>
    <div id="mr-body">${loadingSkeleton(5)}</div>
  `;
  const data = await api.get('/api/incidents?scope=mine&sort=newest&limit=100');
  const body = container.querySelector('#mr-body');
  if (!data.items.length) {
    body.innerHTML = emptyState({
      title: 'You have not submitted any reports yet',
      description: 'Create your first civic infrastructure report with photo evidence and GPS pin.',
      iconName: 'mapPin',
      actionHtml: `<a href="#/report" class="btn btn-primary">${icon('plus', 16)} Submit a Report</a>`,
    });
    return;
  }
  body.innerHTML = `
    <div class="card">
      <div class="table-wrap">
        <table class="data-table">
          <thead><tr><th>Tracking Code</th><th>Issue</th><th>Category</th><th>Severity</th><th>Status</th><th>Submitted</th></tr></thead>
          <tbody>
            ${data.items.map((i) => `
              <tr class="clickable" data-go="#/incidents/${i.id}">
                <td class="mono font-semibold text-xs">${esc(i.tracking_code)}</td>
                <td>
                  <div class="font-semibold">${esc(i.title)}</div>
                  <div class="text-xs muted">${esc(i.address || i.district)}</div>
                </td>
                <td class="text-sm">${esc(categoryLabel(i.category))}</td>
                <td>${severityBadge(i.severity)}</td>
                <td>${statusBadge(i.status)}</td>
                <td class="text-xs muted">${formatDate(i.created_at)}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    </div>
  `;
  body.querySelectorAll('[data-go]').forEach((row) => {
    row.addEventListener('click', () => { window.location.hash = row.dataset.go; });
  });
}

export async function renderReportForm(container) {
  const defaultLat = Number((store.meta.map_center?.lat ?? 40.7145).toFixed(5));
  const defaultLng = Number((store.meta.map_center?.lng ?? -74.0055).toFixed(5));
  let selectedFile = null;

  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1>Report Infrastructure Issue</h1>
        <p class="page-subtitle">Pin the exact location, attach a photograph, and let CivicPulse AI assist with triage and duplicate checks.</p>
      </div>
      <a href="#/dashboard" class="btn btn-secondary">${icon('arrowLeft', 15)} Back</a>
    </div>

    <div class="grid grid-sidebar-right">
      <form id="report-form" class="card card-padded form-grid" novalidate>
        <div id="rf-err"></div>
        <div class="field">
          <label class="field-label" for="rf-title">Issue Title *</label>
          <input id="rf-title" class="input" required maxlength="160" placeholder="e.g., Deep pothole damaging tires at Market & 5th" />
        </div>
        <div class="grid grid-2">
          <div class="field">
            <label class="field-label" for="rf-cat">Category <span class="muted text-xs">(auto-detect supported)</span></label>
            <select id="rf-cat" class="select">
              <option value="auto">✨ Auto-detect with AI</option>
              ${store.meta.categories.map((c) => `<option value="${esc(c.code)}">${esc(c.label)}</option>`).join('')}
            </select>
          </div>
          <div class="field">
            <label class="field-label" for="rf-district">District</label>
            <select id="rf-district" class="select">
              ${store.meta.districts.map((d) => `<option value="${esc(d)}">${esc(d)}</option>`).join('')}
            </select>
          </div>
        </div>
        <div class="field">
          <label class="field-label" for="rf-desc">Description *</label>
          <textarea id="rf-desc" class="textarea" required maxlength="4000" placeholder="Describe the hazard, size, impact on safety, and nearby landmarks…"></textarea>
        </div>
        <div class="field">
          <label class="field-label" for="rf-address">Street Address / Landmark</label>
          <input id="rf-address" class="input" maxlength="220" placeholder="e.g., 142 Market St near crosswalk" />
        </div>
        <div class="grid grid-2">
          <div class="field">
            <label class="field-label" for="rf-lat">Latitude *</label>
            <input id="rf-lat" type="number" step="any" class="input mono" value="${defaultLat}" required />
          </div>
          <div class="field">
            <label class="field-label" for="rf-lng">Longitude *</label>
            <input id="rf-lng" type="number" step="any" class="input mono" value="${defaultLng}" required />
          </div>
        </div>
        <div class="field">
          <div class="field-label">
            <span>Map Pin Location</span>
            <button type="button" class="btn btn-ghost btn-sm" id="rf-geo">${icon('locate', 14)} Use My GPS</button>
          </div>
          <div id="rf-map"></div>
          <span class="field-hint">Click anywhere on the map to move the incident pin.</span>
        </div>
        <div class="field">
          <label class="field-label" for="rf-photo">Photograph Evidence (JPEG, PNG, WebP, GIF · max 8 MB)</label>
          <div class="dropzone" id="rf-drop">
            <input type="file" id="rf-photo" accept="image/jpeg,image/png,image/webp,image/gif" class="sr-only" />
            <div id="rf-drop-content" class="flex-col items-center gap-2">
              ${icon('camera', 26)}
              <div class="font-semibold text-sm">Click to upload or drag a photo here</div>
              <div class="text-xs muted">Validates real image magic bytes for security</div>
            </div>
          </div>
        </div>
        <div class="flex items-center justify-end gap-3 pt-2">
          <button type="button" class="btn btn-ai" id="rf-ai-btn">${icon('sparkle', 16)} Run AI Preview</button>
          <button type="submit" class="btn btn-primary btn-lg" id="rf-submit">Submit Report</button>
        </div>
      </form>

      <div class="flex-col gap-4">
        <div class="ai-panel">
          <div class="flex items-center justify-between gap-2 mb-3">
            <div class="flex items-center gap-2 font-bold" style="color:var(--ai)">${icon('sparkle', 18)} AI Triage Assistant</div>
            ${aiBadge(store.meta.ai_status?.active_provider || 'local-xai')}
          </div>
          <div id="rf-ai-out" class="text-sm secondary">
            Start typing a title and description, or click <strong>Run AI Preview</strong>, to see auto-categorization, severity score, and nearby duplicate detection before submitting.
          </div>
        </div>

        <div class="card card-padded">
          <h4 class="mb-2">What happens next?</h4>
          <ol class="text-xs secondary flex-col gap-2" style="padding-left:18px;margin:0">
            <li>CivicPulse assigns a unique tracking code (e.g., <span class="mono">CP-2026-0015</span>).</li>
            <li>Explainable AI estimates severity and checks nearby open reports for duplicates.</li>
            <li>Operations dispatches the right municipal crew with an SLA due date.</li>
            <li>Crews upload completion photos; admins verify before closing.</li>
          </ol>
        </div>
      </div>
    </div>
  `;

  const latEl = container.querySelector('#rf-lat');
  const lngEl = container.querySelector('#rf-lng');
  const mapInst = mountMap(container.querySelector('#rf-map'), {
    picker: true,
    picked: { lat: defaultLat, lng: defaultLng },
    centerLat: defaultLat,
    centerLng: defaultLng,
    heightClass: 'compact',
    onPick: (lat, lng) => {
      latEl.value = lat;
      lngEl.value = lng;
      runPreview();
    },
  });

  // Load existing nearby pins onto picker map
  api.get('/api/incidents?scope=public&limit=50').then((d) => mapInst.update({ incidents: d.items })).catch(() => {});

  const syncPin = () => {
    const la = Number(latEl.value);
    const ln = Number(lngEl.value);
    if (!Number.isNaN(la) && !Number.isNaN(ln)) {
      mapInst.update({ picked: { lat: la, lng: ln }, centerLat: la, centerLng: ln });
    }
  };
  latEl.addEventListener('change', syncPin);
  lngEl.addEventListener('change', syncPin);

  container.querySelector('#rf-geo').addEventListener('click', () => {
    if (!navigator.geolocation) {
      toast('Geolocation is not available in this browser.', 'warning');
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        latEl.value = pos.coords.latitude.toFixed(6);
        lngEl.value = pos.coords.longitude.toFixed(6);
        syncPin();
        toast('GPS coordinates captured.', 'success');
      },
      () => toast('Could not retrieve GPS location. Click the map instead.', 'warning'),
    );
  });

  // Photo dropzone
  const drop = container.querySelector('#rf-drop');
  const fileIn = container.querySelector('#rf-photo');
  const dropContent = container.querySelector('#rf-drop-content');
  const showFile = (file) => {
    selectedFile = file;
    const url = URL.createObjectURL(file);
    dropContent.innerHTML = `
      <img src="${url}" alt="Selected preview" style="max-height:170px;border-radius:8px;object-fit:cover"/>
      <div class="text-xs font-semibold">${esc(file.name)} (${Math.round(file.size / 1024)} KB)</div>
      <span class="text-xs muted">Click to replace · EXIF GPS stripped on upload</span>
    `;
    runPreview();
  };
  drop.addEventListener('click', () => fileIn.click());
  fileIn.addEventListener('change', () => { if (fileIn.files[0]) showFile(fileIn.files[0]); });
  drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('dragover'); });
  drop.addEventListener('dragleave', () => drop.classList.remove('dragover'));
  drop.addEventListener('drop', (e) => {
    e.preventDefault(); drop.classList.remove('dragover');
    if (e.dataTransfer.files[0]) showFile(e.dataTransfer.files[0]);
  });

  // Live AI preview
  async function runPreview() {
    const title = container.querySelector('#rf-title').value.trim();
    const desc = container.querySelector('#rf-desc').value.trim();
    if (title.length < 3 && desc.length < 6) return;
    const out = container.querySelector('#rf-ai-out');
    out.innerHTML = `<div class="muted text-xs">Analyzing ${selectedFile ? 'photo + text' : 'text'} & checking nearby duplicates…</div>`;
    try {
      let res;
      if (selectedFile) {
        const fd = new FormData();
        fd.append('title', title);
        fd.append('description', desc);
        fd.append('latitude', latEl.value);
        fd.append('longitude', lngEl.value);
        fd.append('district', container.querySelector('#rf-district').value);
        const catVal = container.querySelector('#rf-cat').value;
        if (catVal && catVal !== 'auto') fd.append('category', catVal);
        fd.append('photo', selectedFile);
        res = await api.postForm('/api/ai/preview', fd);
      } else {
        res = await api.post('/api/ai/preview', {
          title,
          description: desc,
          latitude: Number(latEl.value),
          longitude: Number(lngEl.value),
          district: container.querySelector('#rf-district').value,
          category: container.querySelector('#rf-cat').value === 'auto' ? null : container.querySelector('#rf-cat').value,
        });
      }
      const dupHtml = (res.duplicate_candidates || []).length
        ? `<div class="mt-3 flex-col gap-2">
             <div class="text-xs font-bold" style="color:var(--warning)">⚠ ${res.duplicate_candidates.length} possible duplicate(s) nearby:</div>
             ${res.duplicate_candidates.map((d) => `
               <div class="dup-card text-xs">
                 <div class="flex justify-between gap-2 font-semibold">
                   <span>${esc(d.tracking_code)} · ${esc(d.title)}</span>
                   <span>${Math.round(d.similarity_score * 100)}%</span>
                 </div>
                 <div class="muted mt-1">${esc(d.reasons.join(' · '))}</div>
                 <a href="#/incidents/${d.candidate_incident_id}" class="font-semibold">View existing report →</a>
               </div>
             `).join('')}
           </div>`
        : `<div class="text-xs mt-3" style="color:var(--success)">✓ No nearby duplicate reports detected.</div>`;

      out.innerHTML = `
        <div class="flex-col gap-2">
          <div class="flex items-center justify-between"><span class="muted text-xs">Active Provider</span>${aiBadge(res.provider || 'local-xai')}</div>
          <div class="flex items-center justify-between"><span class="muted text-xs">Mode</span><span class="text-xs font-semibold">${res.external ? 'External AI' : (res.fallback_used ? 'Local Fallback (after error)' : 'Local XAI Fallback')}</span></div>
          <div class="flex items-center justify-between"><span class="muted text-xs">Suggested Category</span><strong class="text-xs">${esc(res.suggested_category_label)}</strong></div>
          <div class="flex items-center justify-between"><span class="muted text-xs">Suggested Severity</span>${severityBadge(res.suggested_severity)}</div>
          <div class="flex items-center justify-between"><span class="muted text-xs">Priority / Urgency</span><strong class="mono text-xs">${res.priority_score} / 100</strong></div>
          <div class="mt-1">
            <div class="flex justify-between text-xs muted mb-1"><span>AI Confidence</span><span>${Math.round(res.confidence * 100)}%</span></div>
            <div class="meter"><div class="meter-fill ai" style="width:${Math.round(res.confidence * 100)}%"></div></div>
          </div>
          <ul class="text-xs secondary mt-2" style="padding-left:16px;margin:0">
            ${(res.explanation || []).map((line) => `<li>${esc(line)}</li>`).join('')}
          </ul>
          ${dupHtml}
        </div>
      `;
    } catch (err) {
      out.innerHTML = `<div class="text-xs" style="color:var(--danger)">${esc(err.message)}</div>`;
    }
  }

  const debouncedPreview = debounce(runPreview, 450);
  container.querySelector('#rf-title').addEventListener('input', debouncedPreview);
  container.querySelector('#rf-desc').addEventListener('input', debouncedPreview);
  container.querySelector('#rf-ai-btn').addEventListener('click', runPreview);

  // Submit
  container.querySelector('#report-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const errBox = container.querySelector('#rf-err');
    const btn = container.querySelector('#rf-submit');
    errBox.innerHTML = '';
    btn.disabled = true;
    btn.textContent = 'Submitting…';
    try {
      let created;
      if (selectedFile) {
        const fd = new FormData();
        fd.append('title', container.querySelector('#rf-title').value.trim());
        fd.append('description', container.querySelector('#rf-desc').value.trim());
        fd.append('category', container.querySelector('#rf-cat').value);
        fd.append('district', container.querySelector('#rf-district').value);
        fd.append('address', container.querySelector('#rf-address').value.trim());
        fd.append('latitude', latEl.value);
        fd.append('longitude', lngEl.value);
        fd.append('photo', selectedFile);
        created = await api.postForm('/api/incidents', fd);
      } else {
        created = await api.post('/api/incidents', {
          title: container.querySelector('#rf-title').value.trim(),
          description: container.querySelector('#rf-desc').value.trim(),
          category: container.querySelector('#rf-cat').value,
          district: container.querySelector('#rf-district').value,
          address: container.querySelector('#rf-address').value.trim(),
          latitude: Number(latEl.value),
          longitude: Number(lngEl.value),
        });
      }
      toast(`Report ${created.tracking_code} submitted successfully!`, 'success', 4500);
      window.location.hash = `#/incidents/${created.id}`;
    } catch (err) {
      errBox.innerHTML = `<div class="alert alert-danger">${icon('alert', 16)}<span>${esc(err.message)}</span></div>`;
      btn.disabled = false;
      btn.textContent = 'Submit Report';
    }
  });
}
