import { useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import { useAsync } from '../hooks/useAsync.js';
import { api, resolveApiUrl } from '../services/api.js';
import { Card, Loading, ErrorBox, PageHead, Badge, DemoTag, EngineerNotice } from '../components/ui.jsx';
import CrackSvg from '../components/CrackSvg.jsx';
import { SEV_CLS, PRI_CLS } from '../utils/helpers.js';

export default function Results() {
  const { id = 'INS-2026-001' } = useParams();
  const { data, loading, error, reload } = useAsync(() => api.getAnalysis(id), [id]);
  const [reviewMsg, setReviewMsg] = useState('');
  const [notes, setNotes] = useState('');
  const [pxPerMm, setPxPerMm] = useState('');
  const [shadowRed, setShadowRed] = useState(false);
  const [busy, setBusy] = useState(false);

  if (loading) return <Loading />;
  if (error) return <ErrorBox message={error} onRetry={reload} />;

  const cracks = data.cracks || [];
  const c = cracks[0] || null;
  const unit = data.calibrated ? 'mm' : 'px';
  const imgs = data.images || null;

  const steps = [
    ['Original image', 'original', imgs?.originalUrl],
    ['Preprocessed image', 'pre', imgs?.preprocessedUrl],
    ['Crack bounding boxes', 'detect', imgs?.overlayUrl],
    ['Segmentation mask', 'mask', imgs?.maskUrl],
    ['Damage assessment', 'heat', imgs?.heatmapUrl],
  ];

  const handleReview = async (statusText) => {
    setBusy(true);
    setReviewMsg('');
    try {
      await api.reviewInspection(data.inspectionId, { review_status: statusText, notes });
      setReviewMsg(`Saved: ${statusText}`);
      reload();
    } catch (e) {
      setReviewMsg(`Error: ${e.message}`);
    } finally {
      setBusy(false);
    }
  };

  const handleReanalyze = async () => {
    setBusy(true);
    setReviewMsg('');
    try {
      const val = pxPerMm ? Number(pxPerMm) : undefined;
      await api.reanalyzeInspection(data.inspectionId, {
        px_per_mm: val && val > 0 ? val : undefined,
        shadow_reduction: shadowRed,
      });
      setReviewMsg('Re-analysis completed.');
      reload();
    } catch (e) {
      setReviewMsg(`Error: ${e.message}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <PageHead title="Damage analysis" sub={`Inspection ${data.inspectionId} · model ${data.modelVersion}`}>
        {data.sample && <DemoTag text="Sample results, not real AI output" />}
        <Link to={`/inspections/${data.inspectionId}`} className="btn-ghost">
          Inspection
        </Link>
      </PageHead>

      <Card title="Comparison view: Original ↔ Preprocessed ↔ Crack detection ↔ Segmentation mask ↔ Response heatmap">
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
          {steps.map(([label, mode, url], i) => (
            <figure key={mode}>
              {url ? (
                <img
                  src={resolveApiUrl(url)}
                  alt={`${label} for ${data.inspectionId}`}
                  className="aspect-[4/3] w-full rounded border border-slate-200 bg-slate-900 object-contain"
                />
              ) : (
                <CrackSvg mode={mode} />
              )}
              <figcaption className="mt-1 text-center text-xs text-slate-600">
                {i + 1}. {label}
                {mode === 'heat' && ` (${data.explainabilityMethod || 'response map'})`}
              </figcaption>
            </figure>
          ))}
        </div>
        {data.quality && (
          <div className="mt-3 flex flex-wrap gap-3 border-t pt-3 text-xs text-slate-600">
            <span>Resolution: <b>{data.quality.width}×{data.quality.height}</b></span>
            <span>Blur score: <b>{data.quality.blurScore}</b></span>
            <span>Brightness: <b>{data.quality.brightness}</b></span>
            <span>Quality check: <b className={data.quality.passed ? 'text-emerald-700' : 'text-amber-700'}>{data.quality.passed ? 'Passed' : data.quality.issues.join('; ')}</b></span>
          </div>
        )}
      </Card>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card title={`Crack measurements (${cracks.length} region${cracks.length === 1 ? '' : 's'})`}>
          {c ? (
            <table className="w-full text-sm">
              <tbody>
                {[
                  ['Primary type', c.type],
                  ['Length', `${data.calibrated ? c.lengthMm : c.lengthPx} ${unit}`],
                  ['Average width', `${data.calibrated ? c.avgWidthMm : c.avgWidthPx} ${unit}`],
                  ['Maximum width', `${data.calibrated ? c.maxWidthMm : c.maxWidthPx} ${unit}`],
                  ['Area', `${data.calibrated ? c.areaMm2 : c.areaPx} ${unit}²`],
                  ['Orientation', `${c.orientationDeg}°`],
                  ['Branch points', c.branchPoints ?? 0],
                  ['Crack density', `${data.crackDensityPct}%`],
                ].map(([k, v]) => (
                  <tr key={k} className="border-t">
                    <td className="text-slate-500">{k}</td>
                    <td>{v}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="text-sm text-slate-500">No crack structures detected in this image.</p>
          )}
          {!data.calibrated && (
            <p className="mt-2 text-xs text-slate-500">
              No scale calibration supplied, so values are reported in pixels rather than physical mm.
            </p>
          )}
          <div className="mt-3 border-t pt-3">
            <div className="flex flex-wrap items-center gap-2">
              <input
                type="number"
                step="0.1"
                min="0.1"
                placeholder="Scale (px/mm)"
                className="input w-32"
                value={pxPerMm}
                onChange={(e) => setPxPerMm(e.target.value)}
              />
              <label className="flex items-center gap-1 text-xs">
                <input type="checkbox" checked={shadowRed} onChange={(e) => setShadowRed(e.target.checked)} />
                Shadow reduction
              </label>
              <button type="button" className="btn-ghost text-xs" disabled={busy || !imgs} onClick={handleReanalyze}>
                Re-analyze
              </button>
            </div>
          </div>
        </Card>

        <Card title="Classification & severity">
          <ul className="space-y-2 text-sm">
            <li>
              Crack confidence:{' '}
              <b>
                {c && c.confidence !== null && c.confidence !== undefined
                  ? `${Math.round(c.confidence * 100)}%`
                  : 'N/A (classical heuristic)'}
              </b>
            </li>
            {(data.surfaceDamage || []).length > 0 ? (
              data.surfaceDamage.map((s) => (
                <li key={s.category}>
                  {s.category}:{' '}
                  <b>{s.confidence !== null && s.confidence !== undefined ? `${Math.round(s.confidence * 100)}%` : 'N/A'}</b>
                </li>
              ))
            ) : (
              <li className="text-xs text-slate-500">
                Surface damage (spalling/corrosion/rebar): multi-class weights not loaded.
              </li>
            )}
            <li>
              Severity: <Badge cls={SEV_CLS[data.severity]}>{data.severity}</Badge>
            </li>
            <li>
              Suggested priority: <Badge cls={PRI_CLS[data.priority]}>{data.priority}</Badge>
            </li>
            {data.severityRationale?.length > 0 && (
              <li className="rounded bg-slate-50 p-2 text-xs text-slate-600">
                <b>Factors (provisional thresholds):</b> {data.severityRationale.join('; ')}
              </li>
            )}
          </ul>
        </Card>

        <Card title="Engineer review">
          <p className="mb-2 text-sm">
            Status: <b>{data.reviewStatus}</b>
            {data.reviewedBy && <span className="block text-xs text-slate-500">By {data.reviewedBy}</span>}
          </p>
          <textarea
            className="input mb-2"
            rows={2}
            placeholder="Engineer review notes..."
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
          />
          <div className="flex flex-wrap gap-2">
            <button className="btn" disabled={busy} onClick={() => handleReview('Confirmed by engineer')}>
              Confirm
            </button>
            <button className="btn-ghost" disabled={busy} onClick={() => handleReview('Engineering review requested')}>
              Request review
            </button>
          </div>
          {reviewMsg && <p className="mt-2 text-xs text-emerald-700">{reviewMsg}</p>}
        </Card>
      </div>

      <div className="mt-4">
        <EngineerNotice />
      </div>
    </>
  );
}
