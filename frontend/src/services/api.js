import { mock } from './mockApi.js';

const BASE = import.meta.env.VITE_API_BASE_URL || '/api';
export const isMock = import.meta.env.VITE_DEMO_MODE === 'true';

let onUnauthorized = null;
export function setUnauthorizedHandler(fn) {
  onUnauthorized = fn;
}

export function resolveApiUrl(path) {
  if (!path) return '';
  if (path.startsWith('http://') || path.startsWith('https://')) return path;
  if (path.startsWith('/api/') && BASE.endsWith('/api')) {
    return BASE.slice(0, -4) + path;
  }
  return BASE + path;
}

async function http(path, { method = 'GET', body, responseType = 'json' } = {}) {
  const isForm = body instanceof FormData;
  const token = localStorage.getItem('infrascan_token');
  const headers = {};
  if (!isForm) headers['Content-Type'] = 'application/json';
  if (token) headers['Authorization'] = `Bearer ${token}`;

  const res = await fetch(BASE + path, {
    method,
    headers,
    body: isForm ? body : body !== undefined ? JSON.stringify(body) : undefined,
  });

  if (res.status === 401) {
    if (!path.startsWith('/auth/login') && !path.startsWith('/auth/register')) {
      localStorage.removeItem('infrascan_token');
      localStorage.removeItem('infrascan_user');
      if (onUnauthorized) onUnauthorized();
    }
  }

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const errData = await res.json();
      if (errData?.detail) {
        message = Array.isArray(errData.detail)
          ? errData.detail.map((d) => d.msg || JSON.stringify(d)).join('; ')
          : String(errData.detail);
      }
    } catch {
      // ignore json parse failure
    }
    throw new Error(message);
  }

  if (responseType === 'blob') {
    return res.blob();
  }
  return res.json();
}

const use = (real, fake) => (isMock ? fake() : real());

export async function downloadReportFile(inspectionId, format, filename) {
  const blob = await http(`/reports/${inspectionId}/export?format=${format}`, { responseType: 'blob' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export const api = {
  // Auth & Users
  login: (c) => use(() => http('/auth/login', { method: 'POST', body: c }), () => mock.login(c)),
  register: (u) => use(() => http('/auth/register', { method: 'POST', body: u }), () => mock.register(u)),
  logout: () => use(() => http('/auth/logout', { method: 'POST' }), () => Promise.resolve({ ok: true })),
  getMe: () => http('/auth/me'),
  updateProfile: (p) => http('/auth/me', { method: 'PATCH', body: p }),
  changePassword: (p) => http('/auth/change-password', { method: 'POST', body: p }),
  getUsers: () => use(() => http('/users'), mock.getUsers),
  updateUserRole: (id, p) => http(`/users/${id}/role`, { method: 'PATCH', body: p }),
  getRoles: () => http('/roles'),

  // Assets
  getAssets: () => use(() => http('/assets'), mock.getAssets),
  getAsset: (id) => use(() => http(`/assets/${id}`), () => mock.getAsset(id)),
  saveAsset: (a) =>
    use(
      () => http(a.id ? `/assets/${a.id}` : '/assets', { method: a.id ? 'PUT' : 'POST', body: a }),
      () => mock.saveAsset(a),
    ),
  deleteAsset: (id) => http(`/assets/${id}`, { method: 'DELETE' }),

  // Inspections & AI Analysis
  getInspections: () => use(() => http('/inspections'), mock.getInspections),
  getInspection: (id) => http(`/inspections/${id}`),
  createInspection: (i) => use(() => http('/inspections', { method: 'POST', body: i }), () => mock.createInspection(i)),
  uploadImages: (fd) => use(() => http('/images/upload', { method: 'POST', body: fd }), () => mock.uploadImages(fd)),
  getAnalysis: (id) => use(() => http(`/inspections/${id}/analysis`), () => mock.getAnalysis(id)),
  reanalyzeInspection: (id, params = {}) => {
    const qs = new URLSearchParams();
    if (params.px_per_mm) qs.set('px_per_mm', params.px_per_mm);
    if (params.shadow_reduction) qs.set('shadow_reduction', 'true');
    const q = qs.toString() ? `?${qs.toString()}` : '';
    return http(`/inspections/${id}/analyze${q}`, { method: 'POST' });
  },
  reviewInspection: (id, p) => http(`/inspections/${id}/review`, { method: 'POST', body: p }),

  // Mapping & History
  getMapGeoJson: (params = {}) => {
    const qs = new URLSearchParams();
    if (params.type) qs.set('type', params.type);
    if (params.severity_index !== '' && params.severity_index !== undefined) qs.set('severity_index', params.severity_index);
    if (params.region) qs.set('region', params.region);
    const q = qs.toString() ? `?${qs.toString()}` : '';
    return http(`/map/geojson${q}`);
  },
  getMapHotspots: () => http('/map/hotspots'),
  getMapRoutes: () => http('/map/routes'),
  getAssetHistory: (assetId) => http(`/history/${assetId}`),
  compareHistory: (payload) => http('/history/compare', { method: 'POST', body: payload }),

  // Maintenance & Work Orders
  getTasks: () => use(() => http('/maintenance/tasks'), mock.getTasks),
  createTask: (t) => http('/maintenance/tasks', { method: 'POST', body: t }),
  updateTask: (id, p) => use(() => http(`/maintenance/tasks/${id}`, { method: 'PATCH', body: p }), () => mock.updateTask(id, p)),
  deleteTask: (id) => http(`/maintenance/tasks/${id}`, { method: 'DELETE' }),
  getWorkOrders: () => http('/maintenance/work-orders'),
  createWorkOrder: (w) => http('/maintenance/work-orders', { method: 'POST', body: w }),
  updateWorkOrder: (id, p) => http(`/maintenance/work-orders/${id}`, { method: 'PATCH', body: p }),
  getMaintenanceRecommendations: () => http('/maintenance/recommendations'),

  // Reports & Notifications
  getReports: () => use(() => http('/reports'), mock.getReports),
  getReportDetail: (id) => http(`/reports/${id}`),
  getNotifications: () => use(() => http('/notifications'), mock.getNotifications),
  markRead: (id) => use(() => http(`/notifications/${id}/read`, { method: 'POST' }), () => mock.markRead(id)),

  // Admin, Models & Dashboard
  getDashboardSummary: () => http('/dashboard/summary'),
  getModels: () => http('/models'),
  registerModel: (m) => http('/models', { method: 'POST', body: m }),
  activateModel: (id) => http(`/models/${id}/activate`, { method: 'POST' }),
  getModelEvaluation: () => http('/models/evaluation'),
  getAuditLogs: (limit = 100) => http(`/admin/audit-logs?limit=${limit}`),
  getSystemHealth: () => http('/admin/health'),
};
