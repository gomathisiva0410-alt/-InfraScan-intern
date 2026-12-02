import { useState } from 'react';
import { useAsync } from '../hooks/useAsync.js';
import { api, isMock, resolveApiUrl } from '../services/api.js';
import { Card, Loading, Empty, ErrorBox, PageHead, Badge, DemoTag, ChartCanvas } from '../components/ui.jsx';
import CrackSvg from '../components/CrackSvg.jsx';
import { SEV_CLS } from '../utils/helpers.js';
import { SEVERITIES } from '../utils/constants.js';

export default function History() {
  const [aid, setAid] = useState('INF-001');
  const { data, loading, error, reload } = useAsync(async () => {
    const [a, i] = await Promise.all([api.getAssets(), api.getInspections()]);
    let hist = null;
    if (!isMock) {
      hist = await api.getAssetHistory(aid).catch(() => null);
    }
    return { a, i, hist };
  }, [aid]);

  const [cmpResult, setCmpResult] = useState(null);
  const [cmpBusy, setCmpBusy] = useState(false);
  const [cmpErr, setCmpErr] = useState('');

  if (loading) return <Loading />;
  if (error) return <ErrorBox message={error} onRetry={reload} />;

  const rows = data.i
    .filter((x) => x.assetId === aid && x.status === 'Completed')
    .sort((a, b) => a.date.localeCompare(b.date));

  const timeline = data.hist?.timeline || [];
  const firstImg = timeline[0]?.overlayUrl || timeline[0]?.originalUrl;
  const lastImg = timeline[timeline.length - 1]?.overlayUrl || timeline[timeline.length - 1]?.originalUrl;

  const runCompare = async () => {
    setCmpBusy(true);
    setCmpErr('');
    try {
      const res = await api.compareHistory({ assetId: aid });
      setCmpResult(res);
    } catch (e) {
      setCmpErr(e.message);
    } finally {
      setCmpBusy(false);
    }
  };

  return (
    <>
      <PageHead title="Inspection history" sub="Previous inspections and damage progression">
        {isMock && <DemoTag text="Demo records" />}
        <select
          className="input w-auto"
          value={aid}
          onChange={(e) => {
            setAid(e.target.value);
            setCmpResult(null);
            setCmpErr('');
          }}
        >
          {data.a.map((a) => (
            <option key={a.id} value={a.id}>
              {a.id} · {a.name}
            </option>
          ))}
        </select>
      </PageHead>

      {!rows.length ? (
        <Empty text="No completed inspections for this asset." />
      ) : (
        <>
          <div className="grid gap-4 lg:grid-cols-2">
            <Card title="Severity trend">
              <ChartCanvas
                type="line"
                options={{
                  scales: {
                    y: {
                      min: 0,
                      max: 4,
                      ticks: {
                        stepSize: 1,
                        callback: (v) => ['None', 'Minor', 'Moderate', 'Severe', 'Critical'][v],
                      },
                    },
                  },
                  plugins: { legend: { display: false } },
                }}
                data={{
                  labels: rows.map((r) => r.date),
                  datasets: [
                    {
                      data: rows.map((r) => Math.max(0, SEVERITIES.indexOf(r.severity))),
                      borderColor: '#0f5c6e',
                      tension: 0.2,
                    },
                  ],
                }}
              />
            </Card>
            <Card title="Timeline">
              <table className="w-full">
                <thead>
                  <tr>
                    <th>Date</th>
                    <th>Inspection</th>
                    <th>Severity</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id} className="border-t">
                      <td>{r.date}</td>
                      <td>{r.id}</td>
                      <td>
                        <Badge cls={SEV_CLS[r.severity]}>{r.severity}</Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          </div>

          <Card
            title="Previous vs current image & crack progression"
            className="mt-4"
            right={
              !isMock && rows.length >= 2 ? (
                <button className="btn" disabled={cmpBusy} onClick={runCompare}>
                  {cmpBusy ? 'Aligning images…' : 'Run ORB image alignment & compare'}
                </button>
              ) : null
            }
          >
            {cmpErr && <ErrorBox message={cmpErr} />}
            <div className="grid max-w-3xl grid-cols-1 gap-3 md:grid-cols-3">
              <figure>
                {firstImg ? (
                  <img src={resolveApiUrl(firstImg)} alt="Previous inspection" className="aspect-[4/3] w-full rounded border bg-slate-900 object-contain" />
                ) : (
                  <CrackSvg scale={0.8} />
                )}
                <figcaption className="mt-1 text-center text-xs">
                  Previous · {rows[0].id} · {rows[0].date}
                </figcaption>
              </figure>
              <figure>
                {lastImg ? (
                  <img src={resolveApiUrl(lastImg)} alt="Current inspection" className="aspect-[4/3] w-full rounded border bg-slate-900 object-contain" />
                ) : (
                  <CrackSvg scale={1.1} />
                )}
                <figcaption className="mt-1 text-center text-xs">
                  Current · {rows[rows.length - 1].id} · {rows[rows.length - 1].date}
                </figcaption>
              </figure>
              {cmpResult?.diffOverlayUrl && (
                <figure>
                  <img src={resolveApiUrl(cmpResult.diffOverlayUrl)} alt="Progression diff overlay" className="aspect-[4/3] w-full rounded border bg-slate-900 object-contain" />
                  <figcaption className="mt-1 text-center text-xs">
                    Aligned diff (red=new, yellow=persistent, green=previous)
                  </figcaption>
                </figure>
              )}
            </div>

            {cmpResult && (
              <div className="mt-3 rounded border border-slate-200 bg-slate-50 p-3 text-xs">
                <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
                  <div>Alignment: <b>{cmpResult.alignment_method}</b> (score {cmpResult.alignment_score})</div>
                  <div>Density delta: <b>{cmpResult.density_delta_pct}%</b></div>
                  <div>Length delta: <b>{cmpResult.length_delta_px} px</b></div>
                  <div>Status: <b>{cmpResult.progression_status}</b></div>
                </div>
                <p className="mt-2 text-slate-600">{cmpResult.severity_change} — {cmpResult.note}</p>
              </div>
            )}

            <p className="mt-2 text-xs text-slate-500">
              Reliable physical progression measurement requires comparable image viewpoints, calibrated scale, and image registration.
            </p>
          </Card>
        </>
      )}
    </>
  );
}
