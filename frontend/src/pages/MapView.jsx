import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { useAsync } from '../hooks/useAsync.js';
import { api, isMock } from '../services/api.js';
import { Card, Loading, ErrorBox, PageHead, DemoTag } from '../components/ui.jsx';
import { SEVERITIES, TYPES } from '../utils/constants.js';

const COLORS = ['#16a34a', '#84cc16', '#f59e0b', '#ea580c', '#dc2626'];
const LABELS = ['No visible damage', 'Minor', 'Moderate', 'Severe', 'Critical (engineering review)'];

export default function MapView() {
  const nav = useNavigate();
  const [sev, setSev] = useState('');
  const [type, setType] = useState('');
  const [region, setRegion] = useState('');
  const [showRoute, setShowRoute] = useState(false);

  const { data, loading, error, reload } = useAsync(async () => {
    if (!isMock) {
      const [geo, routes, hotspots] = await Promise.all([
        api.getMapGeoJson({ type, severity_index: sev, region }),
        api.getMapRoutes(),
        api.getMapHotspots(),
      ]);
      return { geo, routes, hotspots };
    }
    const [a, i] = await Promise.all([api.getAssets(), api.getInspections()]);
    return { a, i };
  }, [type, sev, region]);

  const el = useRef();
  const map = useRef();
  const layer = useRef();

  useEffect(() => {
    if (!data || !el.current) return;
    if (!map.current) {
      map.current = L.map(el.current).setView([13.0, 80.2], 10);
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '© OpenStreetMap contributors',
        maxZoom: 19,
      }).addTo(map.current);
      layer.current = L.layerGroup().addTo(map.current);
    }
    layer.current.clearLayers();
    const pts = [];

    if (data.geo?.features) {
      data.geo.features.forEach((f) => {
        const [lng, lat] = f.geometry.coordinates;
        const p = f.properties;
        pts.push([lat, lng]);
        if (p.severityIndex >= 2) {
          L.circle([lat, lng], {
            radius: p.severityIndex >= 3 ? 2800 : 1800,
            color: p.color,
            fillColor: p.color,
            fillOpacity: 0.15,
            weight: 1,
            interactive: false,
          }).addTo(layer.current);
        }
        const m = L.circleMarker([lat, lng], {
          radius: 10,
          color: '#fff',
          weight: 2,
          fillColor: p.color,
          fillOpacity: 0.95,
        }).addTo(layer.current);

        const box = document.createElement('div');
        const t = document.createElement('b');
        t.textContent = `${p.assetId} · ${p.name}`;
        const sub = document.createElement('div');
        sub.textContent = `${p.type} · ${p.location}`;
        const st = document.createElement('div');
        st.textContent = p.latestDate ? `${p.severity} (${p.latestDate})` : 'No completed inspection';
        const btn = document.createElement('button');
        btn.textContent = 'Open asset';
        btn.style.cssText = 'margin-top:6px;color:#0f5c6e;text-decoration:underline';
        btn.onclick = () => nav(`/assets/${p.assetId}`);
        box.append(t, sub, st, btn);
        m.bindPopup(box);
      });

      if (showRoute && data.routes?.coordinates?.length > 1) {
        L.polyline(data.routes.coordinates, { color: '#0f5c6e', weight: 3, dashArray: '6, 6' }).addTo(layer.current);
      }
    } else if (data.a) {
      data.a.forEach((a) => {
        if (typeof a.lat !== 'number' || typeof a.lng !== 'number') return;
        if (type && a.type !== type) return;
        const last = data.i
          .filter((x) => x.assetId === a.id && x.status === 'Completed')
          .sort((p, q) => q.date.localeCompare(p.date))[0];
        const idx = last ? SEVERITIES.indexOf(last.severity) : -1;
        if (sev !== '' && String(idx) !== sev) return;
        const color = idx >= 0 ? COLORS[idx] : '#6b7280';
        pts.push([a.lat, a.lng]);
        if (idx >= 3) {
          L.circle([a.lat, a.lng], { radius: 2500, color, fillColor: color, fillOpacity: 0.15, weight: 1, interactive: false }).addTo(layer.current);
        }
        L.circleMarker([a.lat, a.lng], { radius: 10, color: '#fff', weight: 2, fillColor: color, fillOpacity: 0.95 })
          .bindPopup(`<b>${a.id} · ${a.name}</b>`)
          .addTo(layer.current);
      });
    }

    if (pts.length) map.current.fitBounds(pts, { padding: [40, 40], maxZoom: 12 });
  }, [data, sev, type, showRoute]); // eslint-disable-line

  useEffect(() => () => { if (map.current) { map.current.remove(); map.current = null; } }, []);

  return (
    <>
      <PageHead title="Infrastructure damage map" sub="Asset locations with PostGIS/GeoJSON severity markers (OpenStreetMap via Leaflet)">
        {isMock && <DemoTag text="Sample locations" />}
      </PageHead>
      <Card>
        {error && <ErrorBox message={error} onRetry={reload} />}
        {loading && !data && <Loading />}
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <select className="input w-auto" value={type} onChange={(e) => setType(e.target.value)}>
            <option value="">All infrastructure types</option>
            {TYPES.map((t) => (
              <option key={t}>{t}</option>
            ))}
          </select>
          <select className="input w-auto" value={sev} onChange={(e) => setSev(e.target.value)}>
            <option value="">All severities</option>
            {LABELS.map((l, k) => (
              <option key={l} value={k}>
                {l}
              </option>
            ))}
          </select>
          <input className="input w-48" placeholder="Filter by region/location" value={region} onChange={(e) => setRegion(e.target.value)} />
          {!isMock && (
            <label className="flex items-center gap-1 text-sm">
              <input type="checkbox" checked={showRoute} onChange={(e) => setShowRoute(e.target.checked)} />
              Show priority inspection route
            </label>
          )}
        </div>
        <div ref={el} className="z-0 h-[28rem] w-full rounded" role="application" aria-label="Damage map" />
        <ul className="mt-3 flex flex-wrap gap-4 text-xs">
          {LABELS.map((l, k) => (
            <li key={l} className="flex items-center gap-1">
              <span className="inline-block h-3 w-3 rounded-full" style={{ background: COLORS[k] }} />
              {l}
            </li>
          ))}
          <li className="flex items-center gap-1">
            <span className="inline-block h-3 w-3 rounded-full bg-gray-500" />
            Not yet inspected
          </li>
        </ul>
        <p className="mt-2 text-xs text-slate-500">
          Marker colour reflects the latest completed inspection severity. Shaded circles mark moderate/severe/critical hotspots.
        </p>
      </Card>
    </>
  );
}
