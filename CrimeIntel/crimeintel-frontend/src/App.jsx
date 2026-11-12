// CrimeIntel main React page: screens, filters, authentication, and crime statistics.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity, AlertCircle, ArrowLeft, ArrowRight, BarChart3, Bell, Bookmark,
  CalendarDays, Check, ChevronDown, ChevronRight, CircleHelp, Compass,
  Database, ExternalLink, Eye, FileText, Filter, Info, LayoutDashboard,
  ListFilter, LoaderCircle, Lock, LogIn, LogOut, MapPin, Menu, Plus, RefreshCw,
  Search, Shield, ShieldCheck, SlidersHorizontal, Trash2, UserRound, X
} from 'lucide-react';
import {
  Bar, BarChart, CartesianGrid, Cell, Legend, Pie, PieChart, ResponsiveContainer,
  Tooltip, XAxis, YAxis
} from 'recharts';
import { api, withQuery } from './api.js';
import { compactNumber, formatDate, formatMonth, isDemo, LOUISVILLE, offenseName, validCoordinates } from './utils.js';
import MapPanel from './components/MapPanel.jsx';

// Initial filter values used when the user clears their search.
const EMPTY_FILTERS = { start_date: '', end_date: '', offense: '', location: '' };
// Colors used in the statistics charts.
const CHART_COLORS = ['#1ec5dd', '#347af7', '#f1aa43', '#a38cfa', '#ef6a78', '#20aa9c', '#7194d9', '#d3a6d6', '#8bba4c', '#fb8a57'];
// Buttons shown in the site navigation bar.
const NAV = [
  { id: 'map', label: 'Map Explorer', icon: Compass },
  { id: 'analysis', label: 'Area Analysis', icon: BarChart3 },
  { id: 'recent', label: 'Recent Crimes', icon: ListFilter },
  { id: 'saved', label: 'Saved Locations', icon: Bookmark },
];

// Format dates for the backend query parameters.
function toDateString(date) {
  const year = date.getFullYear();
  return `${year}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}
// Convert the selected timeframe and search fields into backend filters.
function presetFilters(draft) {
  const newFilters = {
    start_date: '',
    end_date: '',
    offense: draft.offense.trim(),
    location: draft.location.trim(),
  };

  // A custom range has both a starting date and an ending date.
  if (draft.timeframe === 'custom') {
    newFilters.start_date = draft.start_date;
    newFilters.end_date = draft.end_date;
  } else if (draft.timeframe !== 'all') {
    // For example, "7" means reports from the past seven days.
    const numberOfDays = Number(draft.timeframe);
    const startDate = new Date();
    startDate.setDate(startDate.getDate() - numberOfDays);
    newFilters.start_date = toDateString(startDate);
  }

  return newFilters;
}

// Main app: load data, keep track of page state, and display the selected view.
export default function App() {
  // Track navigation, filters, crime records, and loading messages.
  const [page, setPage] = useState('map');
  const [draft, setDraft] = useState({ timeframe: 'all', offense: '', location: '', start_date: '', end_date: '' });
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [searchText, setSearchText] = useState('');
  const [crimes, setCrimes] = useState([]);
  const [stats, setStats] = useState(null);
  const [hasMore, setHasMore] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [refreshVersion, setRefreshVersion] = useState(0);
  const [selectedCrime, setSelectedCrime] = useState(null);
  const [mapTarget, setMapTarget] = useState(null);
  const [mapCenter, setMapCenter] = useState(LOUISVILLE);
  const [mapDisplay, setMapDisplay] = useState('markers');
  // Keep track of login, saved locations, alerts, and sync status.
  const [authOpen, setAuthOpen] = useState(false);
  const [token, setToken] = useState(() => sessionStorage.getItem('crimeintel_session') || '');
  const [user, setUser] = useState(null);
  const [saved, setSaved] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [alertsOpen, setAlertsOpen] = useState(false);
  const [alertsError, setAlertsError] = useState('');
  const [toast, setToast] = useState('');
  const [menuOpen, setMenuOpen] = useState(false);
  const [sourceStatus, setSourceStatus] = useState(null);
  const [sourceStatusError, setSourceStatusError] = useState('');
  const lastSyncSeen = useRef(null);

  // Load crime records and statistics whenever filters or refresh change.
  useEffect(() => {
    const controller = new AbortController();

    // Get the crimes and the summary from FastAPI.
    async function loadCrimeData() {
      setLoading(true);
      setError('');

      try {
        const params = { ...filters, limit: 50, offset: 0 };
        const crimeRequest = api(withQuery('/crimes', params), { signal: controller.signal });
        const statsRequest = api(withQuery('/stats/summary', filters), { signal: controller.signal });
        const [crimeList, summary] = await Promise.all([crimeRequest, statsRequest]);

        if (controller.signal.aborted) return;
        setCrimes(crimeList);
        setHasMore(crimeList.length === 50);
        setStats(summary);
      } catch (error) {
        if (controller.signal.aborted) return;
        setError(error.message);
        setCrimes([]);
        setStats(null);
        setHasMore(false);
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }

    loadCrimeData();
    return () => controller.abort();
  }, [filters, refreshVersion]);

  // Report status comes from the Python service; do not pretend public data are live calls.
  // Automatically refresh all views when a *successful source sync* is detected.
  useEffect(() => {
    let active = true;
    async function checkSource() {
      try {
        const info = await api('/source/status');
        if (!active) return;
        setSourceStatus(info);
        setSourceStatusError('');
        if (lastSyncSeen.current !== null && info.last_success_at &&
            lastSyncSeen.current !== info.last_success_at) {
          setRefreshVersion(v => v + 1);
        }
        lastSyncSeen.current = info.last_success_at || '';
      } catch (err) {
        if (active) setSourceStatusError(err.message);
      }
    }
    checkSource();
    const timer = setInterval(checkSource, 30000);
    return () => { active = false; clearInterval(timer); };
  }, []);

  // Check who is logged in whenever the login token changes.
  useEffect(() => {
    if (!token) {
      setUser(null);
      setSaved([]);
      setAlerts([]);
      return;
    }

    let cancelled = false;
    async function checkLogin() {
      try {
        const account = await api('/auth/me', { token });
        if (!cancelled) setUser(account);
      } catch (error) {
        if (!cancelled && error.status === 401) {
          sessionStorage.removeItem('crimeintel_session');
          setToken('');
          setUser(null);
        }
      }
    }

    checkLogin();
    return () => { cancelled = true; };
  }, [token]);

  // Load the saved locations and alerts for a signed-in user.
  const loadPrivate = useCallback(async () => {
    if (!token) return;
    try {
      const [locations, incidents] = await Promise.all([
        api('/saved-locations', { token }),
        api('/alerts', { token }),
      ]);
      setSaved(locations);
      setAlerts(incidents);
      setAlertsError('');
    } catch (err) {
      setAlertsError(err.message);
    }
  }, [token]);
  useEffect(() => { loadPrivate(); }, [loadPrivate]);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(''), 3500);
    return () => clearTimeout(timer);
  }, [toast]);

  // Switch pages and require login before opening saved locations.
  function navigate(nextPage) {
    setMenuOpen(false);
    if (nextPage === 'saved' && !token) {
      setAuthOpen(true);
      return;
    }
    setPage(nextPage);
    setAlertsOpen(false);
  }

  // Validate and apply the search filters from the sidebar.
  function applyFilters(e) {
    e?.preventDefault();
    const next = presetFilters(draft);
    if (next.start_date && next.end_date && next.start_date > next.end_date) {
      setToast('Start date must be before end date.');
      return;
    }
    setSearchText(next.location);
    setFilters(next);
  }

  // Return the filter inputs to their default values.
  function clearFilters() {
    setDraft({ timeframe: 'all', offense: '', location: '', start_date: '', end_date: '' });
    setSearchText('');
    setFilters({ ...EMPTY_FILTERS });
  }

  // Use the top search bar to filter reported addresses.
  function searchAddress(e) {
    e.preventDefault();
    const location = searchText.trim();
    setDraft(prev => ({ ...prev, location }));
    setFilters(prev => ({ ...prev, location }));
    setPage('map');
  }

  // Save the login token for the current browser session.
  function loginSuccess(accessToken) {
    sessionStorage.setItem('crimeintel_session', accessToken);
    setToken(accessToken);
    setAuthOpen(false);
    setToast('Signed in successfully.');
  }

  // Clear the login token and private account data.
  function logout() {
    sessionStorage.removeItem('crimeintel_session');
    setToken(''); setUser(null); setPage('map'); setAlertsOpen(false);
    setToast('You have been signed out.');
  }

  // Request the next page of crime records from FastAPI.
  async function loadMore() {
    setLoadingMore(true);
    try {
      // Skip the crimes we already loaded and request the next 50.
      const params = { ...filters, limit: 50, offset: crimes.length };
      const nextCrimes = await api(withQuery('/crimes', params));
      setCrimes(previous => [...previous, ...nextCrimes]);
      setHasMore(nextCrimes.length === 50);
    } catch (error) {
      setToast(error.message);
    } finally {
      setLoadingMore(false);
    }
  }

  // Center the map on a crime that has coordinates.
  function showOnMap(crime) {
    setSelectedCrime(null);
    setMapTarget({ lat: crime.latitude, lon: crime.longitude, zoom: 15 });
    setPage('map');
  }

  // Tell the backend the user has read an alert.
  async function markAlert(id) {
    try {
      await api(`/alerts/${id}/read`, { method: 'PATCH', token });
      await loadPrivate();
    } catch (error) {
      setToast(error.message);
    }
  }

  // These values are used for badges in the header and filters.
  const unreadAlerts = alerts.filter(alert => !alert.read_at);
  const unread = unreadAlerts.length;
  const hasDemo = crimes.some(isDemo);
  const selectedFilters = [filters.start_date, filters.end_date, filters.offense, filters.location];
  const appliedCount = selectedFilters.filter(value => value !== '').length;
  const tabs = { map: 'Map Explorer', analysis: 'Area Crime Analysis', recent: 'Recent Incident Log', saved: 'My Saved Locations' };

  // Render the header, filters, map, charts, lists, and dialogs.
  return (
    <div className="app-shell">
      {/* Top navigation, search bar, account button, and alert bell. */}
      <header className="global-header">
        <div className="brand" onClick={() => navigate('map')} role="button" tabIndex={0} onKeyDown={e => e.key === 'Enter' && navigate('map')}>
          <div className="brand-icon"><ShieldCheck size={20} strokeWidth={2.3} /></div>
          <div className="brand-text"><div><strong>CrimeIntel</strong><span className="city-tag">LOUISVILLE</span></div><small>Metro Crime Intelligence &amp; Public Safety Analytics</small></div>
        </div>
        <form className="header-search" onSubmit={searchAddress} role="search">
          <Search size={17} />
          <input value={searchText} onChange={e => setSearchText(e.target.value)} placeholder="Search block address or police division…" aria-label="Search block address or police division" />
          <button type="submit" aria-label="Search"><ArrowRight size={16} /></button>
        </form>
        <nav className={`header-nav ${menuOpen ? 'nav-open' : ''}`} aria-label="Main navigation">
          {NAV.map(item => {
            const Icon = item.icon;
            return <button key={item.id} className={`nav-button ${page === item.id ? 'active' : ''}`} onClick={() => navigate(item.id)}><Icon size={15} />{item.label}</button>;
          })}
        </nav>
        <div className="header-actions">
          <div className="alert-wrapper">
            <button className="top-action" title="Crime alerts" aria-label={`Crime alerts${unread ? `, ${unread} unread` : ''}`} aria-expanded={alertsOpen}
              onClick={() => { if (!token) setAuthOpen(true); else { setAlertsOpen(v => !v); if (!alertsOpen) loadPrivate(); } }}>
              <Bell size={19} />{unread > 0 && <span className="notification-dot">{unread > 9 ? '9+' : unread}</span>}
            </button>
            {alertsOpen && token && <div className="alerts-popover">
              <div className="popover-heading"><strong>Location alerts</strong><button className="icon-button" onClick={() => setAlertsOpen(false)} aria-label="Close alerts"><X size={17} /></button></div>
              <p className="helper-text">Alerts are based on newly imported reports, not live police activity.</p>
              {alertsError && <p className="error-text">{alertsError}</p>}
              {alerts.length === 0 ? <div className="empty-popover">No alerts yet. New imported incidents near your saved locations may appear here.</div> : (
                <div className="alert-scroll">{alerts.map(alert => <div key={alert.id} className={`alert-item ${!alert.read_at ? 'unread' : ''}`}>
                  <div className="alert-top"><strong>{offenseName(alert)}</strong><span>{formatDate(alert.date_reported)}</span></div>
                  <div className="alert-location"><MapPin size={12} />Near {alert.location_label} · {alert.block_address || 'Address not provided'}</div>
                  {!alert.read_at && <button className="text-button" onClick={() => markAlert(alert.id)}>Mark read <Check size={13} /></button>}
                </div>)}</div>
              )}
              <button className="refresh-alerts" onClick={loadPrivate}><RefreshCw size={14} /> Refresh alerts</button>
            </div>}
          </div>
          {token && user ? <button className="login-button signed-in" onClick={logout} title="Sign out"><UserRound size={15}/><span>{user.email.split('@')[0]}</span><LogOut size={14}/></button>
            : <button className="login-button" onClick={() => setAuthOpen(true)}><UserRound size={16} /> Login</button>}
          <button className="top-action mobile-menu" onClick={() => setMenuOpen(v => !v)} aria-label="Toggle navigation"><Menu size={20}/></button>
        </div>
      </header>

      {/* Main content changes depending on the selected tab. */}
      <div className="main-container">
        <div className="page-header">
          <div><div className="eyebrow"><span className="eyebrow-line"/> LOUISVILLE METRO DATA EXPLORER</div>
            <h1>{tabs[page]}</h1>
            <p>{page === 'map' ? 'Explore reported crime incidents across Louisville by location, offense and date.'
              : page === 'analysis' ? 'Explore trends and patterns in public crime reports.'
              : page === 'recent' ? 'Browse public crime records and inspect individual incident details.'
              : 'Manage locations you want to monitor for new crime reports.'}</p></div>
          <div className="page-header-actions"><span className="source-tag"><Database size={13}/> OFFICIAL REPORTS · NOT LIVE DISPATCH</span><button className="refresh-button" onClick={() => { setRefreshVersion(v=>v+1); loadPrivate(); }}><RefreshCw size={15}/> Reload view</button></div>
        </div>

        {/* Explain where the official reports came from and when they were synced. */}
        <div className="source-info-bar">
          <span><Database size={15}/><strong>Louisville Police Public Crime Data (2026)</strong></span>
          <span>Official records cached: <strong>{sourceStatus ? compactNumber(sourceStatus.cached_official_records) : '—'}</strong></span>
          <span>Newest report: <strong>{sourceStatus?.latest_reported_at ? formatDate(sourceStatus.latest_reported_at) : 'Not loaded yet'}</strong></span>
          <span>Last import: <strong>{sourceStatus?.last_success_at ? new Date(`${sourceStatus.last_success_at}Z`).toLocaleString() : 'Pending'}</strong></span>
          <a href={sourceStatus?.source_url || 'https://www.arcgis.com/home/item.html?id=bec9d27cc2b34f70a4a7f19585305eee'} target="_blank" rel="noreferrer">Official source <ExternalLink size={13}/></a>
        </div>
        {sourceStatus?.last_error && <div className="source-warning"><AlertCircle size={16}/>Latest import failed; previously cached reports remain available. {sourceStatus.last_error}</div>}
        {sourceStatusError && <div className="source-warning"><AlertCircle size={16}/>Unable to check data sync status: {sourceStatusError}</div>}

        {error && <div className="connection-error" role="alert"><AlertCircle size={20}/><div><strong>Backend connection failed</strong><div>{error}</div><small>Start the Python API at http://localhost:8000, then select Refresh data.</small></div></div>}
        {hasDemo && <div className="demo-notice"><Info size={16}/><div><strong>Demo data detected.</strong> Records labeled “DEMO ONLY” are fictional and must not be presented as real crimes.</div></div>}

        {/* Main map page: filter sidebar, map, and quick statistics. */}
        {page === 'map' && <div className="dashboard-layout">
          <aside className="panel filters-panel">
            <div className="panel-heading"><div className="panel-heading-title"><SlidersHorizontal size={17}/> <h2>Map Filters</h2></div><button className="minor-link" onClick={clearFilters}>Reset</button></div>
            <form onSubmit={applyFilters} className="filter-form">
              <label htmlFor="timeframe">Timeframe</label>
              <select id="timeframe" value={draft.timeframe} onChange={e => setDraft(v => ({ ...v, timeframe: e.target.value }))}>
                <option value="all">All available dates</option><option value="7">Past 7 days</option><option value="30">Past 30 days</option><option value="90">Past 90 days</option><option value="custom">Custom date range</option>
              </select>
              {draft.timeframe === 'custom' && <div className="date-fields"><label htmlFor="startdate">From</label><input id="startdate" type="date" value={draft.start_date} onChange={e=>setDraft(v=>({...v,start_date:e.target.value}))} /><label htmlFor="enddate">To</label><input id="enddate" type="date" value={draft.end_date} onChange={e=>setDraft(v=>({...v,end_date:e.target.value}))} /></div>}
              <label htmlFor="offense">Crime Type</label><input id="offense" placeholder="All offenses (e.g. Theft)" value={draft.offense} onChange={e => setDraft(v => ({ ...v, offense: e.target.value }))}/>
              <label htmlFor="location">Location / Neighborhood</label><input id="location" placeholder="Block address or police division" value={draft.location} onChange={e => setDraft(v => ({ ...v, location: e.target.value }))}/>
              <fieldset className="map-display-fieldset">
                <legend>Map Display</legend>
                <div className="display-choice-group" role="group" aria-label="Map display mode">
                  {[
                    { id: 'markers', label: 'Markers' },
                    { id: 'heatmap', label: 'Heatmap' },
                    { id: 'both', label: 'Both' },
                  ].map(choice => <button key={choice.id} type="button"
                    className={`display-choice ${mapDisplay === choice.id ? 'selected' : ''}`}
                    aria-pressed={mapDisplay === choice.id} onClick={() => setMapDisplay(choice.id)}>
                    {choice.label}
                  </button>)}
                </div>
                <span className="display-mode-hint">{mapDisplay === 'markers' ? 'Click a dot for a reported incident.' : mapDisplay === 'heatmap' ? 'Colors show relative density of mapped reports.' : 'See report dots over density colors.'}</span>
              </fieldset>
              <button className="gradient-button" type="submit"><Filter size={15}/> Apply Filters {appliedCount > 0 && <span className="filter-count">{appliedCount}</span>}</button>
            </form>
            <div className="sidebar-explainer"><CircleHelp size={15}/><span>All display modes use the same date, offense and location filters. Map locations estimated from street-block addresses are approximate; unmatched reports still appear in lists and totals.</span></div>
            <div className="legend"><h3>{mapDisplay === 'heatmap' ? 'Heatmap density' : 'Marker Legend'}</h3>
              {mapDisplay === 'heatmap' ? <div className="density-legend"><span className="heat-gradient"/><small>Lower</small><small>Higher (relative)</small></div> : <>
                <div><span className="legend-dot person"/>Person-related offenses</div><div><span className="legend-dot property"/>Property-related offenses</div><div><span className="legend-dot other"/>Other offenses</div>
              </>}
            </div>
          </aside>
          {/* The map can show markers, heatmap density, or both. */}
          <MapPanel filters={filters} mode={mapDisplay} mapTarget={mapTarget} onCenterChange={setMapCenter} onSelectCrime={setSelectedCrime} refreshVersion={refreshVersion}/>
          <aside className="panel overview-panel"><div className="panel-heading"><div className="panel-heading-title"><Activity size={17}/><h2>Crime Statistics</h2></div><span className="info-mark" title="Summary totals are for all matching reports, including records without coordinates."><Info size={15}/></span></div>
            <div className="stat-pair"><div className="small-stat"><span>Total Crimes</span><strong>{loading ? '—' : compactNumber(stats?.total_crimes)}</strong></div><div className="small-stat"><span>Most Common</span><strong className="accent-text">{loading ? '—' : stats?.most_common_crime ? offenseName({offense:stats.most_common_crime}) : 'N/A'}</strong></div></div>
            <div className="stat-feature"><span>Reported Months</span><strong>{loading ? '—' : `${stats?.by_month?.length ?? 0} months`}</strong><span className="stat-feature-note">Across the currently selected filters</span></div>
            <div className="recent-heading"><div><h3>Recent Feed</h3><span>Newest available public reports</span></div><button onClick={()=>navigate('recent')}>View All <ArrowRight size={13}/></button></div>
            <div className="feed-list">{loading ? <LoadingNote /> : crimes.length === 0 ? <div className="empty-list">No matching incidents</div> : crimes.slice(0, 6).map(item => <button className="feed-item" key={item.id} onClick={()=>setSelectedCrime(item)}>
              <span className="feed-top"><strong>{offenseName(item)}</strong><span>{formatDate(item.date_reported)}</span></span>
              <span className="feed-bottom">{item.block_address || item.lmpd_division || 'Location not provided'}</span>{isDemo(item) && <span className="demo-pill">DEMO</span>}
            </button>)}</div>
            <div className="data-context"><Shield size={14}/> Data may be delayed, changed, or incomplete.</div>
          </aside>
        </div>}

        {/* Other pages reuse the same filtered crime data. */}
        {page === 'analysis' && <AnalysisView loading={loading} stats={stats} filters={filters} onClear={clearFilters} />}
        {page === 'recent' && <RecentView crimes={crimes} loading={loading} hasMore={hasMore} loadingMore={loadingMore} loadMore={loadMore} onSelect={setSelectedCrime} filters={filters} clearFilters={clearFilters}/>}
        {page === 'saved' && <SavedView token={token} saved={saved} mapCenter={mapCenter} onRefresh={loadPrivate} onToast={setToast} onMap={location => { setMapTarget({ lat: location.latitude, lon: location.longitude, zoom: 14 }); navigate('map'); }} />}
        <footer className="site-footer"><span><ShieldCheck size={15}/> CrimeIntel · CSE 350 Project</span><span>For informational and educational purposes only. Reports are not live alerts or measures of individual safety.</span></footer>
      </div>
      {/* Dialogs and messages appear above the current page. */}
      {selectedCrime && <CrimeDrawer crime={selectedCrime} onClose={()=>setSelectedCrime(null)} onMap={showOnMap}/>}
      {authOpen && <AuthModal onClose={()=>setAuthOpen(false)} onSuccess={loginSuccess}/>}
      {toast && <div className="toast" role="status"><Info size={17}/>{toast}<button className="icon-button" onClick={()=>setToast('')} aria-label="Dismiss message"><X size={16}/></button></div>}
    </div>
  );
}

// Small message shown while incident data is loading.
function LoadingNote() {
  return (
    <div className="loading-note">
      <LoaderCircle className="spin" size={17} /> Loading crime data…
    </div>
  );
}

// Reusable display when a list or chart has no results.
function EmptyState({ icon: Icon = FileText, title, subtitle }) {
  return (
    <div className="empty-state">
      <span className="empty-icon"><Icon size={26} /></span>
      <strong>{title}</strong>
      <p>{subtitle}</p>
    </div>
  );
}

// Side panel with detailed information about one selected crime.
function CrimeDrawer({ crime, onClose, onMap }) {
  useEffect(() => {
    const listener = e => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', listener);
    return () => window.removeEventListener('keydown', listener);
  }, [onClose]);
  return <div className="drawer-overlay" onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}>
    <section className="crime-drawer" role="dialog" aria-modal="true" aria-label="Crime incident details">
      <div className="drawer-header"><div><div className="eyebrow">PUBLIC INCIDENT RECORD</div><h2>Crime Details</h2></div><button className="icon-button" onClick={onClose} aria-label="Close details"><X size={20}/></button></div>
      <div className="drawer-content">
        {isDemo(crime) && <div className="demo-notice"><Info size={17}/> Fictional demonstration incident — not a real police report.</div>}
        <div className="detail-hero"><span className="section-label">OFFENSE CLASSIFICATION</span><h3>{offenseName(crime)}</h3><span className="detail-id">{crime.incident_number ? `LMPD incident ${crime.incident_number}` : `CrimeIntel record #${crime.id}`}</span></div>
        <div className="detail-section"><h4>Incident Information</h4>
          <Detail icon={CalendarDays} label="Date Reported" value={formatDate(crime.date_reported)} />
          <Detail icon={CalendarDays} label="Date Occurred" value={formatDate(crime.date_occurred)} />
          <Detail icon={MapPin} label="Block Location" value={crime.block_address || 'Not provided'} />
          <Detail icon={Compass} label="LMPD Division" value={crime.lmpd_division || 'Not provided'} />
          <Detail icon={FileText} label="Additional Description" value={crime.offense_detail || 'No further details available'} />
          {crime.nibrs_code && <Detail icon={FileText} label="NIBRS Code" value={crime.nibrs_code} />}
          {crime.nibrs_group_name && <Detail icon={FileText} label="NIBRS Group" value={crime.nibrs_group_name} />}
          {crime.location_category && <Detail icon={MapPin} label="Location Category" value={crime.location_category} />}
          {crime.lmpd_beat && <Detail icon={Compass} label="LMPD Beat" value={crime.lmpd_beat} />}
          {crime.city && <Detail icon={MapPin} label="City" value={crime.city} />}
          {crime.zip_code && <Detail icon={MapPin} label="ZIP Code" value={crime.zip_code} />}
          {crime.was_offense_completed && <Detail icon={FileText} label="Offense Completed" value={crime.was_offense_completed} />}
          <Detail icon={MapPin} label="Map Location" value={validCoordinates(crime.latitude, crime.longitude)
              ? (crime.coordinate_source === 'census_block_estimate'
                ? 'Approximate street block (Census address-range estimate)'
                : 'Mapped coordinates (source not always specified)')
              : 'No coordinates available'} />
        </div>
        <div className="detail-disclaimer"><Info size={17}/><span>This record reflects information published in a public dataset. It may be incomplete, delayed or revised. Map positions derived from blocks are estimates, not exact incident locations.</span></div>
        {validCoordinates(crime.latitude, crime.longitude) && <button className="gradient-button drawer-map-button" onClick={()=>onMap(crime)}><MapPin size={16}/> Show on Map <ArrowRight size={15}/></button>}
      </div>
    </section>
  </div>;
}
// A labeled field in the crime-details panel.
function Detail({ icon: Icon, label, value }) {
  return (
    <div className="detail-row">
      <Icon size={16} />
      <div>
        <span>{label}</span>
        <strong>{value}</strong>
      </div>
    </div>
  );
}

// Login and registration form connected to the backend.
function AuthModal({ onClose, onSuccess }) {
  const [mode, setMode] = useState('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    const listener = e => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', listener);
    return () => window.removeEventListener('keydown', listener);
  }, [onClose]);
  async function submit(e) {
    e.preventDefault();
    // Check that both passwords match when registering.
    if (mode === 'register' && password !== confirm) {
      setError('Passwords do not match.');
      return;
    }

    setBusy(true);
    setError('');
    try {
      // A new account must be registered before it can log in.
      if (mode === 'register') {
        await api('/auth/register', { method: 'POST', body: { email, password } });
      }
      const result = await api('/auth/login', { method: 'POST', body: { email, password } });
      onSuccess(result.access_token);
    } catch (error) {
      setError(error.message);
    } finally {
      setBusy(false);
    }
  }
  return <div className="modal-backdrop" onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}>
    <div className="auth-modal" role="dialog" aria-modal="true" aria-labelledby="auth-title">
      <button className="modal-close icon-button" aria-label="Close login" onClick={onClose}><X size={19}/></button>
      <div className="auth-symbol"><ShieldCheck size={24}/></div>
      <h2 id="auth-title">{mode === 'login' ? 'Login to CrimeIntel' : 'Create your account'}</h2><p>Access saved locations and published crime alerts.</p>
      <form onSubmit={submit} className="auth-form"><label htmlFor="email">Email</label><input id="email" type="email" autoComplete="email" required value={email} onChange={e=>setEmail(e.target.value)} placeholder="you@example.com"/>
        <label htmlFor="password">Password</label><input id="password" type="password" autoComplete={mode === 'login' ? 'current-password' : 'new-password'} required minLength={mode==='register' ? 8 : undefined} value={password} onChange={e=>setPassword(e.target.value)} placeholder={mode === 'login' ? 'Enter password' : 'At least 8 characters'}/>
        {mode === 'register' && <><label htmlFor="confirm">Confirm Password</label><input id="confirm" type="password" autoComplete="new-password" required value={confirm} onChange={e=>setConfirm(e.target.value)} placeholder="Repeat password"/></>}
        {error && <div className="form-error" role="alert"><AlertCircle size={15}/>{error}</div>}
        <button className="gradient-button" type="submit" disabled={busy}>{busy ? <LoaderCircle size={16} className="spin"/> : <LogIn size={16}/>} {mode === 'login' ? 'Login' : 'Create Account'}</button>
      </form>
      <div className="auth-switch">{mode === 'login' ? "Don't have an account?" : 'Already have an account?'} <button onClick={() => { setMode(mode==='login'?'register':'login'); setError(''); }}>{mode === 'login' ? 'Create account' : 'Login'}</button></div>
      <div className="secure-note"><Lock size={13}/> Demo login requires your running Python backend.</div>
    </div>
  </div>;
}

// Statistics view with monthly trends and offense breakdowns.
function AnalysisView({ loading, stats, filters, onClear }) {
  const counts = stats?.by_type || [];
  const months = stats?.by_month || [];
  // Add readable month names for the bar chart.
  const lineData = [];
  for (const month of months) {
    lineData.push({ ...month, label: formatMonth(month.month) });
  }
  return <div className="analysis-content">
    <div className="analysis-metrics"><Metric title="Total Reported Crimes" value={loading?'—':compactNumber(stats?.total_crimes)} icon={FileText}/><Metric title="Most Common Crime" value={loading?'—': stats?.most_common_crime ? offenseName({offense:stats.most_common_crime}):'N/A'} icon={Activity} accent/><Metric title="Months Represented" value={loading?'—':String(months.length)} icon={CalendarDays}/><Metric title="Offense Categories Shown" value={loading?'—':String(counts.length)} icon={BarChart3}/></div>
    {!loading && !stats?.total_crimes ? <div className="panel empty-big"><EmptyState icon={BarChart3} title="No crime reports to chart" subtitle="Try another time range or remove your filters."/><button className="outline-button" onClick={onClear}>Clear filters</button></div> :
    <div className="chart-grid"><section className="panel chart-card"><div className="chart-title"><div><h2>Crimes by Month</h2><p>Reported incidents by month</p></div><CalendarDays size={17}/></div>
      <div className="chart-area">{loading ? <LoadingNote/> : <ResponsiveContainer width="100%" height="100%"><BarChart data={lineData} margin={{ top: 8, right: 10, left: -20, bottom: 8 }}><CartesianGrid vertical={false} stroke="#24314c" strokeDasharray="4 4"/><XAxis dataKey="label" tick={{fill:'#8193b6',fontSize:11}} axisLine={false} tickLine={false} interval="preserveStartEnd"/><YAxis allowDecimals={false} tick={{fill:'#8193b6',fontSize:11}} axisLine={false} tickLine={false}/><Tooltip contentStyle={{ background:'#16223a',border:'1px solid #33425f',borderRadius:10,color:'#fff'}}/><Bar dataKey="count" name="Reports" fill="#14bde0" radius={[5,5,0,0]}/></BarChart></ResponsiveContainer>}</div>
      <p className="chart-note">Counts use the report date, not necessarily the date an offense occurred.</p>
    </section>
    <section className="panel chart-card"><div className="chart-title"><div><h2>Crime Types Distribution</h2><p>Top offense classifications</p></div><BarChart3 size={18}/></div>
      <div className="pie-area">{loading ? <LoadingNote/> : <ResponsiveContainer width="100%" height="100%"><PieChart><Pie data={counts} dataKey="count" nameKey="offense" cx="50%" cy="50%" innerRadius={68} outerRadius={105} paddingAngle={3} stroke="none">{counts.map((row,i)=><Cell key={`${row.offense}-${i}`} fill={CHART_COLORS[i % CHART_COLORS.length]}/>)}</Pie><Tooltip contentStyle={{background:'#16223a',border:'1px solid #33425f',borderRadius:10,color:'#fff'}}/></PieChart></ResponsiveContainer>}</div>
      <div className="chart-legend">{counts.slice(0,6).map((item,i)=><div key={item.offense}><i style={{background:CHART_COLORS[i%CHART_COLORS.length]}}/><span title={item.offense}>{offenseName({offense:item.offense})}</span><strong>{compactNumber(item.count)}</strong></div>)}</div>
      <p className="chart-note">Only the top 10 offense types are returned by the backend. Totals describe imported reports, not all Louisville crime.</p>
    </section></div>}
    <div className="chart-disclaimer"><Info size={17}/>Public crime reports do not measure all crimes or the safety of individual people or neighborhoods. Interpret counts with care.</div>
  </div>;
}
// Reusable summary card on the statistics page.
function Metric({ title, value, icon: Icon, accent = false }) {
  return (
    <div className="panel metric">
      <div className="metric-head">
        <span>{title}</span>
        <Icon size={17} />
      </div>
      <strong className={accent ? 'accent-text' : ''}>{value}</strong>
    </div>
  );
}

// List of recent reports with a button for more results.
function RecentView({ crimes, loading, hasMore, loadingMore, loadMore, onSelect, filters, clearFilters }) {
  const activeFilterCount = Object.values(filters).filter(Boolean).length;

  return (
    <div className="panel log-panel">
      <div className="log-head">
        <div>
          <h2>Recent Incident Log</h2>
          <p>Publicly reported incidents, newest available first. Select an incident to see details.</p>
        </div>
        <span className="source-tag"><FileText size={14} />{compactNumber(crimes.length)} loaded</span>
      </div>

      {/* Show a message until the records finish loading. */}
      {loading && <LoadingNote />}

      {/* Explain when a search has no results. */}
      {!loading && crimes.length === 0 && (
        <div>
          <EmptyState
            title="No incident records found"
            subtitle="There are no records matching the filters or the database has not yet been populated."
          />
          <button className="outline-button center-button" onClick={clearFilters}>Clear filters</button>
        </div>
      )}

      {/* Display the crime records in a table. */}
      {!loading && crimes.length > 0 && (
        <div className="table-scroll">
          <table className="crime-table">
            <thead>
              <tr>
                <th>DATE REPORTED</th>
                <th>CRIME TYPE</th>
                <th>LOCATION</th>
                <th>DIVISION</th>
                <th>DETAILS</th>
              </tr>
            </thead>
            <tbody>
              {crimes.map(crime => (
                <tr key={crime.id}>
                  <td>{formatDate(crime.date_reported)}</td>
                  <td>
                    <div className="table-offense">
                      {offenseName(crime)}
                      {isDemo(crime) && <span className="demo-pill">DEMO</span>}
                    </div>
                  </td>
                  <td>{crime.block_address || 'Not provided'}</td>
                  <td>{crime.lmpd_division || '—'}</td>
                  <td>
                    <button className="table-view" onClick={() => onSelect(crime)}>
                      View <ChevronRight size={14} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {hasMore && (
        <button className="load-more" onClick={loadMore} disabled={loadingMore}>
          {loadingMore ? <LoaderCircle className="spin" size={16} /> : <Plus size={16} />}
          Load more incidents
        </button>
      )}

      <div className="log-footer">
        <Info size={15} />
        Filters applied: {activeFilterCount || 'none'}. The date shown is when the incident was reported,
        not necessarily when it happened.
      </div>
    </div>
  );
}

// Create, view, and delete saved locations for the user.
function SavedView({ token, saved, mapCenter, onRefresh, onToast, onMap }) {
  const [label, setLabel] = useState('');
  const [lat, setLat] = useState(String(LOUISVILLE[0]));
  const [lon, setLon] = useState(String(LOUISVILLE[1]));
  const [radius, setRadius] = useState('2');
  const [saving, setSaving] = useState(false);
  async function submit(e) {
    e.preventDefault();
    if (!validCoordinates(lat, lon)) {
      onToast('Enter valid latitude and longitude.');
      return;
    }
    if (Number(radius) <= 0 || Number(radius) > 25) {
      onToast('Alert radius must be more than 0 and at most 25 km.');
      return;
    }

    // Send the new saved location to the Python backend.
    setSaving(true);
    const location = {
      label: label.trim(),
      latitude: Number(lat),
      longitude: Number(lon),
      radius_km: Number(radius),
    };
    try {
      await api('/saved-locations', { method: 'POST', token, body: location });
      setLabel('');
      await onRefresh();
      onToast('Location saved. Alerts will apply to future imported reports with coordinates.');
    } catch (error) {
      onToast(error.message);
    } finally {
      setSaving(false);
    }
  }
  async function remove(id) {
    if (!window.confirm('Remove this saved location and its alerts?')) return;
    try { await api(`/saved-locations/${id}`, { method:'DELETE', token }); await onRefresh(); onToast('Saved location removed.'); }
    catch (err) { onToast(err.message); }
  }
  return <div className="saved-layout"><section className="panel save-form-panel"><div className="panel-heading"><div className="panel-heading-title"><Plus size={17}/><h2>Add a Saved Location</h2></div></div>
    <p className="panel-desc">Save a coordinate point and choose a radius for alerts about newly imported reports.</p>
    <form className="filter-form" onSubmit={submit}><label htmlFor="savedlabel">Location name</label><input id="savedlabel" placeholder="e.g. University, Home, Work" required maxLength={100} value={label} onChange={e=>setLabel(e.target.value)}/>
      <div className="coordinate-row"><div><label htmlFor="latitude">Latitude</label><input id="latitude" type="number" step="any" min="-90" max="90" required value={lat} onChange={e=>setLat(e.target.value)}/></div><div><label htmlFor="longitude">Longitude</label><input id="longitude" type="number" step="any" min="-180" max="180" required value={lon} onChange={e=>setLon(e.target.value)}/></div></div>
      <button type="button" className="outline-button map-center-button" onClick={()=>{setLat(String(mapCenter[0]));setLon(String(mapCenter[1]));}}><Compass size={15}/> Use last map center</button>
      <label htmlFor="radius">Alert radius (km)</label><input id="radius" type="number" min="0.1" step="0.1" max="25" required value={radius} onChange={e=>setRadius(e.target.value)}/>
      <button type="submit" className="gradient-button" disabled={saving}>{saving?<LoaderCircle size={16} className="spin"/>:<Bookmark size={16}/>} Save Location</button></form>
    <div className="sidebar-explainer"><Info size={16}/><span>Address search and geocoding are not included in this backend. Enter coordinates or use the map center; alerts are created on future imports, not instantly.</span></div>
    </section><section className="panel saved-list-panel"><div className="panel-heading"><div className="panel-heading-title"><Bookmark size={17}/><h2>My Saved Locations</h2></div><span className="saved-count">{saved.length} saved</span></div>
    {saved.length === 0 ? <EmptyState icon={Bookmark} title="No saved locations yet" subtitle="Use the form to add a location such as Home, Work or University."/> : <div className="saved-cards">{saved.map(place => <article className="saved-card" key={place.id}><div className="saved-card-top"><div className="saved-icon"><MapPin size={18}/></div><div><h3>{place.label}</h3><p>{place.latitude.toFixed(4)}, {place.longitude.toFixed(4)}</p></div></div><div className="saved-card-foot"><span><Bell size={13}/> Within {place.radius_km} km</span><div><button onClick={()=>onMap(place)}>View Map <ExternalLink size={13}/></button><button className="delete-link" onClick={()=>remove(place.id)} title="Delete saved location"><Trash2 size={15}/></button></div></div></article>)}</div>}
    </section></div>;
}
