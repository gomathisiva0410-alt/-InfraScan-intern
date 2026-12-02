import { useState } from 'react';
import { useAsync } from '../hooks/useAsync.js';
import { useAuth } from '../hooks/useAuth.jsx';
import { api } from '../services/api.js';
import { Card, Loading, ErrorBox, PageHead, Badge } from '../components/ui.jsx';
import { ROLES } from '../utils/constants.js';

export default function ModelsAdmin() {
  const { user } = useAuth();
  const isAdmin = user.role === 'Administrator';
  const { data, loading, error, reload } = useAsync(async () => {
    const [models, evalInfo, health, users] = await Promise.all([
      api.getModels(),
      api.getModelEvaluation(),
      api.getSystemHealth(),
      api.getUsers(),
    ]);
    const logs = ['Administrator', 'Infrastructure Manager'].includes(user.role)
      ? await api.getAuditLogs(40).catch(() => [])
      : [];
    return { models, evalInfo, health, users, logs };
  }, [user.role]);

  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');

  if (loading) return <Loading />;
  if (error) return <ErrorBox message={error} onRetry={reload} />;

  const { models, evalInfo, health, users, logs } = data;

  const activate = async (m) => {
    setMsg('');
    setErr('');
    try {
      await api.activateModel(m.id);
      setMsg(`Activated ${m.version}`);
      reload();
    } catch (e) {
      setErr(e.message);
    }
  };

  const changeUserRole = async (u, role) => {
    setMsg('');
    setErr('');
    try {
      await api.updateUserRole(u.id, { role });
      setMsg(`Updated ${u.email} role to ${role}`);
      reload();
    } catch (e) {
      setErr(e.message);
    }
  };

  return (
    <>
      <PageHead title="AI Models, Evaluation & Platform Administration" sub="Modules 11, 12, 13, 17, 21 & 22" />
      {msg && <p className="mb-3 rounded bg-emerald-50 p-2 text-sm text-emerald-800">{msg}</p>}
      {err && <div className="mb-3"><ErrorBox message={err} /></div>}

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Platform Health">
          <dl className="grid grid-cols-2 gap-1 text-sm">
            <dt className="text-slate-500">API status</dt><dd><Badge cls="bg-emerald-100 text-emerald-800">{health.status}</Badge></dd>
            <dt className="text-slate-500">Database backend</dt><dd>{health.databaseBackend}</dd>
            <dt className="text-slate-500">PostGIS</dt><dd>{health.postgisVersion || 'WKT fallback (SQLite dev)'}</dd>
            <dt className="text-slate-500">Assets / Inspections</dt><dd>{health.counts.assets} / {health.counts.inspections}</dd>
            <dt className="text-slate-500">Images / Analyses</dt><dd>{health.counts.uploadedImages} / {health.counts.analyses}</dd>
            <dt className="text-slate-500">Storage used</dt><dd>{Math.round((health.storageBytes || 0) / 1024)} KB</dd>
          </dl>
        </Card>

        <Card title="Deep Learning Capabilities" className="lg:col-span-2">
          <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-3">
            {Object.entries(models.capabilities || {})
              .filter(([k]) => !['weights_dir', 'active_baseline'].includes(k))
              .map(([k, v]) => (
                <div key={k} className="rounded border border-slate-200 p-2">
                  <div className="font-semibold">{k}</div>
                  <Badge cls={v.available ? 'bg-emerald-100 text-emerald-800' : 'bg-amber-100 text-amber-900'}>
                    {v.available ? 'Weights loaded' : 'Awaiting trained weights'}
                  </Badge>
                </div>
              ))}
          </div>
          <p className="mt-2 text-xs text-slate-500">
            Active baseline: <b>{models.capabilities?.active_baseline}</b>. Place trained <code>.pt</code>/<code>.onnx</code> files in <code>backend/weights/</code> or run <code>ml/train_models.py</code>.
          </p>
        </Card>
      </div>

      <Card title="Model Versioning & Registry (Module 21)" className="mt-4">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr>
                <th>Model</th>
                <th>Version</th>
                <th>Task</th>
                <th>Architecture</th>
                <th>Dataset</th>
                <th>Weights</th>
                <th>Status</th>
                {isAdmin && <th></th>}
              </tr>
            </thead>
            <tbody>
              {models.models.map((m) => (
                <tr key={m.id} className="border-t">
                  <td className="font-medium">{m.name}</td>
                  <td><code>{m.version}</code></td>
                  <td>{m.taskType}</td>
                  <td>{m.architecture}</td>
                  <td>{m.datasetName}</td>
                  <td>{m.weightsAvailable ? 'Present' : 'Not present'}</td>
                  <td>
                    <Badge cls={m.isActive ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-100 text-slate-700'}>
                      {m.isActive ? 'Active' : m.status}
                    </Badge>
                  </td>
                  {isAdmin && (
                    <td>
                      <button
                        className="btn-ghost text-xs"
                        disabled={m.isActive || !m.weightsAvailable}
                        onClick={() => activate(m)}
                      >
                        Activate
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card title="Recommended Datasets & Evaluation Status (Module 13)" className="mt-4">
        <p className="mb-2 text-xs text-slate-600">{evalInfo.note}</p>
        <div className="grid gap-2 md:grid-cols-4">
          {evalInfo.recommendedDatasets.map((d) => (
            <div key={d.name} className="rounded border border-slate-200 p-2 text-xs">
              <div className="font-semibold">{d.name}</div>
              <div className="text-slate-500">{d.task}</div>
            </div>
          ))}
        </div>
      </Card>

      {isAdmin && (
        <Card title="User Role Management (Module 1)" className="mt-4">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Email</th>
                  <th>Department</th>
                  <th>Role</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => (
                  <tr key={u.id} className="border-t">
                    <td>{u.name}</td>
                    <td>{u.email}</td>
                    <td>{u.department || '—'}</td>
                    <td>
                      <select
                        className="input w-auto"
                        value={u.role}
                        onChange={(e) => changeUserRole(u, e.target.value)}
                      >
                        {ROLES.map((r) => (
                          <option key={r}>{r}</option>
                        ))}
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {logs.length > 0 && (
        <Card title="Audit Trail (Modules 1 & 17)" className="mt-4">
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr>
                  <th>Timestamp</th>
                  <th>User</th>
                  <th>Role</th>
                  <th>Action</th>
                  <th>Resource</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((l) => (
                  <tr key={l.id} className="border-t">
                    <td>{l.createdAt}</td>
                    <td>{l.userEmail || 'anonymous'}</td>
                    <td>{l.userRole || '—'}</td>
                    <td className="font-medium">{l.action}</td>
                    <td>{l.resourceType} {l.resourceId}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </>
  );
}
