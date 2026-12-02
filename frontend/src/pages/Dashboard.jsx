import { Link } from 'react-router-dom';
import { useAsync } from '../hooks/useAsync.js';
import { useAuth } from '../hooks/useAuth.jsx';
import { api, isMock } from '../services/api.js';
import { Card, Loading, ErrorBox, PageHead, DemoTag, Badge, ChartCanvas, Empty } from '../components/ui.jsx';
import { SEV_CLS, STATUS_CLS, PRI_CLS } from '../utils/helpers.js';
import { SEVERITIES, PRIORITIES } from '../utils/constants.js';

const Stats = ({ items }) => (
  <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
    {items.map(([l, v]) => (
      <div key={l} className="rounded-lg border border-slate-200 border-l-4 border-l-survey bg-white p-3">
        <div className="text-2xl font-semibold">{v}</div>
        <div className="text-xs text-slate-500">{l}</div>
      </div>
    ))}
  </div>
);

const InspTable = ({ rows, action }) =>
  !rows.length ? (
    <Empty text="No inspections here." />
  ) : (
    <div className="overflow-x-auto">
      <table className="w-full">
        <thead>
          <tr>
            <th>ID</th>
            <th>Infrastructure</th>
            <th>Date</th>
            <th>Status</th>
            <th>Severity</th>
            <th>Defects</th>
            {action && <th></th>}
          </tr>
        </thead>
        <tbody>
          {rows.map((x) => (
            <tr key={x.id} className="border-t">
              <td>
                <Link className="text-steel underline" to={`/inspections/${x.id}`}>
                  {x.id}
                </Link>
              </td>
              <td>{x.assetId}</td>
              <td>{x.date}</td>
              <td>
                <Badge cls={STATUS_CLS[x.status]}>{x.status}</Badge>
              </td>
              <td>
                <Badge cls={SEV_CLS[x.severity]}>{x.severity}</Badge>
              </td>
              <td>{x.defects}</td>
              {action && (
                <td>
                  <Link className="btn-ghost" to={action[0]}>
                    {action[1]}
                  </Link>
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );

export default function Dashboard() {
  const { user } = useAuth();
  const canReadMaintenance = ['Civil Engineer', 'Maintenance Engineer', 'Infrastructure Manager', 'Administrator'].includes(user.role);
  const { data, loading, error, reload } = useAsync(async () => {
    const [a, i, t, u] = await Promise.all([
      api.getAssets(),
      api.getInspections(),
      canReadMaintenance ? api.getTasks() : Promise.resolve([]),
      api.getUsers(),
    ]);
    let adminData = null;
    if (!isMock && user.role === 'Administrator') {
      const [models, health, logs] = await Promise.all([
        api.getModels(),
        api.getSystemHealth(),
        api.getAuditLogs(10),
      ]);
      adminData = { models, health, logs };
    }
    return { a, i, t, u, adminData };
  }, [user.role, canReadMaintenance]);

  if (loading) return <Loading />;
  if (error) return <ErrorBox message={error} onRetry={reload} />;

  const { a, i, t, u, adminData } = data;
  const role = user.role;
  const done = i.filter((x) => x.status === 'Completed');
  const pend = i.filter((x) => x.status !== 'Completed');
  const idx = (x) => SEVERITIES.indexOf(x.severity);
  const sum = (k) => i.reduce((s, x) => s + (x[k] || 0), 0);

  const byMonth = (rows, fn) => {
    const m = {};
    rows.forEach((r) => {
      const key = (r.date || '').slice(0, 7);
      if (key) (m[key] = m[key] || []).push(r);
    });
    const ks = Object.keys(m).sort();
    return { labels: ks, values: ks.map((k) => fn(m[k])) };
  };

  const cond = byMonth(done, (r) => +(r.reduce((s, x) => s + Math.max(0, idx(x)), 0) / r.length).toFixed(2));
  const trend = byMonth(
    done.filter((x) => idx(x) >= 2),
    (r) => r.length,
  );

  const sevChart = (
    <Card title="Damage severity distribution">
      <ChartCanvas
        type="bar"
        options={{ plugins: { legend: { display: false } } }}
        data={{
          labels: ['None', 'Minor', 'Moderate', 'Severe', 'Critical'],
          datasets: [{ data: SEVERITIES.map((s) => i.filter((x) => x.severity === s).length), backgroundColor: '#0f5c6e' }],
        }}
      />
    </Card>
  );

  const taskBy = (k, vals) => vals.map((v) => t.filter((x) => x[k] === v).length);
  const maint = (
    <Card title="Maintenance progress">
      <ChartCanvas
        type="bar"
        options={{ indexAxis: 'y', plugins: { legend: { display: false } } }}
        data={{
          labels: ['Open', 'Assigned', 'In Progress', 'Completed'],
          datasets: [{ data: taskBy('status', ['Open', 'Assigned', 'In Progress', 'Completed']), backgroundColor: '#16232e' }],
        }}
      />
    </Card>
  );

  const latest = (aid) => done.filter((x) => x.assetId === aid).sort((p, q) => q.date.localeCompare(p.date))[0];
  const hot = a.filter((x) => {
    const l = latest(x.id);
    return l && idx(l) >= 2;
  });
  const hi = i.filter((x) => ['High Priority', 'Urgent Engineering Review'].includes(x.priority));
  const latestDone = done[0] || i[0];

  let head;
  let body;
  if (role === 'Infrastructure Inspector') {
    head = 'Inspector dashboard';
    body = (
      <>
        <Stats
          items={[
            ['Assigned inspections', i.filter((x) => ['Assigned', 'In Progress'].includes(x.status)).length],
            ['Pending inspections', pend.length],
            ['Uploaded images', sum('images')],
            ['Detected defects', sum('defects')],
            ['Completed inspections', done.length],
          ]}
        />
        <Card className="mt-4" title="Assigned and pending inspections">
          <InspTable rows={pend} action={['/upload', 'Upload images']} />
        </Card>
        <Card className="mt-4" title="Inspection history">
          <InspTable rows={done} />
        </Card>
      </>
    );
  } else if (role === 'Civil Engineer') {
    const conf = done.filter((x) => x.confidence !== null && x.confidence !== undefined);
    head = 'Civil engineer dashboard';
    body = (
      <>
        <Stats
          items={[
            ['Inspections analysed', done.length],
            ['Calibrated AI confidence', conf.length ? `${Math.round((conf.reduce((s, x) => s + x.confidence, 0) / conf.length) * 100)}%` : 'N/A (CV)'],
            ['Severe or critical findings', i.filter((x) => idx(x) >= 3).length],
            ['Awaiting engineer review', i.filter((x) => x.status === 'Pending Review').length],
            ['Reports available', i.filter((x) => x.status !== 'Assigned').length],
          ]}
        />
        <div className="mt-4 grid gap-4 lg:grid-cols-3">
          {sevChart}
          <Card title="Infrastructure condition history (0 none – 4 critical)">
            <ChartCanvas
              type="line"
              options={{ plugins: { legend: { display: false } }, scales: { y: { min: 0, max: 4 } } }}
              data={{ labels: cond.labels, datasets: [{ data: cond.values, borderColor: '#e8a317', tension: 0.3 }] }}
            />
          </Card>
          <Card title="Latest analysis summary">
            {latestDone ? (
              <>
                <p className="text-sm">
                  {latestDone.id} ({latestDone.assetId}): <b>{latestDone.severity}</b> · {latestDone.defects} crack region(s).
                </p>
                <p className="mt-1 text-xs text-slate-500">Model: {latestDone.modelVersion || 'classical-cv-0.1'}</p>
                <Link to={`/results/${latestDone.id}`} className="btn mt-3">
                  Open damage analysis
                </Link>
              </>
            ) : (
              <Empty />
            )}
          </Card>
        </div>
        <Card className="mt-4" title="Recent inspections">
          <InspTable rows={i.slice(0, 6)} />
        </Card>
      </>
    );
  } else if (role === 'Maintenance Engineer') {
    head = 'Maintenance dashboard';
    body = (
      <>
        <Stats
          items={[
            ['Open tasks', t.filter((x) => x.status === 'Open').length],
            ['Assigned', t.filter((x) => x.status === 'Assigned').length],
            ['In progress', t.filter((x) => x.status === 'In Progress').length],
            ['Urgent engineering review', t.filter((x) => x.priority === PRIORITIES[4]).length],
            ['Follow-up inspections', t.filter((x) => x.followUp).length],
          ]}
        />
        <div className="mt-4 grid gap-4 lg:grid-cols-2">
          {maint}
          <Card title="Tasks by priority">
            <ChartCanvas
              type="bar"
              options={{ plugins: { legend: { display: false } } }}
              data={{ labels: ['Routine', 'Low', 'Medium', 'High', 'Urgent'], datasets: [{ data: taskBy('priority', PRIORITIES), backgroundColor: '#0f5c6e' }] }}
            />
          </Card>
        </div>
        <Card className="mt-4" title="My maintenance tasks" right={<Link className="btn-ghost" to="/maintenance">Open maintenance</Link>}>
          <table className="w-full">
            <thead>
              <tr>
                <th>Task</th>
                <th>Asset</th>
                <th>Priority</th>
                <th>Due</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {t.map((x) => (
                <tr key={x.id} className="border-t">
                  <td>{x.title}</td>
                  <td>{x.assetId}</td>
                  <td>
                    <Badge cls={PRI_CLS[x.priority]}>{x.priority}</Badge>
                  </td>
                  <td>{x.due}</td>
                  <td>{x.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </>
    );
  } else if (role === 'Infrastructure Manager') {
    head = 'Infrastructure manager dashboard';
    body = (
      <>
        <Stats
          items={[
            ['Total infrastructure assets', a.length],
            ['Total inspections', i.length],
            ['Damaged assets', new Set(done.filter((x) => idx(x) >= 2).map((x) => x.assetId)).size],
            ['High-priority findings', hi.length],
            ['Open maintenance tasks', t.filter((x) => x.status !== 'Completed').length],
          ]}
        />
        <div className="mt-4 grid gap-4 lg:grid-cols-3">
          {maint}
          <Card title="Damage trends (moderate or worse per month)">
            <ChartCanvas
              type="line"
              options={{ plugins: { legend: { display: false } } }}
              data={{ labels: trend.labels, datasets: [{ data: trend.values, borderColor: '#dc2626', tension: 0.3 }] }}
            />
          </Card>
          <Card title="Geographic hotspots" right={<Link className="btn-ghost" to="/map">Open map</Link>}>
            {hot.length ? (
              <ul className="space-y-1 text-sm">
                {hot.map((x) => (
                  <li key={x.id}>
                    {x.name} <Badge cls={SEV_CLS[latest(x.id).severity]}>{latest(x.id).severity}</Badge>
                  </li>
                ))}
              </ul>
            ) : (
              <Empty />
            )}
          </Card>
        </div>
      </>
    );
  } else {
    head = 'Administrator dashboard';
    body = (
      <>
        <Stats
          items={[
            ['Infrastructure records', a.length],
            ['Inspections', i.length],
            ['Registered users', u.length],
            ['Maintenance tasks', t.length],
            ['Platform status', adminData?.health?.status || 'healthy'],
          ]}
        />
        <div className="mt-4 grid gap-4 lg:grid-cols-2">
          <Card title="User management" right={<Link className="btn-ghost" to="/models">Manage roles</Link>}>
            <ul className="text-sm">
              {u.slice(0, 6).map((x) => (
                <li key={x.email || x.name} className="flex justify-between border-t py-1">
                  <span>{x.name}</span>
                  <span className="text-slate-500">{x.role}</span>
                </li>
              ))}
            </ul>
          </Card>
          <Card title="Infrastructure records" right={<Link className="btn-ghost" to="/assets">Manage</Link>}>
            <p className="text-sm">
              {a.length} assets registered across {new Set(a.map((x) => x.type)).size} infrastructure types.
            </p>
          </Card>
          <Card title="AI models & capabilities" right={<Link className="btn-ghost" to="/models">Model registry</Link>}>
            {adminData?.models ? (
              <ul className="space-y-1 text-xs">
                {adminData.models.models.map((m) => (
                  <li key={m.id} className="flex justify-between border-t py-1">
                    <span>{m.name} ({m.version})</span>
                    <Badge cls={m.isActive ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-100 text-slate-700'}>
                      {m.isActive ? 'Active' : m.status}
                    </Badge>
                  </li>
                ))}
              </ul>
            ) : (
              <Empty />
            )}
          </Card>
          <Card title="Recent audit logs & platform health" right={<Link className="btn-ghost" to="/models">Full console</Link>}>
            {adminData?.health && (
              <p className="mb-2 text-xs text-slate-600">
                DB: <b>{adminData.health.databaseBackend}</b> · Images: <b>{adminData.health.counts.uploadedImages}</b> · Analyses: <b>{adminData.health.counts.analyses}</b>
              </p>
            )}
            {adminData?.logs?.length ? (
              <ul className="space-y-1 text-xs">
                {adminData.logs.slice(0, 5).map((l) => (
                  <li key={l.id} className="flex justify-between border-t py-1">
                    <span>{l.action} ({l.resourceType})</span>
                    <span className="text-slate-500">{l.userEmail || 'system'}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <Empty text="No audit events yet." />
            )}
          </Card>
        </div>
      </>
    );
  }

  return (
    <>
      <PageHead title={head} sub="Infrastructure inspection overview">
        {isMock && <DemoTag />}
      </PageHead>
      {body}
    </>
  );
}
