import { useState } from 'react';
import { Printer, FileDown } from 'lucide-react';
import { useAsync } from '../hooks/useAsync.js';
import { api, isMock, resolveApiUrl, downloadReportFile } from '../services/api.js';
import { Card, Loading, Empty, ErrorBox, PageHead, Badge, DemoTag, Modal, EngineerNotice } from '../components/ui.jsx';
import CrackSvg from '../components/CrackSvg.jsx';
import { SEV_CLS, PRI_CLS, download, toCsv } from '../utils/helpers.js';

export default function Reports() {
  const { data, loading, error, reload } = useAsync(
    async () => ({ r: await api.getReports(), a: await api.getAssets() }),
    [],
  );
  const [q, setQ] = useState('');
  const [sev, setSev] = useState('');
  const [sel, setSel] = useState(null);
  const [detail, setDetail] = useState(null);
  const [detailErr, setDetailErr] = useState('');

  if (loading) return <Loading />;
  if (error) return <ErrorBox message={error} onRetry={reload} />;

  const rows = data.r.filter(
    (r) => (!sev || r.severity === sev) && (r.reportId + r.assetId + r.inspector).toLowerCase().includes(q.toLowerCase()),
  );

  const openReport = async (r) => {
    setSel(r);
    setDetail(null);
    setDetailErr('');
    try {
      const d = isMock ? await api.getAnalysis(r.id) : await api.getReportDetail(r.id);
      setDetail(d);
    } catch (e) {
      setDetailErr(e.message);
    }
  };

  const asset = (sel && data.a.find((x) => x.id === sel.assetId)) || {};
  const cracks = detail?.cracks || [];
  const c = cracks[0] || null;
  const imgs = detail?.images || null;

  const print = () => {
    document.body.classList.add('print-report');
    window.print();
    document.body.classList.remove('print-report');
  };

  return (
    <>
      <PageHead title="Inspection reports" sub="View, print and export (PDF, CSV, Excel, JSON)">
        {isMock && <DemoTag text="Demo reports" />}
        <button className="btn-ghost" onClick={() => download('infrascan-reports.csv', toCsv(rows), 'text/csv')}>
          <FileDown className="h-4 w-4" />
          Export list as CSV
        </button>
      </PageHead>

      <Card>
        <div className="mb-3 flex flex-wrap gap-2">
          <input className="input w-56" placeholder="Search report, asset, inspector" value={q} onChange={(e) => setQ(e.target.value)} />
          <select className="input w-auto" value={sev} onChange={(e) => setSev(e.target.value)}>
            <option value="">All severities</option>
            {[...new Set(data.r.map((r) => r.severity))].map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </div>
        {!rows.length ? (
          <Empty text="No reports match your filters." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr>
                  <th>Report</th>
                  <th>Infrastructure</th>
                  <th>Date</th>
                  <th>Severity</th>
                  <th>Priority</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.reportId} className="border-t">
                    <td>{r.reportId}</td>
                    <td>{r.assetId}</td>
                    <td>{r.date}</td>
                    <td>
                      <Badge cls={SEV_CLS[r.severity]}>{r.severity}</Badge>
                    </td>
                    <td>
                      <Badge cls={PRI_CLS[r.priority]}>{r.priority}</Badge>
                    </td>
                    <td>
                      <button className="btn-ghost" onClick={() => openReport(r)}>
                        Open
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {sel && (
        <Modal className="rp" title={`Inspection report ${sel.reportId}`} onClose={() => setSel(null)}>
          {detailErr && <ErrorBox message={detailErr} />}
          <h3 className="mb-1 text-sm font-semibold">Inspection and infrastructure</h3>
          <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-sm">
            {[
              ['Inspection ID', sel.id],
              ['Infrastructure ID', sel.assetId],
              ['Infrastructure name', detail?.assetName || asset.name],
              ['Infrastructure type', detail?.assetType || asset.type],
              ['Location', detail?.location || asset.location],
              ['Inspection date', sel.date],
              ['Inspector', sel.inspector],
            ].map(([k, v]) => (
              <div key={k} className="contents">
                <dt className="text-slate-500">{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>

          <h3 className="mb-1 mt-4 text-sm font-semibold">Analysis visualizations</h3>
          <div className="grid grid-cols-3 gap-2">
            {[
              ['Original', 'original', imgs?.originalUrl],
              ['Detected crack', 'detect', imgs?.overlayUrl],
              ['Response heatmap', 'heat', imgs?.heatmapUrl],
            ].map(([lbl, mode, url]) => (
              <figure key={mode}>
                {url ? (
                  <img src={resolveApiUrl(url)} alt={lbl} className="aspect-[4/3] w-full rounded border bg-slate-900 object-contain" />
                ) : (
                  <CrackSvg mode={mode} />
                )}
                <figcaption className="text-center text-xs">{lbl}</figcaption>
              </figure>
            ))}
          </div>

          <h3 className="mb-1 mt-4 text-sm font-semibold">Findings</h3>
          <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-sm">
            {[
              ['Detected crack', c ? c.type : 'None'],
              ['Length', c ? `${detail?.calibrated ? c.lengthMm + ' mm' : c.lengthPx + ' px'}` : '0'],
              ['Average / max width', c ? `${c.avgWidthPx} / ${c.maxWidthPx} px` : '0'],
              ['Damage categories', detail?.surfaceDamage?.length ? detail.surfaceDamage.map((s) => s.category).join(', ') : 'Cracks only (multi-class weights not loaded)'],
              ['Severity', sel.severity],
              ['AI confidence', sel.confidence !== null && sel.confidence !== undefined ? `${Math.round(sel.confidence * 100)}%` : 'N/A (classical baseline)'],
              ['Maintenance priority', sel.priority],
              ['Model version', detail?.modelVersion || sel.model],
              ['Engineer review status', detail?.reviewStatus || sel.reviewStatus || (sel.status === 'Completed' ? 'Reviewed' : 'Pending engineer review')],
            ].map(([k, v]) => (
              <div key={k} className="contents">
                <dt className="text-slate-500">{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>

          <div className="my-3">
            <EngineerNotice />
          </div>

          <div className="no-print flex flex-wrap gap-2">
            {!isMock ? (
              <>
                <button className="btn" onClick={() => downloadReportFile(sel.id, 'pdf', `${sel.reportId}.pdf`)}>
                  <FileDown className="h-4 w-4" />
                  Download PDF
                </button>
                <button className="btn-ghost" onClick={() => downloadReportFile(sel.id, 'csv', `${sel.reportId}.csv`)}>
                  CSV
                </button>
                <button className="btn-ghost" onClick={() => downloadReportFile(sel.id, 'excel', `${sel.reportId}.xlsx`)}>
                  Excel (.xlsx)
                </button>
                <button className="btn-ghost" onClick={() => downloadReportFile(sel.id, 'json', `${sel.reportId}.json`)}>
                  JSON
                </button>
              </>
            ) : (
              <>
                <button className="btn" onClick={print}>
                  <Printer className="h-4 w-4" />
                  Print / Save as PDF
                </button>
                <button className="btn-ghost" onClick={() => download(sel.reportId + '.csv', toCsv([sel]), 'text/csv')}>
                  CSV
                </button>
                <button className="btn-ghost" onClick={() => download(sel.reportId + '.json', JSON.stringify(sel, null, 2), 'application/json')}>
                  JSON
                </button>
              </>
            )}
          </div>
        </Modal>
      )}
    </>
  );
}
