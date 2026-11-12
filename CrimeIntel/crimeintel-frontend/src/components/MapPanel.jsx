// Interactive Leaflet map: fetches marker and heatmap data from FastAPI.
import { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import { AlertTriangle, LoaderCircle, MapPin, RefreshCw } from 'lucide-react';
import { api, withQuery } from '../api.js';
import { LOUISVILLE, markerCategory, offenseName } from '../utils.js';
import { DensityHeatLayer } from './DensityHeatLayer.js';

// Marker colors based on broad offense categories.
const PALETTE = { person: '#f16c73', property: '#e7ad52', other: '#21c6dc' };

// Set up the map and switch between marker, heatmap, and combined views.
export default function MapPanel({ filters, mode = 'markers', mapTarget, onCenterChange, onSelectCrime, refreshVersion }) {
  // Remember the Leaflet map and its separate drawing layers.
  const mapEl = useRef(null);
  const map = useRef(null);
  const markerLayer = useRef(null);
  const densityLayer = useRef(null);
  const selection = useRef(onSelectCrime);
  const [bounds, setBounds] = useState(null);
  const [mapCount, setMapCount] = useState(0);
  const [status, setStatus] = useState('loading');
  const [error, setError] = useState('');
  const [reloadKey, setReloadKey] = useState(0);

  // Keep the latest crime selection callback available to map markers.
  useEffect(() => { selection.current = onSelectCrime; }, [onSelectCrime]);
  // Create the Leaflet map once and update bounds when the user moves it.
  useEffect(() => {
    if (!mapEl.current || map.current) return;
    const instance = L.map(mapEl.current, { zoomControl: false, scrollWheelZoom: true })
      .setView(LOUISVILLE, 12);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19, attribution: '&copy; OpenStreetMap contributors',
    }).addTo(instance);
    L.control.zoom({ position: 'bottomright' }).addTo(instance);
    markerLayer.current = L.layerGroup().addTo(instance);
    densityLayer.current = new DensityHeatLayer().addTo(instance);
    map.current = instance;
    const updateBounds = () => {
      const b = instance.getBounds();
      const c = instance.getCenter();
      setBounds({ min_lat: b.getSouth(), max_lat: b.getNorth(), min_lon: b.getWest(), max_lon: b.getEast() });
      onCenterChange?.([c.lat, c.lng]);
    };
    instance.on('moveend', updateBounds);
    updateBounds();
    const frame = requestAnimationFrame(() => instance.invalidateSize());
    return () => {
      cancelAnimationFrame(frame);
      instance.off('moveend', updateBounds);
      instance.remove();
      map.current = null; markerLayer.current = null; densityLayer.current = null;
    };
  // Intentionally only set up the Leaflet map once per mount.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Move the map when someone selects View on Map from the crime list.
  useEffect(() => {
    if (map.current && mapTarget) {
      map.current.setView([mapTarget.lat, mapTarget.lon], mapTarget.zoom || 14);
    }
  }, [mapTarget]);

  // Load markers, heatmap cells, or both based on the selected display mode.
  useEffect(() => {
    if (!bounds || !markerLayer.current || !densityLayer.current) return;
    const controller = new AbortController();
    setStatus('loading'); setError('');
    markerLayer.current.clearLayers();
    densityLayer.current.setCells([]);
    const query = {
      ...bounds,
      start_date: filters.start_date,
      end_date: filters.end_date,
      offense: filters.offense,
      location: filters.location,
    };

    // Only request the information needed for the selected display mode.
    async function loadMapData() {
      try {
        let incidents = [];
        let heat = null;

        if (mode === 'markers' || mode === 'both') {
          const markerUrl = withQuery('/crimes/map', { ...query, limit: 3000 });
          incidents = await api(markerUrl, { signal: controller.signal });
        }
        if (mode === 'heatmap' || mode === 'both') {
          const heatUrl = withQuery('/crimes/heatmap', { ...query, cell_size: 0.006 });
          heat = await api(heatUrl, { signal: controller.signal });
        }
        if (controller.signal.aborted) return;

        // Add one clickable circle for every mapped crime report.
        for (const incident of incidents) {
          if (!Number.isFinite(incident.latitude) || !Number.isFinite(incident.longitude)) {
            continue;
          }
          const color = PALETTE[markerCategory(incident.offense)];
          const approximate = incident.coordinate_source === 'census_block_estimate';
          let label = offenseName(incident);
          if (approximate) label += ' — approximate block';

          const marker = L.circleMarker([incident.latitude, incident.longitude], {
            radius: 7,
            color: '#fff',
            weight: 1.5,
            fillColor: color,
            fillOpacity: 0.9,
          });
          marker.bindTooltip(label, { direction: 'top' });
          marker.on('click', () => selection.current(incident));
          marker.addTo(markerLayer.current);
        }

        // Put colored density areas on the map when requested.
        if (heat) {
          densityLayer.current.setCells(heat.cells || []);
          setMapCount(heat.mapped_total);
        } else {
          setMapCount(incidents.length);
        }
        setStatus('ready');
      } catch (error) {
        if (controller.signal.aborted) return;
        setError(error.message);
        setStatus('error');
        setMapCount(0);
      }
    }

    loadMapData();
    return () => controller.abort();
  }, [bounds, filters, mode, refreshVersion, reloadKey]);

  // Render the map plus loading, error, and data-quality messages.
  return (
    <section className="map-frame" aria-label="Crime locations in Louisville">
      <div ref={mapEl} className="leaflet-map" />
      <div className="map-count-pill">
        <span className={`pulse-dot ${status === 'error' ? 'bad' : ''}`} />
        {status === 'loading' ? 'Loading map…' : `${Number(mapCount).toLocaleString('en-US')} mapped report${mapCount === 1 ? '' : 's'} · ${mode === 'both' ? 'both views' : mode}`}
      </div>
      <button className="map-refresh icon-button" aria-label="Refresh map" title="Refresh map" onClick={() => setReloadKey(k => k + 1)}><RefreshCw size={17} /></button>
      {status === 'error' && (
        <div className="map-empty-message" role="alert"><AlertTriangle size={20} /><strong>Map data unavailable</strong><span>{error}</span></div>
      )}
      {status === 'ready' && mapCount === 0 && (
        <div className="map-empty-message"><MapPin size={22} /><strong>No mapped incidents here</strong><span>Try clearing filters or moving the map. First run the optional Census block geocoding command to estimate locations for official reports.</span></div>
      )}
      {status === 'loading' && <span className="map-loading" aria-hidden="true"><LoaderCircle size={17} className="spin" /></span>}
      <div className="map-footer-caption">{mode === 'heatmap' ? 'Heat density of mapped reports' : mode === 'both' ? 'Density + individual mapped reports' : 'Individual mapped reports'} · Approximate block locations, never exact crime scenes · Not live dispatch</div>
    </section>
  );
}
