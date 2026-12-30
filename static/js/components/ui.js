// Reusable UI primitives: toasts, modals, badges, empty/loading states, lightbox (Agent 5)
import { icon } from '../core/icons.js';
import { esc, sevLabel, statusLabel } from '../core/utils.js';

export function statusBadge(status) {
  return `<span class="badge status-${esc(status)}"><span class="badge-dot"></span>${esc(statusLabel(status))}</span>`;
}

export function severityBadge(sev) {
  return `<span class="badge sev-${esc(sev)}">${esc(sevLabel(sev))}</span>`;
}

export function aiBadge(text = 'AI Analyzed') {
  return `<span class="badge badge-ai">${icon('sparkle', 12)} ${esc(text)}</span>`;
}

export function toast(message, type = 'info', duration = 3800) {
  const root = document.getElementById('toast-root');
  if (!root) return;
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  const ic = type === 'success' ? 'checkCircle' : type === 'error' ? 'alert' : 'bell';
  el.innerHTML = `<span style="margin-top:1px">${icon(ic, 17)}</span><div style="flex:1;font-size:13px">${esc(message)}</div>`;
  root.appendChild(el);
  setTimeout(() => {
    el.style.opacity = '0';
    el.style.transition = 'opacity 200ms ease';
    setTimeout(() => el.remove(), 220);
  }, duration);
}

export function openModal({ title, bodyHtml, footerHtml = '', large = false, onMount }) {
  const root = document.getElementById('modal-root');
  const close = () => {
    root.innerHTML = '';
    document.removeEventListener('keydown', onKey);
  };
  const onKey = (e) => {
    if (e.key === 'Escape') close();
  };
  root.innerHTML = `
    <div class="modal-backdrop" role="dialog" aria-modal="true" aria-label="${esc(title)}">
      <div class="modal ${large ? 'modal-lg' : ''}">
        <div class="modal-header">
          <h3>${esc(title)}</h3>
          <button type="button" class="btn btn-ghost btn-icon" data-close-modal aria-label="Close modal">${icon('x', 18)}</button>
        </div>
        <div class="modal-body">${bodyHtml}</div>
        ${footerHtml ? `<div class="modal-footer">${footerHtml}</div>` : ''}
      </div>
    </div>
  `;
  root.querySelector('.modal-backdrop').addEventListener('click', (e) => {
    if (e.target.classList.contains('modal-backdrop')) close();
  });
  root.querySelector('[data-close-modal]').addEventListener('click', close);
  document.addEventListener('keydown', onKey);
  if (onMount) onMount(root.querySelector('.modal'), close);
  return close;
}

export function openLightbox(src, caption = '') {
  openModal({
    title: caption || 'Photo Preview',
    large: true,
    bodyHtml: `<div style="text-align:center;background:#0f172a;border-radius:10px;overflow:hidden"><img src="${esc(src)}" alt="${esc(caption)}" style="margin:0 auto;max-height:70vh;width:auto;object-fit:contain"/></div>`,
  });
}

export function loadingSkeleton(rows = 4) {
  return `<div class="card card-padded flex-col gap-3" aria-busy="true" aria-label="Loading">
    ${Array.from({ length: rows }, (_, i) => `<div class="skeleton" style="height:${i === 0 ? 22 : 16}px;width:${i % 2 ? '86%' : '100%'}"></div>`).join('')}
  </div>`;
}

export function emptyState({ title, description, iconName = 'list', actionHtml = '' }) {
  return `
    <div class="card empty-state">
      <div class="empty-icon">${icon(iconName, 24)}</div>
      <h3>${esc(title)}</h3>
      <p class="muted text-sm" style="max-width:380px">${esc(description)}</p>
      ${actionHtml}
    </div>
  `;
}

export function errorState(message, retryId = '') {
  return `
    <div class="alert alert-danger" role="alert">
      ${icon('alert', 18)}
      <div style="flex:1"><strong>Error:</strong> ${esc(message)}</div>
      ${retryId ? `<button class="btn btn-sm btn-secondary" id="${esc(retryId)}">Retry</button>` : ''}
    </div>
  `;
}
