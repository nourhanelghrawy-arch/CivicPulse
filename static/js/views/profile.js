// Profile, Notification Preferences, Password Change, TOTP MFA & Session Management (Agent 6 & Agent 11)
import { api } from '../core/api.js';
import { setState, store } from '../core/store.js';
import { icon } from '../core/icons.js';
import { esc, formatDateTime, roleLabel } from '../core/utils.js';
import { loadingSkeleton, toast } from '../components/ui.js';

export async function renderProfile(container) {
  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1>Profile &amp; Security Settings</h1>
        <p class="page-subtitle">Manage your contact details, notification channels, password, MFA, and active sessions.</p>
      </div>
    </div>
    <div id="prof-body">${loadingSkeleton(8)}</div>
  `;

  try {
    const [meRes, prefsRes, sessRes] = await Promise.all([
      api.get('/api/auth/me'),
      api.get('/api/notifications/preferences'),
      api.get('/api/auth/sessions'),
    ]);
    const u = meRes.user;
    setState({ user: u });
    const p = prefsRes.preferences;
    const prov = prefsRes.providers;
    const sessions = sessRes.items || [];

    container.querySelector('#prof-body').innerHTML = `
      <div class="grid grid-2 mb-6">
        <div class="card card-padded">
          <div class="flex items-center justify-between mb-4">
            <h3>Account Information</h3>
            <span class="badge badge-neutral">${esc(roleLabel(u.role))}</span>
          </div>
          <form id="prof-form" class="form-grid">
            <div class="field">
              <label class="field-label" for="pf-email">Email Address</label>
              <div class="flex items-center gap-2">
                <input id="pf-email" class="input" value="${esc(u.email)}" disabled style="flex:1" />
                ${u.email_verified
                  ? `<span class="badge status-resolved">${icon('checkCircle', 12)} Verified</span>`
                  : `<button type="button" class="btn btn-secondary btn-sm" id="btn-verify-email">Verify</button>`}
              </div>
              <div id="verify-msg" class="text-xs muted mt-1"></div>
            </div>
            <div class="field">
              <label class="field-label" for="pf-name">Full Name</label>
              <input id="pf-name" class="input" value="${esc(u.full_name)}" required minlength="2" maxlength="100" />
            </div>
            <div class="field">
              <label class="field-label" for="pf-phone">Phone Number <span class="muted text-xs">(for optional SMS alerts)</span></label>
              <input id="pf-phone" type="tel" class="input" value="${esc(u.phone || '')}" placeholder="+15550100" />
            </div>
            <button type="submit" class="btn btn-primary">Save Profile</button>
          </form>
        </div>

        <div class="card card-padded">
          <h3 class="mb-4">Notification Preferences</h3>
          <div class="text-xs muted mb-3">
            In-app: <strong>Active</strong> · Email (SMTP): <strong>${prov.email_configured ? 'Configured' : 'Not configured (dev mode)'}</strong> · SMS: <strong>${prov.sms_configured ? esc(prov.sms_provider) : 'Not configured'}</strong>
          </div>
          <form id="prefs-form" class="form-grid">
            <label class="flex items-center justify-between text-sm">
              <span>In-App Notifications</span>
              <input type="checkbox" id="np-inapp" ${p.in_app_enabled ? 'checked' : ''} />
            </label>
            <label class="flex items-center justify-between text-sm">
              <span>Email Notifications</span>
              <input type="checkbox" id="np-email" ${p.email_enabled ? 'checked' : ''} />
            </label>
            <label class="flex items-center justify-between text-sm">
              <span>SMS Alerts</span>
              <input type="checkbox" id="np-sms" ${p.sms_enabled ? 'checked' : ''} />
            </label>
            <hr style="border:none;border-top:1px solid var(--border-subtle);margin:4px 0" />
            <label class="flex items-center justify-between text-sm">
              <span>Incident Status Updates</span>
              <input type="checkbox" id="np-status" ${p.status_updates ? 'checked' : ''} />
            </label>
            <label class="flex items-center justify-between text-sm">
              <span>Task Assignments &amp; Rework</span>
              <input type="checkbox" id="np-assign" ${p.assignments ? 'checked' : ''} />
            </label>
            <label class="flex items-center justify-between text-sm">
              <span>Comments &amp; Public Replies</span>
              <input type="checkbox" id="np-comments" ${p.comments ? 'checked' : ''} />
            </label>
            <button type="submit" class="btn btn-secondary">Save Preferences</button>
          </form>
        </div>
      </div>

      <div class="grid grid-2 mb-6">
        <div class="card card-padded">
          <h3 class="mb-4">Change Password</h3>
          <form id="pw-form" class="form-grid">
            <div id="pw-err"></div>
            <div class="field">
              <label class="field-label" for="pw-cur">Current Password</label>
              <input id="pw-cur" type="password" class="input" required autocomplete="current-password" />
            </div>
            <div class="field">
              <label class="field-label" for="pw-new">New Password</label>
              <input id="pw-new" type="password" class="input" required minlength="8" autocomplete="new-password" placeholder="Min 8 chars, include a letter & number" />
            </div>
            <button type="submit" class="btn btn-primary">Update Password</button>
          </form>
        </div>

        <div class="card card-padded">
          <div class="flex items-center justify-between mb-3">
            <h3>Two-Factor Authentication (TOTP)</h3>
            ${u.mfa_enabled
              ? `<span class="badge status-resolved">${icon('shield', 12)} Enabled</span>`
              : `<span class="badge sev-medium">Disabled</span>`}
          </div>
          <p class="text-xs muted mb-4">Protect your account using an authenticator app (Google Authenticator, Authy, 1Password). Strongly recommended for all Administrators.</p>
          <div id="mfa-slot">
            ${u.mfa_enabled
              ? `<form id="mfa-disable-form" class="form-grid">
                   <div class="field"><label class="field-label" for="mfa-dis-pw">Confirm Password to Disable MFA</label><input id="mfa-dis-pw" type="password" class="input" required /></div>
                   <button type="submit" class="btn btn-danger btn-sm">Disable MFA</button>
                 </form>`
              : `<button type="button" class="btn btn-primary btn-sm" id="btn-mfa-setup">${icon('shield', 14)} Set Up Authenticator App</button>`}
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <h3>Active Sessions (${sessions.length})</h3>
            <div class="text-xs muted">Revoke unrecognized devices or sign out everywhere else.</div>
          </div>
          ${sessions.length > 1 ? `<button type="button" class="btn btn-secondary btn-sm" id="btn-revoke-others">Sign Out Other Sessions</button>` : ''}
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Device / User Agent</th><th>IP</th><th>Started</th><th>Expires</th><th>Action</th></tr></thead>
            <tbody>
              ${sessions.map((s) => `
                <tr>
                  <td class="text-xs">${esc(s.user_agent || 'Unknown client')} ${s.is_current ? '<span class="badge status-resolved">Current</span>' : ''}</td>
                  <td class="mono text-xs muted">${esc(s.ip_address || '—')}</td>
                  <td class="text-xs muted">${formatDateTime(s.created_at)}</td>
                  <td class="text-xs muted">${formatDateTime(s.expires_at)}</td>
                  <td>
                    ${s.is_current
                      ? '<span class="text-xs muted">This session</span>'
                      : `<button type="button" class="btn btn-ghost btn-sm" data-revoke-sid="${s.id}" style="color:var(--danger)">Revoke</button>`}
                  </td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;

    container.querySelector('#prof-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        const res = await api.patch('/api/auth/me', {
          full_name: container.querySelector('#pf-name').value.trim(),
          phone: container.querySelector('#pf-phone').value.trim(),
        });
        setState({ user: res.user });
        toast('Profile updated.', 'success');
      } catch (err) { toast(err.message, 'error'); }
    });

    container.querySelector('#btn-verify-email')?.addEventListener('click', async () => {
      try {
        const r = await api.post('/api/auth/send-verification', {});
        const msg = container.querySelector('#verify-msg');
        msg.innerHTML = r.dev_token
          ? `${esc(r.message)} Dev link: <a href="#/verify-email?token=${encodeURIComponent(r.dev_token)}">Verify now →</a>`
          : esc(r.message);
        toast(r.message, 'info');
      } catch (err) { toast(err.message, 'error'); }
    });

    container.querySelector('#prefs-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        await api.patch('/api/notifications/preferences', {
          in_app_enabled: container.querySelector('#np-inapp').checked,
          email_enabled: container.querySelector('#np-email').checked,
          sms_enabled: container.querySelector('#np-sms').checked,
          status_updates: container.querySelector('#np-status').checked,
          assignments: container.querySelector('#np-assign').checked,
          comments: container.querySelector('#np-comments').checked,
        });
        toast('Notification preferences saved.', 'success');
      } catch (err) { toast(err.message, 'error'); }
    });

    container.querySelector('#pw-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const errBox = container.querySelector('#pw-err');
      errBox.innerHTML = '';
      try {
        const r = await api.post('/api/auth/change-password', {
          current_password: container.querySelector('#pw-cur').value,
          new_password: container.querySelector('#pw-new').value,
        });
        container.querySelector('#pw-form').reset();
        toast(`Password changed (${r.revoked_other_sessions} other session(s) revoked).`, 'success');
        renderProfile(container);
      } catch (err) {
        errBox.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
      }
    });

    container.querySelector('#btn-mfa-setup')?.addEventListener('click', async () => {
      try {
        const s = await api.post('/api/auth/mfa/setup', {});
        const slot = container.querySelector('#mfa-slot');
        slot.innerHTML = `
          <div class="alert alert-info mb-3 text-xs">
            <div>
              <strong>Step 1:</strong> Add this secret key to your authenticator app:<br/>
              <code class="mono" style="font-size:13px;font-weight:700;user-select:all">${esc(s.secret)}</code><br/>
              <span class="muted" style="word-break:break-all">${esc(s.otpauth_uri)}</span>
            </div>
          </div>
          <form id="mfa-enable-form" class="form-grid">
            <div class="field">
              <label class="field-label" for="mfa-code">Step 2: Enter 6-Digit Code</label>
              <input id="mfa-code" class="input mono" maxlength="6" pattern="\\d{6}" placeholder="123456" required />
            </div>
            <button type="submit" class="btn btn-success btn-sm">Verify &amp; Enable MFA</button>
          </form>
        `;
        slot.querySelector('#mfa-enable-form').addEventListener('submit', async (ev) => {
          ev.preventDefault();
          try {
            const res = await api.post('/api/auth/mfa/enable', { code: slot.querySelector('#mfa-code').value.trim() });
            slot.innerHTML = `
              <div class="alert alert-success text-xs mb-2">
                <div><strong>MFA enabled!</strong> Save these one-time backup recovery codes securely:<br/>
                  <div class="mono mt-2" style="display:grid;grid-template-columns:1fr 1fr;gap:4px">${res.backup_codes.map((c) => `<span>${esc(c)}</span>`).join('')}</div>
                </div>
              </div>
              <button type="button" class="btn btn-secondary btn-sm" id="mfa-done-btn">Done</button>
            `;
            slot.querySelector('#mfa-done-btn').addEventListener('click', () => renderProfile(container));
            toast('Two-factor authentication enabled!', 'success');
          } catch (err) { toast(err.message, 'error'); }
        });
      } catch (err) { toast(err.message, 'error'); }
    });

    container.querySelector('#mfa-disable-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        await api.post('/api/auth/mfa/disable', { password: container.querySelector('#mfa-dis-pw').value });
        toast('MFA disabled.', 'warning');
        renderProfile(container);
      } catch (err) { toast(err.message, 'error'); }
    });

    container.querySelectorAll('[data-revoke-sid]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        try {
          await api.del(`/api/auth/sessions/${btn.dataset.revokeSid}`);
          toast('Session revoked.', 'info');
          renderProfile(container);
        } catch (err) { toast(err.message, 'error'); }
      });
    });

    container.querySelector('#btn-revoke-others')?.addEventListener('click', async () => {
      try {
        const r = await api.post('/api/auth/sessions/revoke-all', { keep_current: true });
        toast(`Revoked ${r.revoked} other session(s).`, 'success');
        renderProfile(container);
      } catch (err) { toast(err.message, 'error'); }
    });
  } catch (err) {
    container.querySelector('#prof-body').innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
  }
}
