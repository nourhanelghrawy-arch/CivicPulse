// Central reactive store for CivicPulse SPA (Agent 5)
const listeners = new Set();

export const store = {
  user: null,
  csrfToken: null,
  unreadNotifications: 0,
  meta: {
    categories: [],
    severities: ['low', 'medium', 'high', 'critical'],
    districts: ['Downtown', 'Midtown', 'Harbor District', 'Westside', 'Eastside', 'Northpark'],
    map_center: { lat: 40.7128, lng: -74.006 },
    ai_status: null,
  },
  route: '/',
  routeParams: {},
  sidebarOpen: false,
};

export function setState(patch) {
  Object.assign(store, patch);
  for (const fn of listeners) fn(store);
}

export function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
