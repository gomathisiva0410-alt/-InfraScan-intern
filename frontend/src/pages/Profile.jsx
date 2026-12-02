import { useState } from 'react';
import { useAuth } from '../hooks/useAuth.jsx';
import { api, isMock } from '../services/api.js';
import { Card, Field, PageHead, ErrorBox } from '../components/ui.jsx';

const PERMS = {
  'Civil Engineer': [
    'Review AI damage analysis and crack measurements',
    'Confirm severity and request engineering review',
    'View reports, historical comparison and condition history',
  ],
  'Infrastructure Inspector': [
    'View assigned and pending inspections',
    'Capture or upload inspection images',
    'View detected defects and inspection history',
  ],
  'Maintenance Engineer': [
    'View maintenance priorities and assigned tasks',
    'Create work orders and update maintenance status',
    'Schedule follow-up inspections',
  ],
  'Infrastructure Manager': [
    'View infrastructure condition, damage trends and hotspots',
    'Track high-priority findings and maintenance progress',
    'View reports and export analytics',
  ],
  Administrator: [
    'Manage infrastructure records and user roles',
    'View model performance, audit logs and platform health',
    'Access all screens',
  ],
};

export default function Profile() {
  const { user, updateProfile } = useAuth();
  const [f, setF] = useState({ name: user.name || '', department: user.department || '' });
  const [err, setErr] = useState('');
  const [ok, setOk] = useState(false);

  const [pw, setPw] = useState({ current_password: '', new_password: '' });
  const [pwMsg, setPwMsg] = useState('');
  const [pwErr, setPwErr] = useState('');

  const save = async (e) => {
    e.preventDefault();
    setOk(false);
    setErr('');
    if (!f.name.trim()) {
      setErr('Full name is required.');
      return;
    }
    try {
      await updateProfile({ name: f.name.trim(), department: f.department.trim() });
      setOk(true);
    } catch (x) {
      setErr(x.message);
    }
  };

  const changePw = async (e) => {
    e.preventDefault();
    setPwMsg('');
    setPwErr('');
    if (pw.new_password.length < 6) {
      setPwErr('New password must be at least 6 characters.');
      return;
    }
    try {
      const res = await api.changePassword(pw);
      setPwMsg(res.message || 'Password updated.');
      setPw({ current_password: '', new_password: '' });
    } catch (x) {
      setPwErr(x.message);
    }
  };

  return (
    <>
      <PageHead title="User profile" sub="Your account, security and role permissions" />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Account">
          <form onSubmit={save} noValidate className="space-y-3">
            <Field label="Full name" error={err}>
              <input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
            </Field>
            <Field label="Email">
              <input className="input bg-slate-50" value={user.email || ''} readOnly />
            </Field>
            <Field label="Role">
              <input className="input bg-slate-50" value={user.role} readOnly />
            </Field>
            <Field label="Department">
              <input className="input" value={f.department} onChange={(e) => setF({ ...f, department: e.target.value })} />
            </Field>
            {ok && <p className="rounded bg-emerald-50 p-2 text-sm text-emerald-800">Profile saved.</p>}
            <button className="btn">Save profile</button>
          </form>
        </Card>

        <div className="space-y-4">
          <Card title={`What a ${user.role} can do`}>
            <ul className="list-disc space-y-1 pl-5 text-sm">
              {(PERMS[user.role] || []).map((p) => (
                <li key={p}>{p}</li>
              ))}
            </ul>
          </Card>

          {!isMock && (
            <Card title="Change password">
              <form onSubmit={changePw} className="space-y-3">
                {pwErr && <ErrorBox message={pwErr} />}
                {pwMsg && <p className="rounded bg-emerald-50 p-2 text-sm text-emerald-800">{pwMsg}</p>}
                <Field label="Current password">
                  <input type="password" className="input" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} />
                </Field>
                <Field label="New password">
                  <input type="password" className="input" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} />
                </Field>
                <button className="btn-ghost">Update password</button>
              </form>
            </Card>
          )}
        </div>
      </div>
    </>
  );
}
