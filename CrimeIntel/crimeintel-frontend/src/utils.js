// Small helper functions shared by the CrimeIntel React screens.
// Default center of the Louisville map.
export const LOUISVILLE = [38.2527, -85.7585];

// Show dates consistently on incident cards.
export function formatDate(value, options = { month: 'short', day: 'numeric', year: 'numeric' }) {
  if (!value) return 'Date unavailable';
  const dt = new Date(value.endsWith?.('Z') ? value : `${value}Z`);
  if (Number.isNaN(dt.getTime())) return 'Date unavailable';
  return dt.toLocaleDateString('en-US', { ...options, timeZone: 'UTC' });
}

// Format the month labels used by charts.
export function formatMonth(month) {
  if (!/^\d{4}-\d{2}$/.test(month ?? '')) return month || '';
  return new Date(`${month}-01T00:00:00Z`).toLocaleDateString('en-US', {
    month: 'short', year: '2-digit', timeZone: 'UTC'
  });
}

// Identify explicitly fictional records used for testing.
export function isDemo(crime) {
  return String(crime?.offense || '').includes('[DEMO ONLY]');
}

// Remove the demo prefix when showing an offense name.
export function offenseName(crime) {
  return String(crime?.offense || 'Unknown').replace(/^\[DEMO ONLY\]\s*/, '');
}

// Group crimes into broad marker-color categories.
export function markerCategory(offense = '') {
  const name = offense.toLowerCase();
  if (/assault|robbery|homicide|battery|kidnap|person/.test(name)) return 'person';
  if (/theft|burglary|vandalism|vehicle|property|arson/.test(name)) return 'property';
  return 'other';
}

// Match a location search against a block address or police division.
export function matchingLocation(crime, search) {
  if (!search?.trim()) return true;
  const needle = search.trim().toLowerCase();
  return `${crime.block_address ?? ''} ${crime.lmpd_division ?? ''}`.toLowerCase().includes(needle);
}

// Only treat valid latitude and longitude values as mappable.
export function validCoordinates(lat, lon) {
  // Empty coordinates should not count as valid map locations.
  if (lat === '' || lon === '' || lat == null || lon == null) return false;
  const latitude = Number(lat);
  const longitude = Number(lon);
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return false;
  if (latitude < -90 || latitude > 90) return false;
  if (longitude < -180 || longitude > 180) return false;
  return true;
}

// Add commas to large counts shown in the dashboard.
export function compactNumber(value) {
  const number = Number(value || 0);
  return number.toLocaleString('en-US');
}
