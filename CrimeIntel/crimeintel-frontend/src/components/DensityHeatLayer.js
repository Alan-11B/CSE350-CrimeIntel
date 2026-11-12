import L from 'leaflet';

// Canvas-rendered density overlay: no extra npm dependency. Data come from
// /crimes/heatmap aggregated into approximate spatial cells by FastAPI.
// Heat colors are RELATIVE to the geocoded selection, not a crime risk metric.
const STOPS = [
  [0, [22, 78, 194]],
  [0.34, [18, 199, 213]],
  [0.67, [248, 205, 61]],
  [1, [244, 74, 74]],
];

// Convert density strength into a color from the heatmap gradient.
export function heatColor(value) {
  const t = Math.max(0, Math.min(1, value));
  let a = STOPS[0]; let b = STOPS[STOPS.length - 1];
  for (let i = 1; i < STOPS.length; i++) {
    if (t <= STOPS[i][0]) { a = STOPS[i - 1]; b = STOPS[i]; break; }
  }
  const span = (t - a[0]) / Math.max(b[0] - a[0], 0.001);
  return [0, 1, 2].map(i => Math.round(a[1][i] + (b[1][i] - a[1][i]) * span));
}

// Custom Leaflet canvas layer; does not require another map library.
export const DensityHeatLayer = L.Layer.extend({
  // Store cells and prepare the map canvas.
  initialize(cells = []) { this._cells = cells; this._frame = null; },
  // Add the canvas to the map and redraw when the view changes.
  onAdd(map) {
    this._map = map;
    this._canvas = L.DomUtil.create('canvas', 'crime-heat-canvas');
    this._canvas.style.pointerEvents = 'none';
    this._canvas.style.position = 'absolute';
    this._canvas.style.opacity = '.88';
    map.getPanes().overlayPane.appendChild(this._canvas);
    map.on('moveend resize zoomend', this._requestDraw, this);
    this._requestDraw();
  },
  // Remove event listeners and the canvas when the layer is deleted.
  onRemove(map) {
    map.off('moveend resize zoomend', this._requestDraw, this);
    if (this._frame !== null) cancelAnimationFrame(this._frame);
    this._canvas?.remove();
    this._map = null;
  },
  // Replace heatmap data after a filter or source refresh.
  setCells(cells) { this._cells = cells; this._requestDraw(); return this; },
  // Request one redraw on the next animation frame.
  _requestDraw() {
    if (!this._map) return;
    if (this._frame !== null) cancelAnimationFrame(this._frame);
    this._frame = requestAnimationFrame(() => { this._frame = null; this._draw(); });
  },
  // Paint overlapping density circles and color the resulting pixels.
  _draw() {
    if (!this._map || !this._canvas) return;
    const size = this._map.getSize();
    const scale = 0.5; // half-resolution canvas for responsive panning
    const w = Math.max(1, Math.ceil(size.x * scale));
    const h = Math.max(1, Math.ceil(size.y * scale));
    this._canvas.width = w; this._canvas.height = h;
    this._canvas.style.width = `${size.x}px`;
    this._canvas.style.height = `${size.y}px`;
    L.DomUtil.setPosition(this._canvas, this._map.containerPointToLayerPoint([0, 0]));
    const ctx = this._canvas.getContext('2d', { willReadFrequently: true });
    if (!ctx || this._cells.length === 0) return;
    ctx.globalCompositeOperation = 'lighter';
    const maxCount = Math.max(1, ...this._cells.map(x => x.count || 0));
    const radius = 35; // about 70 screen pixels; blended smooth density blobs
    for (const item of this._cells) {
      const p = this._map.latLngToContainerPoint([item.latitude, item.longitude]);
      const x = p.x * scale, y = p.y * scale;
      if (x < -radius || y < -radius || x > w + radius || y > h + radius) continue;
      const weight = Math.sqrt((item.count || 0) / maxCount);
      const gradient = ctx.createRadialGradient(x, y, 0, x, y, radius);
      gradient.addColorStop(0, `rgba(0,0,0,${0.2 + 0.38 * weight})`);
      gradient.addColorStop(0.4, `rgba(0,0,0,${0.13 + 0.23 * weight})`);
      gradient.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.fillStyle = gradient;
      ctx.fillRect(x - radius, y - radius, radius * 2, radius * 2);
    }
    const pixels = ctx.getImageData(0, 0, w, h);
    const bytes = pixels.data;
    for (let i = 0; i < bytes.length; i += 4) {
      const opacity = bytes[i + 3];
      if (opacity < 6) { bytes[i + 3] = 0; continue; }
      const intensity = Math.min(1, opacity / 210);
      const [r, g, b] = heatColor(intensity);
      bytes[i] = r; bytes[i + 1] = g; bytes[i + 2] = b;
      bytes[i + 3] = Math.min(230, Math.round(opacity * 1.25));
    }
    ctx.globalCompositeOperation = 'source-over';
    ctx.putImageData(pixels, 0, 0);
  },
});
