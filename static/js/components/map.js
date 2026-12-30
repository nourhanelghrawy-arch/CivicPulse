// Offline-Resilient Interactive Geospatial Map (EPSG:3857 Web Mercator) — Agent 5 & Agent 6
// Supports crisp architectural vector basemap (default offline-safe) + toggleable OpenStreetMap raster tiles.
import { esc, sevColor, statusLabel, categoryLabel } from '../core/utils.js';
import { icon } from '../core/icons.js';

const TILE_SIZE = 256;

function lngToWorldX(lng, zoom) {
  return ((lng + 180) / 360) * TILE_SIZE * Math.pow(2, zoom);
}
function latToWorldY(lat, zoom) {
  const rad = (lat * Math.PI) / 180;
  const n = Math.log(Math.tan(Math.PI / 4 + rad / 2));
  return ((1 - n / Math.PI) / 2) * TILE_SIZE * Math.pow(2, zoom);
}
function worldXToLng(wx, zoom) {
  return (wx / (TILE_SIZE * Math.pow(2, zoom))) * 360 - 180;
}
function worldYToLat(wy, zoom) {
  const n = Math.PI - (2 * Math.PI * wy) / (TILE_SIZE * Math.pow(2, zoom));
  return (180 / Math.PI) * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n)));
}

const DISTRICT_LABELS = [
  { name: 'NORTHPARK', lat: 40.7230, lng: -74.0045 },
  { name: 'MIDTOWN', lat: 40.7180, lng: -74.0005 },
  { name: 'DOWNTOWN', lat: 40.7138, lng: -74.0062 },
  { name: 'WESTSIDE', lat: 40.7145, lng: -74.0155 },
  { name: 'EASTSIDE', lat: 40.7102, lng: -73.9945 },
  { name: 'HARBOR DISTRICT', lat: 40.7072, lng: -74.0075 },
];

export function mountMap(container, opts = {}) {
  const state = {
    centerLat: opts.centerLat ?? 40.7145,
    centerLng: opts.centerLng ?? -74.0055,
    zoom: opts.zoom ?? 14,
    mode: opts.mode || 'vector', // 'vector' or 'osm'
    incidents: opts.incidents || [],
    hotspots: opts.hotspots || [],
    picker: Boolean(opts.picker),
    picked: opts.picked || null,
    heightClass: opts.heightClass || '',
    onPick: opts.onPick || null,
    onSelect: opts.onSelect || null,
    popupIncident: null,
  };

  container.innerHTML = `
    <div class="cp-map ${esc(state.heightClass)}">
      <div class="cp-map-canvas" data-map-canvas>
        <svg class="cp-map-vector" data-map-vector style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none"></svg>
        <div data-map-tiles style="position:absolute;inset:0;pointer-events:none"></div>
        <svg data-map-hotspots style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none"></svg>
        <div data-map-pins style="position:absolute;inset:0;pointer-events:none"></div>
      </div>
      <div class="cp-map-mode-badge">
        <span style="width:7px;height:7px;border-radius:50%;background:${state.mode === 'osm' ? '#2563eb' : '#059669'}"></span>
        <span data-map-mode-text>${state.mode === 'osm' ? 'OpenStreetMap Tiles' : 'Civic Vector Basemap'}</span>
      </div>
      <div class="cp-map-controls">
        <button type="button" class="cp-map-ctrl-btn" data-zoom="in" title="Zoom in" aria-label="Zoom in">+</button>
        <button type="button" class="cp-map-ctrl-btn" data-zoom="out" title="Zoom out" aria-label="Zoom out">&minus;</button>
        <button type="button" class="cp-map-ctrl-btn" data-zoom="reset" title="Reset view" aria-label="Reset view">${icon('locate', 15)}</button>
        <button type="button" class="cp-map-ctrl-btn" data-toggle-tiles title="Toggle OpenStreetMap / Vector" aria-label="Toggle map layer">${icon('layers', 15)}</button>
      </div>
      <div class="cp-map-legend">
        <span class="legend-item"><span class="legend-dot" style="background:#dc2626"></span>Critical</span>
        <span class="legend-item"><span class="legend-dot" style="background:#ea580c"></span>High</span>
        <span class="legend-item"><span class="legend-dot" style="background:#d97706"></span>Medium</span>
        <span class="legend-item"><span class="legend-dot" style="background:#059669"></span>Low / Resolved</span>
      </div>
      <div data-map-popup-slot></div>
    </div>
  `;

  const root = container.querySelector('.cp-map');
  const canvas = container.querySelector('[data-map-canvas]');
  const vecSvg = container.querySelector('[data-map-vector]');
  const tileLayer = container.querySelector('[data-map-tiles]');
  const hotSvg = container.querySelector('[data-map-hotspots]');
  const pinLayer = container.querySelector('[data-map-pins]');
  const popupSlot = container.querySelector('[data-map-popup-slot]');
  const modeText = container.querySelector('[data-map-mode-text]');

  function project(lat, lng, width, height) {
    const cx = lngToWorldX(state.centerLng, state.zoom);
    const cy = latToWorldY(state.centerLat, state.zoom);
    return {
      x: lngToWorldX(lng, state.zoom) - cx + width / 2,
      y: latToWorldY(lat, state.zoom) - cy + height / 2,
    };
  }

  function renderVectorBasemap(w, h) {
    const bg = '#eaf0f6';
    const blocks = [];
    // Arterial grid lines snapped to lat/lng steps
    const stepLat = 0.0025;
    const stepLng = 0.0032;
    const minLat = Math.floor((state.centerLat - 0.03) / stepLat) * stepLat;
    const maxLat = state.centerLat + 0.03;
    const minLng = Math.floor((state.centerLng - 0.04) / stepLng) * stepLng;
    const maxLng = state.centerLng + 0.04;

    // Subtle green park polygon
    const parkPts = [
      [40.7248, -74.0062], [40.7248, -73.9985], [40.7212, -73.9985], [40.7212, -74.0062],
    ].map(([la, lo]) => project(la, lo, w, h));
    const harborPts = [
      [40.7068, -74.0220], [40.7068, -73.9880], [40.6950, -73.9880], [40.6950, -74.0220],
    ].map(([la, lo]) => project(la, lo, w, h));
    const riverPark = [
      [40.7082, -74.0065], [40.7082, -74.0018], [40.7062, -74.0018], [40.7062, -74.0065],
    ].map(([la, lo]) => project(la, lo, w, h));

    const roads = [];
    let idx = 0;
    for (let la = minLat; la <= maxLat; la += stepLat) {
      const p1 = project(la, minLng, w, h);
      const p2 = project(la, maxLng, w, h);
      const major = Math.abs(Math.round(la / stepLat)) % 2 === 0;
      roads.push(`<line x1="${p1.x.toFixed(1)}" y1="${p1.y.toFixed(1)}" x2="${p2.x.toFixed(1)}" y2="${p2.y.toFixed(1)}" stroke="${major ? '#ffffff' : '#f4f7fa'}" stroke-width="${major ? 5 : 2.2}"/>`);
      if (major) {
        roads.push(`<line x1="${p1.x.toFixed(1)}" y1="${p1.y.toFixed(1)}" x2="${p2.x.toFixed(1)}" y2="${p2.y.toFixed(1)}" stroke="#d8e1eb" stroke-width="0.8"/>`);
      }
      idx++;
    }
    for (let lo = minLng; lo <= maxLng; lo += stepLng) {
      const p1 = project(minLat, lo, w, h);
      const p2 = project(maxLat, lo, w, h);
      const major = Math.abs(Math.round(lo / stepLng)) % 2 === 0;
      roads.push(`<line x1="${p1.x.toFixed(1)}" y1="${p1.y.toFixed(1)}" x2="${p2.x.toFixed(1)}" y2="${p2.y.toFixed(1)}" stroke="${major ? '#ffffff' : '#f4f7fa'}" stroke-width="${major ? 5.5 : 2.2}"/>`);
      if (major) {
        roads.push(`<line x1="${p1.x.toFixed(1)}" y1="${p1.y.toFixed(1)}" x2="${p2.x.toFixed(1)}" y2="${p2.y.toFixed(1)}" stroke="#d8e1eb" stroke-width="0.8"/>`);
      }
    }

    // Highlighted boulevard diagonal
    const b1 = project(40.7065, -74.0180, w, h);
    const b2 = project(40.7250, -73.9935, w, h);
    roads.push(`<line x1="${b1.x.toFixed(1)}" y1="${b1.y.toFixed(1)}" x2="${b2.x.toFixed(1)}" y2="${b2.y.toFixed(1)}" stroke="#fde68a" stroke-width="5" opacity="0.65"/>`);

    const labels = DISTRICT_LABELS.map((d) => {
      const p = project(d.lat, d.lng, w, h);
      return `<text x="${p.x.toFixed(1)}" y="${p.y.toFixed(1)}" text-anchor="middle" font-size="11" font-weight="700" letter-spacing="1.4" fill="#64748b" opacity="0.62">${esc(d.name)}</text>`;
    }).join('');

    const polyStr = (pts) => pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
    vecSvg.setAttribute('viewBox', `0 0 ${w} ${h}`);
    vecSvg.innerHTML = `
      <rect width="${w}" height="${h}" fill="${bg}"/>
      <polygon points="${polyStr(harborPts)}" fill="#cfe2f3"/>
      <polygon points="${polyStr(parkPts)}" fill="#d3ead9"/>
      <polygon points="${polyStr(riverPark)}" fill="#d3ead9"/>
      ${blocks.join('')}
      ${roads.join('')}
      ${labels}
    `;
  }

  function renderOsmTiles(w, h) {
    if (state.mode !== 'osm') {
      tileLayer.innerHTML = '';
      return;
    }
    const z = state.zoom;
    const cx = lngToWorldX(state.centerLng, z);
    const cy = latToWorldY(state.centerLat, z);
    const left = cx - w / 2;
    const top = cy - h / 2;
    const minTX = Math.floor(left / TILE_SIZE);
    const maxTX = Math.floor((left + w) / TILE_SIZE);
    const minTY = Math.floor(top / TILE_SIZE);
    const maxTY = Math.floor((top + h) / TILE_SIZE);
    const maxIdx = Math.pow(2, z);
    const imgs = [];
    for (let tx = minTX; tx <= maxTX; tx++) {
      for (let ty = minTY; ty <= maxTY; ty++) {
        if (ty < 0 || ty >= maxIdx) continue;
        const wrappedX = ((tx % maxIdx) + maxIdx) % maxIdx;
        const px = tx * TILE_SIZE - left;
        const py = ty * TILE_SIZE - top;
        imgs.push(`<img class="cp-map-tile" style="left:${px.toFixed(1)}px;top:${py.toFixed(1)}px" src="https://tile.openstreetmap.org/${z}/${wrappedX}/${ty}.png" alt="" />`);
      }
    }
    tileLayer.innerHTML = imgs.join('');
    tileLayer.querySelectorAll('img').forEach((img) => {
      img.addEventListener('error', () => {
        img.style.display = 'none';
      });
    });
  }

  function renderHotspots(w, h) {
    hotSvg.setAttribute('viewBox', `0 0 ${w} ${h}`);
    if (!state.hotspots || !state.hotspots.length) {
      hotSvg.innerHTML = '';
      return;
    }
    hotSvg.innerHTML = state.hotspots
      .filter((hs) => hs.incident_count >= 2)
      .map((hs) => {
        const p = project(hs.latitude, hs.longitude, w, h);
        const r = Math.min(68, 22 + hs.incident_count * 10);
        return `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${r}" fill="rgba(225,29,72,0.14)" stroke="rgba(225,29,72,0.40)" stroke-width="1.5" stroke-dasharray="4 3"/>`;
      })
      .join('');
  }

  function renderPins(w, h) {
    const html = [];
    for (const inc of state.incidents) {
      const p = project(inc.latitude, inc.longitude, w, h);
      if (p.x < -30 || p.x > w + 30 || p.y < -30 || p.y > h + 30) continue;
      const color = inc.status === 'resolved' ? '#059669' : sevColor(inc.severity);
      html.push(`
        <button type="button" class="cp-map-pin" data-inc-id="${inc.id}"
          style="left:${p.x.toFixed(1)}px;top:${p.y.toFixed(1)}px;border:0;background:transparent;padding:0;pointer-events:auto"
          aria-label="${esc(inc.tracking_code)}: ${esc(inc.title)}" title="${esc(inc.title)}">
          <svg width="28" height="34" viewBox="0 0 28 34">
            <path d="M14 1C6.8 1 1 6.7 1 13.8C1 22.8 14 33 14 33C14 33 27 22.8 27 13.8C27 6.7 21.2 1 14 1Z" fill="${color}" stroke="#ffffff" stroke-width="2"/>
            <circle cx="14" cy="13.5" r="4.8" fill="#ffffff"/>
          </svg>
        </button>
      `);
    }
    if (state.picker && state.picked) {
      const p = project(state.picked.lat, state.picked.lng, w, h);
      html.push(`
        <div class="cp-map-pin" style="left:${p.x.toFixed(1)}px;top:${p.y.toFixed(1)}px;pointer-events:none;z-index:12">
          <svg width="34" height="42" viewBox="0 0 28 34">
            <path d="M14 1C6.8 1 1 6.7 1 13.8C1 22.8 14 33 14 33C14 33 27 22.8 27 13.8C27 6.7 21.2 1 14 1Z" fill="#2563eb" stroke="#ffffff" stroke-width="2.2"/>
            <circle cx="14" cy="13.5" r="5" fill="#fff"/>
          </svg>
        </div>
      `);
    }
    pinLayer.innerHTML = html.join('');
    pinLayer.querySelectorAll('[data-inc-id]').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const id = Number(btn.dataset.incId);
        const inc = state.incidents.find((x) => x.id === id);
        if (!inc) return;
        state.popupIncident = inc;
        renderPopup(w, h);
      });
    });
  }

  function renderPopup(w, h) {
    const inc = state.popupIncident;
    if (!inc) {
      popupSlot.innerHTML = '';
      return;
    }
    const p = project(inc.latitude, inc.longitude, w, h);
    const left = Math.max(12, Math.min(w - 270, p.x - 128));
    const top = p.y > 190 ? p.y - 165 : p.y + 12;
    popupSlot.innerHTML = `
      <div class="cp-map-popup" style="left:${left.toFixed(1)}px;top:${top.toFixed(1)}px">
        <div class="flex items-center justify-between gap-2 mb-1">
          <span class="mono text-xs muted font-semibold">${esc(inc.tracking_code)}</span>
          <button type="button" class="btn btn-ghost btn-sm" style="padding:2px 6px" data-close-popup aria-label="Close popup">${icon('x', 13)}</button>
        </div>
        <div class="font-semibold text-sm mb-1" style="line-height:1.3">${esc(inc.title)}</div>
        <div class="text-xs muted mb-2">${esc(categoryLabel(inc.category))} · ${esc(statusLabel(inc.status))}</div>
        <button type="button" class="btn btn-primary btn-sm w-full" data-open-inc="${inc.id}">View Details ${icon('arrowRight', 13)}</button>
      </div>
    `;
    popupSlot.querySelector('[data-close-popup]').addEventListener('click', () => {
      state.popupIncident = null;
      popupSlot.innerHTML = '';
    });
    popupSlot.querySelector('[data-open-inc]').addEventListener('click', () => {
      if (state.onSelect) state.onSelect(inc);
      else window.location.hash = `#/incidents/${inc.id}`;
    });
  }

  function render() {
    const rect = root.getBoundingClientRect();
    const w = Math.max(240, rect.width || 600);
    const h = Math.max(200, rect.height || 400);
    renderVectorBasemap(w, h);
    renderOsmTiles(w, h);
    renderHotspots(w, h);
    renderPins(w, h);
    renderPopup(w, h);
    modeText.textContent = state.mode === 'osm' ? 'OpenStreetMap Tiles' : 'Civic Vector Basemap';
  }

  // Panning & clicking
  let dragging = false;
  let moved = false;
  let startX = 0;
  let startY = 0;
  let startWX = 0;
  let startWY = 0;

  canvas.addEventListener('pointerdown', (e) => {
    if (e.target.closest('[data-inc-id]')) return;
    dragging = true;
    moved = false;
    startX = e.clientX;
    startY = e.clientY;
    startWX = lngToWorldX(state.centerLng, state.zoom);
    startWY = latToWorldY(state.centerLat, state.zoom);
    canvas.setPointerCapture(e.pointerId);
  });

  canvas.addEventListener('pointermove', (e) => {
    if (!dragging) return;
    const dx = e.clientX - startX;
    const dy = e.clientY - startY;
    if (Math.abs(dx) > 3 || Math.abs(dy) > 3) moved = true;
    state.centerLng = worldXToLng(startWX - dx, state.zoom);
    state.centerLat = Math.max(-80, Math.min(80, worldYToLat(startWY - dy, state.zoom)));
    render();
  });

  canvas.addEventListener('pointerup', (e) => {
    if (!dragging) return;
    dragging = false;
    canvas.releasePointerCapture(e.pointerId);
    if (!moved) {
      if (state.picker) {
        const rect = root.getBoundingClientRect();
        const cx = lngToWorldX(state.centerLng, state.zoom);
        const cy = latToWorldY(state.centerLat, state.zoom);
        const wx = cx + (e.clientX - rect.left - rect.width / 2);
        const wy = cy + (e.clientY - rect.top - rect.height / 2);
        const lat = Number(worldYToLat(wy, state.zoom).toFixed(6));
        const lng = Number(worldXToLng(wx, state.zoom).toFixed(6));
        state.picked = { lat, lng };
        if (state.onPick) state.onPick(lat, lng);
        render();
      } else {
        state.popupIncident = null;
        popupSlot.innerHTML = '';
      }
    }
  });

  root.querySelector('[data-zoom="in"]').addEventListener('click', () => {
    state.zoom = Math.min(18, state.zoom + 1);
    render();
  });
  root.querySelector('[data-zoom="out"]').addEventListener('click', () => {
    state.zoom = Math.max(11, state.zoom - 1);
    render();
  });
  root.querySelector('[data-zoom="reset"]').addEventListener('click', () => {
    state.centerLat = opts.centerLat ?? 40.7145;
    state.centerLng = opts.centerLng ?? -74.0055;
    state.zoom = opts.zoom ?? 14;
    render();
  });
  root.querySelector('[data-toggle-tiles]').addEventListener('click', () => {
    state.mode = state.mode === 'vector' ? 'osm' : 'vector';
    render();
  });

  // Resize observer keeps map sharp on sidebar collapse / viewport change
  const ro = new ResizeObserver(() => render());
  ro.observe(root);
  requestAnimationFrame(render);

  return {
    update(patch) {
      Object.assign(state, patch);
      render();
    },
    destroy() {
      ro.disconnect();
    },
  };
}
