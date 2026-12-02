import { useState } from 'react';
import { Plus } from 'lucide-react';
import { useAsync } from '../hooks/useAsync.js';
import { api, isMock } from '../services/api.js';
import { Card, Loading, Empty, ErrorBox, PageHead, Badge, DemoTag, EngineerNotice, Modal, Field } from '../components/ui.jsx';
import { PRI_CLS } from '../utils/helpers.js';
import { PRIORITIES } from '../utils/constants.js';

export default function Maintenance() {
  const { data, loading, error, reload } = useAsync(async () => {
    const [tasks, assets, users] = await Promise.all([api.getTasks(), api.getAssets(), api.getUsers()]);
    let workOrders = [];
    let recs = [];
    if (!isMock) {
      [workOrders, recs] = await Promise.all([
        api.getWorkOrders().catch(() => []),
        api.getMaintenanceRecommendations().catch(() => []),
      ]);
    }
    return { tasks, assets, users, workOrders, recs };
  }, []);

  const [showNew, setShowNew] = useState(false);
  const [woTask, setWoTask] = useState(null);
  const [tf, setTf] = useState({ assetId: '', title: '', priority: PRIORITIES[2], assignee: 'M. Arun', due: '2026-12-30', followUp: '', review: false });
  const [wf, setWf] = useState({ scope_of_work: '', assigned_team: 'Field Repair Crew', estimated_cost: '' });
  const [msg, setMsg] = useState('');

  if (loading) return <Loading />;
  if (error) return <ErrorBox message={error} onRetry={reload} />;

  const { tasks, assets, users, workOrders, recs } = data;

  const upd = async (id, status) => {
    await api.updateTask(id, { status });
    reload();
  };

  const saveTask = async (e) => {
    e.preventDefault();
    setMsg('');
    if (!tf.assetId || !tf.title.trim() || !tf.due) {
      setMsg('Asset, title, and due date are required.');
      return;
    }
    try {
      await api.createTask(tf);
      setShowNew(false);
      setTf({ assetId: '', title: '', priority: PRIORITIES[2], assignee: 'M. Arun', due: '2026-12-30', followUp: '', review: false });
      reload();
    } catch (err) {
      setMsg(err.message);
    }
  };

  const saveWorkOrder = async (e) => {
    e.preventDefault();
    setMsg('');
    if (!wf.scope_of_work.trim()) {
      setMsg('Scope of work is required.');
      return;
    }
    try {
      await api.createWorkOrder({
        task_id: woTask.id,
        scope_of_work: wf.scope_of_work,
        assigned_team: wf.assigned_team,
        estimated_cost: wf.estimated_cost ? Number(wf.estimated_cost) : null,
      });
      setWoTask(null);
      setWf({ scope_of_work: '', assigned_team: 'Field Repair Crew', estimated_cost: '' });
      reload();
    } catch (err) {
      setMsg(err.message);
    }
  };

  const createFromRec = async (r) => {
    await api.createTask({
      assetId: r.assetId,
      inspectionId: r.inspectionId,
      title: r.recommendedTitle,
      priority: r.suggestedPriority === '—' ? 'Medium Priority' : r.suggestedPriority,
      assignee: 'M. Arun',
      due: '2026-12-20',
      review: r.reviewRequired,
    });
    reload();
  };

  return (
    <>
      <PageHead title="Maintenance priorities" sub="Tasks and work orders derived from inspection findings">
        {isMock && <DemoTag />}
        {!isMock && (
          <button className="btn" onClick={() => setShowNew(true)}>
            <Plus className="h-4 w-4" />
            New maintenance task
          </button>
        )}
      </PageHead>

      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-5">
        {PRIORITIES.map((p) => (
          <div key={p} className="rounded-lg border border-slate-200 bg-white p-3">
            <Badge cls={PRI_CLS[p]}>{p}</Badge>
            <div className="mt-1 text-2xl font-semibold">{tasks.filter((t) => t.priority === p).length}</div>
          </div>
        ))}
      </div>

      {recs.length > 0 && (
        <Card title="Recommended maintenance actions (from recent inspections)" className="mb-4">
          <ul className="space-y-2 text-sm">
            {recs.map((r) => (
              <li key={r.inspectionId} className="flex flex-wrap items-center justify-between gap-2 border-t pt-2 first:border-t-0 first:pt-0">
                <span>
                  <b>{r.assetId}</b> ({r.inspectionId}): {r.recommendedTitle} — <Badge cls={PRI_CLS[r.suggestedPriority]}>{r.suggestedPriority}</Badge>
                </span>
                <button className="btn-ghost text-xs" onClick={() => createFromRec(r)}>
                  Create task
                </button>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Card title="Assigned maintenance tasks">
        {!tasks.length ? (
          <Empty />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr>
                  <th>Task</th>
                  <th>Asset</th>
                  <th>Priority</th>
                  <th>Assignee</th>
                  <th>Due</th>
                  <th>Follow-up</th>
                  <th>Status</th>
                  {!isMock && <th></th>}
                </tr>
              </thead>
              <tbody>
                {tasks.map((t) => (
                  <tr key={t.id} className="border-t align-top">
                    <td>
                      {t.title}
                      {t.review && <div className="text-xs text-red-700">Qualified engineering review required</div>}
                    </td>
                    <td>{t.assetId}</td>
                    <td>
                      <Badge cls={PRI_CLS[t.priority]}>{t.priority}</Badge>
                    </td>
                    <td>{t.assignee}</td>
                    <td>{t.due}</td>
                    <td>{t.followUp || '—'}</td>
                    <td>
                      <select className="input w-auto" value={t.status} onChange={(e) => upd(t.id, e.target.value)}>
                        {['Open', 'Assigned', 'In Progress', 'Completed'].map((s) => (
                          <option key={s}>{s}</option>
                        ))}
                      </select>
                    </td>
                    {!isMock && (
                      <td>
                        <button className="btn-ghost text-xs" onClick={() => setWoTask(t)}>
                          Work order
                        </button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {!isMock && (
        <Card title="Work orders" className="mt-4">
          {!workOrders.length ? (
            <Empty text="No work orders issued yet." />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr>
                    <th>Code</th>
                    <th>Task</th>
                    <th>Asset</th>
                    <th>Team</th>
                    <th>Scope</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {workOrders.map((w) => (
                    <tr key={w.id} className="border-t">
                      <td>{w.workOrderCode}</td>
                      <td>{w.taskId}</td>
                      <td>{w.assetId}</td>
                      <td>{w.assignedTeam}</td>
                      <td>{w.scopeOfWork}</td>
                      <td>
                        <select
                          className="input w-auto"
                          value={w.status}
                          onChange={async (e) => {
                            await api.updateWorkOrder(w.id, { status: e.target.value });
                            reload();
                          }}
                        >
                          {['Issued', 'In Progress', 'Completed'].map((s) => (
                            <option key={s}>{s}</option>
                          ))}
                        </select>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}

      <div className="mt-4">
        <EngineerNotice />
      </div>

      {showNew && (
        <Modal title="New maintenance task" onClose={() => setShowNew(false)}>
          <form onSubmit={saveTask} className="space-y-3">
            {msg && <ErrorBox message={msg} />}
            <Field label="Infrastructure asset">
              <select className="input" value={tf.assetId} onChange={(e) => setTf({ ...tf, assetId: e.target.value })}>
                <option value="">Select…</option>
                {assets.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.id} · {a.name}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Task title">
              <input className="input" value={tf.title} onChange={(e) => setTf({ ...tf, title: e.target.value })} />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Priority">
                <select className="input" value={tf.priority} onChange={(e) => setTf({ ...tf, priority: e.target.value })}>
                  {PRIORITIES.map((p) => (
                    <option key={p}>{p}</option>
                  ))}
                </select>
              </Field>
              <Field label="Assignee">
                <select className="input" value={tf.assignee} onChange={(e) => setTf({ ...tf, assignee: e.target.value })}>
                  <option value="Unassigned">Unassigned</option>
                  {users.map((u) => (
                    <option key={u.email || u.name}>{u.name}</option>
                  ))}
                </select>
              </Field>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Due date">
                <input type="date" className="input" value={tf.due} onChange={(e) => setTf({ ...tf, due: e.target.value })} />
              </Field>
              <Field label="Follow-up inspection date">
                <input type="date" className="input" value={tf.followUp} onChange={(e) => setTf({ ...tf, followUp: e.target.value })} />
              </Field>
            </div>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={tf.review} onChange={(e) => setTf({ ...tf, review: e.target.checked })} />
              Requires qualified engineering review
            </label>
            <div className="flex justify-end gap-2">
              <button type="button" className="btn-ghost" onClick={() => setShowNew(false)}>
                Cancel
              </button>
              <button className="btn">Create task</button>
            </div>
          </form>
        </Modal>
      )}

      {woTask && (
        <Modal title={`Issue work order for ${woTask.id}`} onClose={() => setWoTask(null)}>
          <form onSubmit={saveWorkOrder} className="space-y-3">
            {msg && <ErrorBox message={msg} />}
            <Field label="Scope of work">
              <textarea className="input" rows={3} value={wf.scope_of_work} onChange={(e) => setWf({ ...wf, scope_of_work: e.target.value })} />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Assigned team">
                <input className="input" value={wf.assigned_team} onChange={(e) => setWf({ ...wf, assigned_team: e.target.value })} />
              </Field>
              <Field label="Estimated cost">
                <input type="number" className="input" value={wf.estimated_cost} onChange={(e) => setWf({ ...wf, estimated_cost: e.target.value })} />
              </Field>
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" className="btn-ghost" onClick={() => setWoTask(null)}>
                Cancel
              </button>
              <button className="btn">Issue work order</button>
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}
