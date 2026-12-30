// Crisp, zero-dependency inline SVG data visualization components (Agent 6)
import { esc, statusColor, statusLabel } from '../core/utils.js';

export function renderTrendChart(trend) {
  if (!trend || !trend.length) {
    return '<div class="muted text-sm" style="padding:24px;text-align:center">No trend data yet.</div>';
  }
  const w = 640;
  const h = 210;
  const padL = 32;
  const padR = 14;
  const padT = 16;
  const padB = 34;
  const innerW = w - padL - padR;
  const innerH = h - padT - padB;
  const maxVal = Math.max(3, ...trend.map((d) => Math.max(d.reported, d.resolved)));
  const stepX = innerW / Math.max(1, trend.length - 1);

  const pts = (key) =>
    trend.map((d, i) => [padL + i * stepX, padT + innerH - (d[key] / maxVal) * innerH]);

  const repPts = pts('reported');
  const resPts = pts('resolved');
  const toLine = (arr) => arr.map((p) => p.map((n) => n.toFixed(1)).join(',')).join(' ');
  const toArea = (arr) =>
    `M ${padL},${padT + innerH} L ${arr.map((p) => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' L ')} L ${padL + innerW},${padT + innerH} Z`;

  const gridLines = [0, 0.33, 0.66, 1].map((t) => {
    const y = (padT + innerH - t * innerH).toFixed(1);
    const val = Math.round(t * maxVal);
    return `<line x1="${padL}" y1="${y}" x2="${w - padR}" y2="${y}" stroke="#e2e8f0" stroke-dasharray="3 3"/>
            <text x="${padL - 8}" y="${Number(y) + 4}" text-anchor="end" font-size="10" fill="#64748b">${val}</text>`;
  }).join('');

  const xLabels = trend
    .filter((_, i) => i % 2 === 0 || i === trend.length - 1)
    .map((d) => {
      const idx = trend.indexOf(d);
      const x = (padL + idx * stepX).toFixed(1);
      return `<text x="${x}" y="${h - 10}" text-anchor="middle" font-size="10" fill="#64748b">${esc(d.date.slice(5))}</text>`;
    }).join('');

  return `
    <div>
      <svg class="chart-svg" viewBox="0 0 ${w} ${h}" role="img" aria-label="14-day reported vs resolved trend">
        <defs>
          <linearGradient id="cpBlueGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#2563eb" stop-opacity="0.22"/>
            <stop offset="100%" stop-color="#2563eb" stop-opacity="0.0"/>
          </linearGradient>
          <linearGradient id="cpGreenGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#059669" stop-opacity="0.20"/>
            <stop offset="100%" stop-color="#059669" stop-opacity="0.0"/>
          </linearGradient>
        </defs>
        ${gridLines}
        <path d="${toArea(repPts)}" fill="url(#cpBlueGrad)"/>
        <path d="${toArea(resPts)}" fill="url(#cpGreenGrad)"/>
        <polyline fill="none" stroke="#2563eb" stroke-width="2.5" stroke-linejoin="round" points="${toLine(repPts)}"/>
        <polyline fill="none" stroke="#059669" stroke-width="2.5" stroke-linejoin="round" points="${toLine(resPts)}"/>
        ${repPts.map(([x, y], i) => `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="3" fill="#fff" stroke="#2563eb" stroke-width="2"><title>${esc(trend[i].date)}: ${trend[i].reported} reported</title></circle>`).join('')}
        ${resPts.map(([x, y], i) => `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="3" fill="#fff" stroke="#059669" stroke-width="2"><title>${esc(trend[i].date)}: ${trend[i].resolved} resolved</title></circle>`).join('')}
        ${xLabels}
      </svg>
      <div class="flex gap-4 text-xs muted mt-2" style="justify-content:flex-end">
        <span class="legend-item"><span class="legend-dot" style="background:#2563eb"></span>Reported</span>
        <span class="legend-item"><span class="legend-dot" style="background:#059669"></span>Resolved</span>
      </div>
    </div>
  `;
}

export function renderStatusDonut(byStatus) {
  const total = (byStatus || []).reduce((s, r) => s + r.count, 0);
  if (!total) return '<div class="muted text-sm" style="padding:20px;text-align:center">No incidents recorded.</div>';
  const r = 64;
  const c = 2 * Math.PI * r;
  let offset = 0;
  const slices = byStatus.map((item) => {
    const frac = item.count / total;
    const dash = frac * c;
    const seg = `<circle cx="84" cy="84" r="${r}" fill="none" stroke="${statusColor(item.status)}" stroke-width="22"
      stroke-dasharray="${dash.toFixed(2)} ${(c - dash).toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 84 84)">
      <title>${esc(statusLabel(item.status))}: ${item.count}</title></circle>`;
    offset += dash;
    return seg;
  }).join('');

  return `
    <div class="flex items-center wrap gap-5" style="justify-content:center">
      <svg width="168" height="168" viewBox="0 0 168 168" role="img" aria-label="Incident status distribution">
        <circle cx="84" cy="84" r="${r}" fill="none" stroke="#e2e8f0" stroke-width="22"/>
        ${slices}
        <text x="84" y="80" text-anchor="middle" font-size="24" font-weight="700" fill="#0f172a">${total}</text>
        <text x="84" y="98" text-anchor="middle" font-size="11" fill="#64748b">Total</text>
      </svg>
      <div class="flex-col gap-2" style="min-width:170px;flex:1">
        ${byStatus.slice(0, 7).map((item) => `
          <div class="flex items-center justify-between text-xs">
            <span class="legend-item"><span class="legend-dot" style="background:${statusColor(item.status)}"></span>${esc(statusLabel(item.status))}</span>
            <span class="font-semibold tabular">${item.count} (${Math.round((item.count / total) * 100)}%)</span>
          </div>
        `).join('')}
      </div>
    </div>
  `;
}

export function renderHorizontalBars(items, labelKey = 'label', valueKey = 'count', color = '#2563eb') {
  if (!items || !items.length) return '<div class="muted text-sm">No data yet.</div>';
  const max = Math.max(1, ...items.map((i) => i[valueKey] || 0));
  return `
    <div class="flex-col gap-3">
      ${items.map((item) => {
        const pct = Math.round(((item[valueKey] || 0) / max) * 100);
        return `
          <div class="bar-row">
            <span class="truncate text-secondary" title="${esc(item[labelKey])}">${esc(item[labelKey])}</span>
            <div class="meter"><div class="meter-fill" style="width:${pct}%;background:${color}"></div></div>
            <span class="tabular font-semibold" style="text-align:right">${item[valueKey]}</span>
          </div>
        `;
      }).join('')}
    </div>
  `;
}
