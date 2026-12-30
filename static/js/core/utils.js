// Safe escaping, formatting, and label utilities (Agent 5 & Agent 11 XSS protection)
export function esc(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function statusLabel(s) {
  const map = {
    submitted: 'Submitted',
    triaged: 'AI Triaged',
    assigned: 'Assigned',
    in_progress: 'In Progress',
    pending_verification: 'Needs Verification',
    resolved: 'Resolved',
    duplicate: 'Duplicate',
    rejected: 'Rejected',
    reopened: 'Reopened',
  };
  return map[s] || s || 'Unknown';
}

export function sevLabel(s) {
  const map = { low: 'Low', medium: 'Medium', high: 'High', critical: 'Critical' };
  return map[s] || s || 'Medium';
}

export function categoryLabel(c) {
  const map = {
    pothole: 'Pothole / Road Damage',
    streetlight: 'Streetlight Outage',
    water_leak: 'Water Leak / Main Break',
    waste_dumping: 'Illegal Waste Dumping',
    sidewalk_damage: 'Sidewalk Damage',
    traffic_signal: 'Traffic Signal Issue',
    drainage: 'Drainage / Flooding',
    graffiti: 'Graffiti / Vandalism',
    tree_hazard: 'Tree / Vegetation Hazard',
    park_facility: 'Park & Public Facility',
    other: 'Other Infrastructure',
  };
  return map[c] || c || 'Other';
}

export function roleLabel(r) {
  return { admin: 'Administrator', staff: 'Maintenance Staff', citizen: 'Citizen' }[r] || r;
}

export function formatDate(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
}

export function formatDateTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

export function timeAgo(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  const diff = (Date.now() - d.getTime()) / 1000;
  if (diff < 60) return 'just now';
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}

export function statusColor(s) {
  return {
    submitted: '#2563eb',
    triaged: '#4f46e5',
    assigned: '#0891b2',
    in_progress: '#d97706',
    pending_verification: '#7c3aed',
    resolved: '#059669',
    duplicate: '#64748b',
    rejected: '#dc2626',
    reopened: '#ea580c',
  }[s] || '#64748b';
}

export function sevColor(s) {
  return { low: '#059669', medium: '#d97706', high: '#ea580c', critical: '#dc2626' }[s] || '#64748b';
}

export function debounce(fn, ms = 250) {
  let t;
  return (...args) => {
    clearTimeout(t);
    t = setTimeout(() => fn(...args), ms);
  };
}
