const API = window.MYCELIUM_API || window.PRODUCTIVEPEEK_API || (['5173', '5500'].includes(window.location.port) || window.location.protocol === 'file:' ? 'http://localhost:8000' : window.location.origin);
const demoMode = ['localhost', '127.0.0.1', '[::1]'].includes(window.location.hostname)
  && new URLSearchParams(window.location.search).get('demo') === '1';
let demoModule;
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const titles = { overview: 'Overview', activity: 'Live activity', people: 'Employees', person: 'Employee activity', reports: 'Reports', categories: 'App Categories' };
const activityTimeZone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
const dayFormatter = new Intl.DateTimeFormat('en-CA', { timeZone: activityTimeZone, year: 'numeric', month: '2-digit', day: '2-digit' });
const dateLabel = new Intl.DateTimeFormat(undefined, { timeZone: 'UTC', dateStyle: 'medium' });
const nameSorter = new Intl.Collator(undefined, { sensitivity: 'base', numeric: true });
const todayKey = () => {
  const parts = Object.fromEntries(dayFormatter.formatToParts(new Date()).map(({ type, value }) => [type, value]));
  return `${parts.year}-${parts.month}-${parts.day}`;
};
function shiftDay(day, amount) {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + amount);
  return date.toISOString().slice(0, 10);
}
function validPeriod(value) {
  if (['today', 'yesterday', 'all'].includes(value)) return true;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value ?? '') || value < '0001-01-01' || value > todayKey()) return false;
  const parsed = new Date(`${value}T00:00:00Z`);
  return Number.isFinite(parsed.valueOf()) && parsed.toISOString().slice(0, 10) === value;
}
function periodDay(period) {
  if (period === 'all') return null;
  if (period === 'today') return todayKey();
  if (period === 'yesterday') return shiftDay(todayKey(), -1);
  return period;
}
function activityQuery(day, params = {}) {
  return new URLSearchParams(day ? { ...params, day, timezone_name: activityTimeZone } : params);
}
function activityPath(path, day, params) {
  const query = activityQuery(day, params).toString();
  return query ? `${path}?${query}` : path;
}
function routeFromHash() {
  const [path, query] = window.location.hash.slice(1).split('?');
  const [requestedPage, ...employeeParts] = path.split('/');
  if (['devices', 'people'].includes(requestedPage)) {
    history.replaceState(history.state, '', query ? `#employees?${query}` : '#employees');
  }
  const page = ['employees', 'devices'].includes(requestedPage) ? 'people' : Object.hasOwn(titles, requestedPage) ? requestedPage : 'overview';
  let employee = null;
  if (['person', 'activity'].includes(page) && employeeParts.length) {
    try { employee = decodeURIComponent(employeeParts.join('/')); } catch { employee = null; }
  }
  const period = new URLSearchParams(query).get('day');
  return { page: page === 'person' && !employee ? 'people' : page, employee, period: validPeriod(period) ? period : 'today' };
}
const initialRoute = routeFromHash();
const state = { token: sessionStorage.getItem('admin_token'), page: initialRoute.page, devices: [], people: [], peopleActivity: [], selectedEmployee: initialRoute.page === 'person' ? initialRoute.employee : null, employeeDetail: null, employeeMessages: [], employeeActivityLogs: [], screenshotSegments: [], screenshotPlaybackUrl: null, screenshotPlaybackSegment: null, categories: [], discoveredApps: [], categoryFilter: 'all', categoryRules: null, report: null, reportRange: null, reportChoice: 'last7', reportWeek: null, reportTab: 'activity', reportCustom: null, timer: null, toastTimer: null };
const logsPerPage = 100;
state.liveEmployee = initialRoute.page === 'activity' ? initialRoute.employee : null;
state.liveSelection = null;
state.livePanel = 'activity';
state.liveLogOffset = 0;
state.historyLogOffset = 0;
state.peoplePeriod = initialRoute.page === 'people' ? initialRoute.period : 'today';
state.employeePeriod = initialRoute.page === 'person' ? initialRoute.period : 'today';
state.peopleSort = 'status';
state.employeeStatus = 'all';
state.selectedEmployees = new Set();
state.selectedActivityHour = null;
state.liveStatus = 'all';
state.overviewDays = 7;
state.activityUpdatedAt = null;
let pageLoadId = 0;
const esc = (value = '') => String(value).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const initials = value => (String(value || '?').trim().split(/\s+/).slice(0, 2).map(x => x[0]).join('') || '?').toUpperCase();
const relativeTime = value => { if (!value) return 'Never connected'; const seconds = Math.max(0, Math.floor((Date.now() - new Date(value).getTime()) / 1000)); if (!Number.isFinite(seconds)) return 'Unknown'; if (seconds < 60) return 'Just now'; if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`; if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`; return `${Math.floor(seconds / 86400)}d ago`; };
const duration = seconds => { const n = Math.max(0, Math.round(Number(seconds) || 0)); if (n < 60) return `${n}s`; const h = Math.floor(n / 3600), m = Math.floor((n % 3600) / 60); return h ? `${h}h ${m}m` : `${m}m`; };
const utilityAppNames = new Set(['explorer.exe','taskmgr.exe','startmenuexperiencehost.exe','searchhost.exe','searchapp.exe','shellexperiencehost.exe','lockapp.exe']);
const isUtilityApp = name => utilityAppNames.has(String(name||'').toLowerCase());
const safeDate = value => { const d = value ? new Date(value) : null; return d && Number.isFinite(d.getTime()) ? d.toLocaleString([], { hour: 'numeric', minute: '2-digit' }) : '—'; };

async function api(path, options = {}) {
  if (demoMode) {
    demoModule ??= import('./demo-data.mjs');
    return (await demoModule).demoRequest(path, options.method);
  }
  const headers = { ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...(state.token ? { Authorization: `Bearer ${state.token}` } : {}), ...options.headers };
  const response = await fetch(`${API}${path}`, { ...options, headers, cache: 'no-store' });
  if (response.status === 204) return null;
  const raw = await response.text();
  let data = null;
  try { data = raw ? JSON.parse(raw) : null; } catch { data = { detail: raw }; }
  if (!response.ok) { const error = new Error(typeof data?.detail === 'string' ? data.detail : `Request failed (${response.status})`); error.status = response.status; throw error; }
  return data;
}
function setConnection(ok, text = ok ? 'Connected' : 'Connection issue') {
  const node = $('#connection');
  const label = $('#connection-text');
  node.querySelector('.status').classList.toggle('status-success', ok);
  node.querySelector('.status').classList.toggle('status-error', !ok);
  node.classList.toggle('connected', ok);
  node.classList.toggle('disconnected', !ok);
  node.title = text;
  if (label.textContent !== text) label.textContent = text;
}
function notify(message) { const node = $('#toast'); node.textContent = message; node.classList.add('show'); clearTimeout(state.toastTimer); state.toastTimer = setTimeout(() => node.classList.remove('show'), 2600); }
function showAuth() { pageLoadId++; clearInterval(state.timer); $('#app').classList.add('hidden'); $('#auth-screen').classList.remove('hidden'); }
function showApp(admin) {
  $('#auth-screen').classList.add('hidden'); $('#app').classList.remove('hidden');
  const name = admin?.name || admin?.label || admin?.email || 'Workspace admin';
  const organisation = admin?.organisation_name || 'Your workspace';
  $('#admin-name').textContent = name;
  $('#admin-avatar').textContent = initials(name);
  $('#workspace-name').textContent = organisation;
  $('#workspace-avatar').textContent = initials(organisation);
  $('#workspace-home').textContent = organisation;
  $('#workspace-home').title = organisation;
  navigate(state.page);
  clearInterval(state.timer);
  state.timer = setInterval(() => {
    if (['overview', 'activity', 'categories', 'people'].includes(state.page)) {
      if (!document.activeElement?.matches('#period-date')) loadPage(false);
    } else if (state.page === 'person') {
      refreshEmployeeMessageStatuses();
      refreshEmployeePeriod();
    }
  }, 12000);
}
$('#login-form').addEventListener('submit', async event => {
  event.preventDefault(); const button = $('#login-submit'); button.disabled = true; button.firstChild.textContent = 'Signing in…'; $('#auth-error').textContent = '';
  try { const data = await api('/auth/login', { method: 'POST', body: JSON.stringify({ email: $('#login-email').value.trim(), password: $('#login-password').value }) }); state.token = data.access_token; sessionStorage.setItem('admin_token', state.token); const admin = await api('/auth/me'); showApp(admin); }
  catch (error) { $('#auth-error').textContent = error.message; }
  finally { button.disabled = false; button.textContent = 'Sign in'; }
});
$('#logout-button').addEventListener('click', () => {
  if (demoMode) {
    const url = new URL(window.location.href);
    url.searchParams.delete('demo');
    url.hash = '';
    window.location.replace(url);
    return;
  }
  setSidebar(false);
  state.token = null;
  sessionStorage.removeItem('admin_token');
  showAuth();
});
function setSidebar(open, restoreFocus = false) {
  $('#sidebar').classList.toggle('open', open);
  $('#workspace-drawer').checked = open;
  $('.main-area').inert = open;
  const toggle = $('#menu-toggle');
  toggle.setAttribute('aria-expanded', String(open));
  toggle.setAttribute('aria-label', open ? 'Close navigation' : 'Open navigation');
  if (open) $('.nav-link[aria-current="page"]')?.focus();
  if (restoreFocus) toggle.focus();
}
$('#menu-toggle').addEventListener('click', () => setSidebar(!$('#sidebar').classList.contains('open')));
$('#sidebar-scrim').addEventListener('click', () => setSidebar(false, true));
window.matchMedia('(min-width: 64rem)').addEventListener('change', () => setSidebar(false));
$('#workspace-home').addEventListener('click', event => { event.preventDefault(); navigate('overview'); });
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && $('#sidebar').classList.contains('open')) setSidebar(false, true);
  const menu = $('.actions-menu[open]');
  if (event.key === 'Escape' && menu && menu.contains(document.activeElement)) {
    menu.open = false;
    $('summary', menu).focus();
  }
});
document.addEventListener('click', event => {
  const menu = $('.actions-menu[open]');
  if (menu && !menu.contains(event.target)) menu.open = false;
});
$('.sidebar .brand').addEventListener('click', event => {
  event.preventDefault();
  setSidebar(false);
  navigate('overview');
});
$('#refresh-button').addEventListener('click', () => loadPage(true));
$('#overview-range').addEventListener('change', event => selectOverviewPeriod(event.currentTarget.value));
$('#report-range-select').addEventListener('change', event => selectReportPreset(event.currentTarget.value));
$$('.nav-link').forEach(button => button.addEventListener('click', () => {
  setSidebar(false);
  if (button.dataset.page === 'activity') {
    state.liveEmployee = null;
    state.livePanel = 'activity';
    state.liveLogOffset = 0;
  }
  navigate(button.dataset.page);
}));
function updateRoute(page) {
  const personPage = page === 'person' && state.selectedEmployee;
  const period = personPage ? state.employeePeriod : page === 'people' ? state.peoplePeriod : 'today';
  const employee = personPage ? state.selectedEmployee : page === 'activity' ? state.liveEmployee : null;
  const path = employee ? `#${page}/${encodeURIComponent(employee)}` : page === 'people' ? '#employees' : `#${page}`;
  const route = period === 'today' ? path : `${path}?day=${encodeURIComponent(period)}`;
  if (window.location.hash !== route) history.pushState(null, '', route);
}
function navigate(page, updateUrl = true) {
  state.page = page;
  $('#app').classList.toggle('overview-shell', ['overview', 'activity', 'people', 'reports', 'categories'].includes(page));
  $('#overview-range-control').classList.toggle('hidden', !['overview', 'people', 'categories'].includes(page));
  $('#report-range-control').classList.toggle('hidden', page !== 'reports');
  $('#workspace-current').textContent = titles[page];
  if (updateUrl) updateRoute(page);
  $$('.nav-link').forEach(button => {
    const current = button.dataset.page === (page === 'person' ? 'people' : page);
    button.classList.toggle('menu-active', current);
    if (current) button.setAttribute('aria-current', 'page');
    else button.removeAttribute('aria-current');
  });
  $('#page-content').innerHTML = '<div class="skeleton my-5 h-7 w-44"></div><div class="skeleton mb-4 h-28 w-full"></div><div class="skeleton h-64 w-full"></div>';
  return loadPage(false);
}
window.addEventListener('popstate', () => {
  const route = routeFromHash();
  if (route.page === 'people') state.peoplePeriod = route.period;
  if (route.page === 'person') state.employeePeriod = route.period;
  state.liveEmployee = route.page === 'activity' ? route.employee : null;
  state.livePanel = 'activity';
  state.liveLogOffset = 0;
  state.historyLogOffset = 0;
  if (state.selectedEmployee !== route.employee || state.page !== route.page || route.page === 'person') {
    state.screenshotPlaybackUrl = null;
    state.screenshotPlaybackSegment = null;
    state.selectedActivityHour = null;
  }
  state.selectedEmployee = route.page === 'person' ? route.employee : null;
  if (demoMode || state.token) navigate(route.page, false);
});
async function loadPage(showMessage) {
  if (!demoMode && !state.token) return;
  const request = ++pageLoadId;
  const page = state.page;
  const content = $('#page-content');
  content.setAttribute('aria-busy', 'true');
  try {
    let data;
    if (page === 'overview') {
      const today = todayKey();
      const days = state.overviewDays;
      const from = shiftDay(today, 1 - days);
      const [people, devices, trend, todayReport] = await Promise.all([
        api('/employees'), api('/devices/live'),
        api(`/reports/workspace?${reportQuery({ from, to: today })}`),
        api(`/reports/workspace?${reportQuery({ from: today, to: today })}`),
      ]);
      data = { people, devices, overviewReport: { from, today, days, trend, todayReport } };
    } else if (page === 'activity') {
      const devices = await api('/devices/live?include_activity=true');
      if (request !== pageLoadId) return;
      const visible = devices.filter(isLiveDevice);
      const requested = state.liveEmployee || state.liveSelection;
      const selected = visible.find(device => device.employee_id === requested)
        || visible.find(device => liveDeviceStatus(device) === 'active') || visible[0];
      const liveSelection = selected?.employee_id ?? null;
      const shiftPath = liveSelection ? `/reports/employees/${encodeURIComponent(liveSelection)}/current-shift` : null;
      let liveLogOffset = liveSelection === state.liveSelection ? state.liveLogOffset : 0;
      let liveShift = shiftPath ? await api(`${shiftPath}?limit=${logsPerPage + 1}&offset=${liveLogOffset}`) : null;
      if (liveShift && liveLogOffset && (!liveShift.logs.length || liveShift.clocked_in_at !== state.liveShift?.clocked_in_at)) {
        liveLogOffset = 0;
        liveShift = await api(`${shiftPath}?limit=${logsPerPage + 1}`);
      }
      if (request !== pageLoadId) return;
      if (state.liveEmployee && state.liveEmployee !== liveSelection) {
        state.liveEmployee = null;
        history.replaceState(null, '', '#activity');
      }
      data = { devices, liveSelection, liveShift, liveLogOffset, activityUpdatedAt: Date.now() };
    } else if (page === 'people') {
      const peopleDay = periodDay(state.peoplePeriod);
      const today = todayKey();
      const days = state.overviewDays;
      const [people, peopleActivity, devices, employeeReport] = await Promise.all([
        api('/employees'), api(activityPath('/reports/employees', peopleDay)), api('/devices/live'),
        api(`/reports/workspace?${reportQuery({ from: shiftDay(today, 1 - days), to: today })}`),
      ]);
      data = { people, peopleActivity, devices, peopleDay, employeeReport: { days, summary: employeeReport.summary } };
    } else if (page === 'person') {
      const employeeId = state.selectedEmployee;
      const reportPath = `/reports/employees/${encodeURIComponent(employeeId)}`;
      const employeeDay = periodDay(state.employeePeriod);
      const [employeeDetail, screenshotSegments, employeeMessages, employeeActivityLogs] = await Promise.all([
        api(activityPath(reportPath, employeeDay)),
        api(activityPath('/screenshots/segments', employeeDay, { employee_id: employeeId })),
        api(`/employees/${encodeURIComponent(employeeId)}/messages`),
        api(activityPath(`${reportPath}/activity-logs`, employeeDay, { limit: logsPerPage + 1, offset: state.historyLogOffset })),
      ]);
      data = { employeeDetail, screenshotSegments, employeeMessages, employeeActivityLogs, employeeDay };
    } else if (page === 'reports') {
      const reportRange = selectedReportRange();
      const query = reportQuery(reportRange);
      query.set('all_apps', 'true');
      const span = reportDayCount(reportRange);
      const previousFrom = Date.parse(`${reportRange.from}T00:00:00Z`) - span * 86_400_000;
      const previous = previousFrom >= Date.parse('0001-01-01T00:00:00Z')
        ? { from: shiftDay(reportRange.from, -span), to: shiftDay(reportRange.from, -1) } : null;
      const [report, comparison] = await Promise.all([
        api(`/reports/workspace?${query}`),
        previous ? api(`/reports/workspace?${reportQuery(previous)}`).catch(() => null) : null,
      ]);
      data = { reportRange, report, reportComparison: comparison };
    } else if (page === 'categories') {
      const to = todayKey();
      const query = reportQuery({ from: shiftDay(to, 1 - state.overviewDays), to });
      const [categories, discoveredApps] = await Promise.all([api('/app-categories'), api(`/app-categories/discovered?${query}`)]);
      data = { categories, discoveredApps };
    }
    if (request !== pageLoadId) return;
    Object.assign(state, data);
    setConnection(true, demoMode ? 'Demo data' : 'Connected'); renderPage();
  } catch (error) {
    if (request !== pageLoadId) return;
    if (error.status === 401 || error.status === 403) { state.token = null; sessionStorage.removeItem('admin_token'); showAuth(); $('#auth-error').textContent = 'Your session expired. Please sign in again.'; return; }
    setConnection(false, 'Connection issue'); $('#page-content').innerHTML = `${pageHeading(titles[state.page], '<button type="button" class="btn" data-action="retry">Try again</button>')}<div class="alert alert-error alert-soft" role="alert">${esc(error.message)}</div>`;
    bindPageActions();
    if (showMessage) notify(error.message);
  } finally {
    if (request === pageLoadId) content.removeAttribute('aria-busy');
  }
}
function renderPage() {
  const render = { overview: renderOverview, activity: renderActivity, people: renderEmployees, person: renderEmployeeDetail, reports: renderReports, categories: renderCategories }[state.page];
  const page = $('#page-content');
  const focusedPeriod = document.activeElement?.closest('[data-period-picker], #report-week-picker') ? document.activeElement.id : '';
  const focusedLive = document.activeElement?.matches('[data-live-status], [data-log-control], #live-employee-heading, [data-overview-period], [data-live-panel], [data-employee-status], [data-report-tab], #employee-filter-toggle, #people-sort') ? document.activeElement.id : '';
  const logScroll = $('#activity-log-scroll', page)?.scrollTop || 0;
  const messageDraft = $('#employee-message-body', page)?.value;
  const expanded = new Set($$('details[data-disclosure][open]', page).map(section => section.dataset.disclosure));
  const filters = $$('[data-list-filter]', page).map(control => ({
    id: control.id, value: control.value, focused: document.activeElement === control,
    selectionStart: control.selectionStart, selectionEnd: control.selectionEnd,
  }));
  page.innerHTML = render ? render() : '';
  if (messageDraft && $('#employee-message-body', page)) $('#employee-message-body', page).value = messageDraft;
  for (const section of $$('details[data-disclosure]', page)) section.open = expanded.has(section.dataset.disclosure);
  for (const filter of filters) {
    const control = document.getElementById(filter.id);
    if (!control) continue;
    control.value = filter.value;
    if (filter.focused) {
      control.focus({ preventScroll: true });
      if (filter.selectionStart != null) control.setSelectionRange(filter.selectionStart, filter.selectionEnd);
    }
  }
  if (focusedPeriod) {
    const target = document.getElementById(focusedPeriod);
    (target?.disabled ? $('#period-date, #report-whole-week') : target)?.focus({ preventScroll: true });
  }
  if (focusedLive) {
    const target = document.getElementById(focusedLive);
    (target?.disabled ? $('#refresh-activity-logs') : target)?.focus({ preventScroll: true });
  }
  const logTable = $('#activity-log-scroll', page);
  if (logTable) logTable.scrollTop = logScroll;
  bindPageActions();
}
function metricStrip(label, metrics) {
  return `<dl class="stats metric-strip" style="--metric-count:${metrics.length}" aria-label="${esc(label)}">${metrics.map(([title, value, page]) => `<div class="stat"><dt class="stat-title">${esc(title)}</dt><dd class="stat-value">${page ? `<button type="button" class="metric-link" data-page="${esc(page)}" aria-label="${esc(title)} ${esc(value)}. View ${esc(titles[page])}">${esc(value)} <span aria-hidden="true">↗</span></button>` : esc(value)}</dd></div>`).join('')}</dl>`;
}
function pageHeading(title, actions = '') {
  return `<header class="page-heading"><h1>${esc(title)}</h1>${actions ? `<div class="heading-actions">${actions}</div>` : ''}</header>`;
}
function statusPill(status, label, online) {
  const value = String(status).toLowerCase();
  const normalized = ['active', 'idle', 'locked', 'offline', 'unknown'].includes(value) ? value : 'unknown';
  const text = label || normalized[0].toUpperCase() + normalized.slice(1);
  const tone = normalized === 'active' && online ? 'badge-success' : normalized === 'idle' ? 'badge-warning' : normalized === 'locked' ? 'badge-neutral' : 'badge-ghost';
  return `<span class="badge badge-sm badge-soft ${tone} status-pill ${normalized}${online ? ' online' : ''}"><i class="status status-xs" aria-hidden="true"></i><span class="status-name">${esc(text)}</span>${online && !['Connected', 'Online'].includes(label) ? '<span class="sr-only"> · Online</span>' : ''}</span>`;
}
function personAvatar(name, large = false) {
  return `<span class="avatar avatar-placeholder${large ? ' profile-avatar' : ''}" aria-hidden="true"><span class="avatar-initials">${esc(initials(name))}</span></span>`;
}
function liveDeviceStatus(device) {
  if (!device.online) return 'offline';
  return ['active', 'idle', 'locked'].includes(device.status) ? device.status : 'unknown';
}
const deviceSeenAt = device => Date.parse(device.last_seen) || 0;

const shiftTime = new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit', hour12: true });
const shiftDate = new Intl.DateTimeFormat(undefined, { year: 'numeric', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', hour12: true });

function clockTimeCell(value, today) {
  if (!value || !Number.isFinite(Date.parse(value))) return '—';
  const time = new Date(value);
  const formatter = time.toDateString() === today ? shiftTime : shiftDate;
  return `<time datetime="${time.toISOString()}" title="${esc(time.toLocaleString())}">${esc(formatter.format(time))}</time>`;
}

function deviceRows(devices) {
  if (!devices.length) return '<tr><td colspan="5" class="empty-row">No live device activity</td></tr>';
  const today = new Date().toDateString();
  return devices.map(device => {
    const name = device.employee_name || 'Unknown employee';
    const label = device.label || 'Unnamed device';
    const status = liveDeviceStatus(device);
    const seen = relativeTime(device.last_seen);
    const app = device.application ? displayAppName(device.application) : '';
    const selected = device.employee_id === state.liveSelection;
    const minutes = device.activity_minutes || [];
    const recorded = minutes.reduce((sum, seconds) => sum + Number(seconds), 0);
    const sparkLabel = `Last 10 minutes: ${duration(recorded)} recorded active`;
    return `<tr${selected ? ' class="live-selected-row"' : ''} data-status="${status === 'locked' ? 'idle' : esc(status)}" data-search="${esc([name, label, app, device.application, status, seen].join(' ').toLowerCase())}">
      <td class="identity-cell"><div class="table-identity">${personAvatar(name)}<div>${device.employee_id ? `<button type="button" class="row-link" data-action="open-live-person" data-employee="${esc(device.employee_id)}" aria-pressed="${selected}" aria-label="View live activity for ${esc(name)}">${esc(name)}</button>` : `<strong>${esc(name)}</strong>`}<small>${esc(label)}</small></div></div></td>
      <td title="${esc(device.window_title || '')}">${app ? `<span class="live-app-name">${overviewAppIcon(device.application)}${esc(app)}</span>` : '—'}</td>
      <td><div class="live-spark" role="img" aria-label="${esc(sparkLabel)}" title="${esc(sparkLabel)}">${minutes.map(seconds => `<i${Number(seconds) > 0 ? ' class="has-activity"' : ''} style="--activity-height:${Math.max(0, Math.min(100, Number(seconds) / 60 * 100))}%"></i>`).join('')}</div></td>
      <td title="${esc(device.last_seen ? `Last seen ${seen}` : seen)}">${statusPill(status, '', device.online)}</td>
      <td><strong>${device.online ? liveSessionTime(device.clocked_in_at) : esc(seen)}</strong>${device.clocked_in_at ? `<small class="table-note">In at ${clockTimeCell(device.clocked_in_at, today)}</small>` : ''}</td>
    </tr>`;
  }).join('');
}

function liveSessionTime(clockedIn) {
  const started = Date.parse(clockedIn);
  return Number.isFinite(started) ? duration(Math.max(0, (Date.now() - started) / 1000)) : '—';
}
function categoryName(category) { return category === 'distracting' ? 'Unproductive' : category === 'uncategorized' ? 'Needs category' : category === 'utility' ? 'Windows utility · excluded' : category.charAt(0).toUpperCase() + category.slice(1); }
function displayAppName(name) { const lower=name.toLowerCase().replace(/\.exe$/,''); const known={brave:'Brave',code:'Visual Studio Code',pgadmin4:'pgAdmin'}; return known[lower] || lower.replace(/(^|[._ -])([a-z])/g,(_,sep,char)=>`${sep}${char.toUpperCase()}`); }
const categoryChartColors = {
  productive: 'var(--chart-active)',
  neutral: 'var(--chart-neutral)',
  distracting: 'var(--chart-unproductive)',
  unproductive: 'var(--chart-unproductive)',
  uncategorized: 'var(--chart-uncategorized)',
};

function categoryBreakdown(inputRows = []) {
  const rows = inputRows.filter(row => Number(row.seconds) > 0).sort((a, b) => Number(b.seconds) - Number(a.seconds));
  const total = rows.reduce((sum, row) => sum + Number(row.seconds), 0);
  if (!total) return '<p class="blank-state">No activity by category</p>';
  return `<ul class="usage-list">${rows.map(row => {
    const category = categoryName(row.category);
    const share = Number(row.seconds) / total * 100;
    return `<li class="usage-row"><div class="usage-head"><button type="button" class="text-link legend-link" data-page="categories" aria-label="${esc(category)}. Manage app categories">${esc(category)}</button><span title="${duration(row.seconds)} of ${duration(total)}">${Math.round(share)}%</span></div><progress class="progress category-progress" value="${share}" max="100" style="--progress-color:${categoryChartColors[row.category] || 'var(--text-muted)'}" aria-hidden="true"></progress></li>`;
  }).join('')}</ul>`;
}
const overviewIcons = {
  brand: '<path d="M3 18 7.5 6l4.5 9 4.5-9L21 18" stroke-width="4"/>',
  home: '<path d="m3 10 9-7 9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z"/>',
  pulse: '<path d="M2 12h5l3-9 4 18 3-9h5"/>',
  people: '<circle cx="9" cy="7" r="3"/><path d="M2 21v-3a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v3M17 4a3 3 0 0 1 0 6m2 3a5 5 0 0 1 3 5v3"/>',
  chart: '<path d="M3 20h18M6 16v-5m6 5V7m6 9V3"/>',
  grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4m10-4v4M3 10h18"/>',
  refresh: '<path d="M20 7a8 8 0 0 0-14 1l-2 3m0-5v5h5m-5 6a8 8 0 0 0 14-1l2-3m0 5v-5h-5"/>',
  invite: '<circle cx="9" cy="7" r="4"/><path d="M2 21v-2a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v2m3-15v8m-4-4h8"/>',
  target: '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="5"/>',
  clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 3"/>',
  screen: '<rect x="2" y="4" width="20" height="14" rx="2"/><path d="M12 18v4m-4 0h8"/>',
  stack: '<path d="m2 7 10-5 10 5-10 5zm0 5 10 5 10-5M2 17l10 5 10-5"/>',
  cup: '<path d="M4 8h13v6a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5zm13 1h2a3 3 0 1 1 0 6h-2M2 21h18M8 3v2m5-2v2"/>',
  offline: '<path d="m3 3 18 18M4 8a14 14 0 0 1 16 1M6 13a9 9 0 0 1 5-2m5 1 2 1m-9 4a5 5 0 0 1 6 0m-3 4h.01"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
  external: '<path d="M13 5h6v6m0-6-8 8m6 0v5a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1h5"/>',
  filter: '<path d="M3 4h18l-7 9v6l-4 2v-8z"/>',
  trend: '<path d="m3 17 7-7 4 4 7-8m-6 0h6v6"/>',
  download: '<path d="M12 3v12m-4-4 4 4 4-4M4 15v5h16v-5"/>',
  plus: '<path d="M12 4v16M4 12h16"/>',
  tag: '<path d="M20 3h-7L3 13l8 8L21 11V4a1 1 0 0 0-1-1zM16.5 7.5h.01"/>',
  arrow: '<path d="m9 6 6 6-6 6"/>',
};

function overviewIcon(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${overviewIcons[name]}</svg>`;
}

for (const icon of $$('[data-overview-icon]')) icon.innerHTML = overviewIcon(icon.dataset.overviewIcon);

function selectOverviewPeriod(value) {
  const days = Number(value);
  if (![7, 30].includes(days) || days === state.overviewDays) return;
  state.overviewDays = days;
  $('#overview-range').value = String(days);
  if (['overview', 'people', 'categories'].includes(state.page)) loadPage(false);
}

function overviewTeam() {
  const priority = { active: 4, idle: 3, locked: 2, unknown: 1, offline: 0 };
  const team = new Map(state.people.map(person => [person.employee_id, { ...person, lastSeen: 0, status: 'offline' }]));
  for (const device of state.devices) {
    const person = team.get(device.employee_id);
    if (!person) continue;
    const seen = deviceSeenAt(device);
    const status = device.clocked_out_at ? 'offline' : liveDeviceStatus(device);
    if (priority[status] > priority[person.status] || (status === person.status && seen >= (person.currentSeen || 0))) {
      person.status = status;
      person.currentSeen = seen;
      person.application = status !== 'offline' ? device.application : null;
      person.windowTitle = status !== 'offline' ? device.window_title : null;
    }
    person.lastSeen = Math.max(person.lastSeen, seen);
  }
  return [...team.values()].sort((a, b) => priority[b.status] - priority[a.status] || b.lastSeen - a.lastSeen || nameSorter.compare(a.name, b.name));
}

const overviewHours = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 });
const overviewDate = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', timeZone: 'UTC' });
const overviewDayNumber = new Intl.DateTimeFormat(undefined, { day: 'numeric', timeZone: 'UTC' });
const trackedSeconds = row => Number(row?.active_seconds || 0) + Number(row?.idle_seconds || 0);
const activityRate = row => trackedSeconds(row) ? Math.round(Number(row.active_seconds) / trackedSeconds(row) * 100) : null;
const formatOverviewTime = seconds => seconds > 0 && seconds < 360 ? duration(seconds) : `${overviewHours.format(seconds / 3600)} h`;

function overviewMetric(title, value, icon, tone, { page, change, description, changeUnit = 'pp', comparison = 'Compared with yesterday' } = {}) {
  const badge = change ? `<span class="badge badge-sm badge-soft ${change > 0 ? 'badge-success' : 'badge-error'}" title="${esc(comparison)}">${change > 0 ? '↑ +' : '↓ '}${change}${changeUnit === '%' ? '%' : ' pp'}</span>` : '';
  return `<div class="card card-border overview-metric"${description ? ` title="${esc(description)}"` : ''}>
    <div class="stat">
      <div class="stat-figure overview-metric-icon overview-tone-${tone}">${overviewIcon(icon)}</div>
      <span class="stat-title">${title}</span>
      <div class="stat-value">${page ? `<button type="button" class="metric-link" data-page="${page}" aria-label="${title}: ${value}. View ${titles[page]}">${value}</button>` : value}</div>
      ${badge}
    </div>
  </div>`;
}

function overviewActivityChart({ from, days, trend }) {
  const data = new Map(trend.daily.map(row => [row.day, row]));
  const series = Array.from({ length: days }, (_, index) => {
    const day = shiftDay(from, index);
    const row = data.get(day);
    return { day, active: Number(row?.active_seconds || 0), idle: Number(row?.idle_seconds || 0) };
  });
  const period = [7, 30].map(value => `<button type="button" class="btn btn-sm join-item" id="overview-period-${value}" data-action="overview-period" data-overview-period="${value}" aria-pressed="${days === value}">Last ${value} days</button>`).join('');
  return `<section class="card card-border workspace-card overview-card" aria-labelledby="overview-activity-title"><div class="card-body">
    <div class="section-header">
      <div><h2 class="card-title" id="overview-activity-title">Team activity</h2><p class="list-meta">Active vs. idle time (last ${days} days)</p></div>
      <div class="join overview-period" role="group" aria-label="Team activity period">${period}</div>
    </div>
    ${renderActivityChart(series)}
  </div></section>`;
}

function renderActivityChart(series) {
  const days = series.length;
  const peak = Math.max(0, ...series.map(row => row.active + row.idle));
  const target = Math.max(1, peak / (5 * 3600));
  const scale = 10 ** Math.floor(Math.log10(target));
  const step = [1, 2, 5, 10].find(value => value * scale >= target) * scale;
  const max = step * 5 * 3600;
  const bars = series.map(({ day, through, active, idle }) => {
    const date = new Date(`${day}T00:00:00Z`);
    const range = through ? overviewDate.formatRange(date, new Date(`${through}T00:00:00Z`)) : overviewDate.format(date);
    const label = `${range}: ${duration(active)} active, ${duration(idle)} idle`;
    return `<li class="overview-bar" title="${esc(label)}" aria-label="${esc(label)}">
      <span class="overview-bar-idle" style="height:${idle / max * 100}%"></span>
      <span class="overview-bar-active" style="height:${active / max * 100}%"></span>
    </li>`;
  }).join('');
  const labels = series.map(({ day, through }, index) => {
    const date = new Date(`${day}T00:00:00Z`);
    const label = days <= 7 && !through ? reportWeekdayLabel.format(date)
      : (index % 7 === 0 || index === days - 1) ? (through ? overviewDate : overviewDayNumber).format(date) : '';
    return `<span>${esc(label)}</span>`;
  }).join('');
  return `<div class="overview-chart" style="--overview-bars:${days}">
      <div class="overview-chart-scale" aria-hidden="true">${Array.from({ length: 6 }, (_, index) => `<span>${(5 - index) * step} h</span>`).join('')}</div>
      <div class="overview-chart-plot">
        <div class="overview-chart-grid" aria-hidden="true">${'<span></span>'.repeat(6)}</div>
        <ul class="overview-chart-bars" aria-label="Active and idle time">${bars}</ul>
        ${peak ? '' : '<p class="overview-chart-empty">No activity in this period</p>'}
      </div>
      <div class="overview-chart-days" aria-hidden="true">${labels}</div>
    </div>
    <div class="overview-chart-legend"><span><i class="overview-active-dot"></i>Active time</span><span><i class="overview-idle-dot"></i>Idle time</span></div>`;
}

function overviewHealth(people, active) {
  const idle = people.filter(person => ['idle', 'locked'].includes(person.status)).length;
  const offline = people.filter(person => person.status === 'offline').length;
  const unknown = people.length - active - idle - offline;
  const percent = count => people.length ? Math.round(count / people.length * 100) : 0;
  const distribution = [['Active', active, 'active'], ['Idle', idle, 'away'], ['Offline', offline, 'offline']];
  if (unknown) distribution.push(['Unknown', unknown, 'offline']);
  return `<section class="card card-border workspace-card overview-card" aria-labelledby="overview-health-title"><div class="card-body">
    <div class="section-header"><div><h2 class="card-title" id="overview-health-title">Workspace health</h2><p class="list-meta">Current employee status</p></div></div>
    <div class="overview-health">
      <div class="overview-ring">
        <div class="radial-progress" style="--value:${percent(active)}" role="progressbar" aria-label="Active employees" aria-valuenow="${percent(active)}"></div>
        <div class="overview-ring-label" aria-hidden="true"><strong>${percent(active)}%</strong><span>Active</span></div>
      </div>
      <dl class="overview-health-list">${distribution.map(([label, count, tone]) => `<div><dt><i class="overview-${tone}-dot" aria-hidden="true"></i>${label}</dt><dd>${count.toLocaleString()}</dd><dd class="list-meta">${percent(count)}%</dd></div>`).join('')}</dl>
    </div>
  </div></section>`;
}

function overviewAppIcon(name) {
  const key = name.toLowerCase().replace(/\.exe$/, '');
  const app = { code: ['VS', 'code'], chrome: ['Ch', 'chrome'], slack: ['Sl', 'slack'], figma: ['Fi', 'figma'], excel: ['Xl', 'excel'], teams: ['Te', 'teams'] };
  const [mark, style] = Object.hasOwn(app, key) ? app[key] : [initials(displayAppName(name)), 'default'];
  return `<span class="overview-app-icon overview-app-${style}" aria-hidden="true">${esc(mark)}</span>`;
}

function overviewRoster(people, report) {
  const totals = new Map(report.employees.map(person => [person.employee_id, trackedSeconds(person)]));
  const rows = people.slice(0, 3).map(person => `<tr>
    <td><div class="table-identity">${personAvatar(person.name)}<button type="button" class="row-link" data-action="open-person" data-employee="${esc(person.employee_id)}">${esc(person.name)}</button></div></td>
    <td>${statusPill(person.status, '', person.status !== 'offline')}</td>
    <td class="overview-task" title="${esc(person.windowTitle || '')}">${person.application ? `<span>${overviewAppIcon(person.application)}${esc(displayAppName(person.application))}</span>` : '—'}</td>
    <td>${formatOverviewTime(totals.get(person.employee_id) || 0)}</td>
    <td class="overview-last-seen">${esc(relativeTime(person.lastSeen))}</td>
  </tr>`).join('');
  return `<section class="card card-border workspace-card overview-card" aria-labelledby="overview-team-heading"><div class="card-body">
    <div class="section-header"><h2 class="card-title" id="overview-team-heading">Team status</h2></div>
    ${rows ? `<div class="table-scroll overflow-x-auto"><table class="table table-sm overview-team-table">
      <thead><tr><th scope="col">Employee</th><th scope="col">Status</th><th scope="col">Current app / task</th><th scope="col">Tracked (today)</th><th scope="col">Last seen</th></tr></thead>
      <tbody>${rows}</tbody>
    </table></div>` : '<p class="blank-state">No employees have joined yet.</p>'}
  </div></section>`;
}

function overviewTopApps(report) {
  const top = report.apps.filter(app => Number(app.seconds) > 0).slice(0, 4);
  const total = Number(report.summary.active_seconds || 0);
  return `<section class="card card-border workspace-card overview-card" aria-labelledby="overview-apps-title"><div class="card-body">
    <div class="section-header"><div><h2 class="card-title" id="overview-apps-title">Top applications</h2><p class="list-meta">Active time today</p></div></div>
    ${top.length ? `<ul class="overview-app-list">${top.map(app => {
      const name = displayAppName(app.app_name);
      const percentage = total ? Math.round(Number(app.seconds) / total * 100) : 0;
      return `<li><span class="overview-app-name">${overviewAppIcon(app.app_name)}${esc(name)}</span>
        <progress class="progress progress-primary" value="${percentage}" max="100" aria-label="${esc(name)}’s share of active time"></progress>
        <strong>${formatOverviewTime(Number(app.seconds))}</strong><span class="list-meta">${percentage}%</span></li>`;
    }).join('')}</ul>` : '<p class="blank-state">No application activity today.</p>'}
  </div></section>`;
}

function renderOverview() {
  const report = state.overviewReport;
  const people = overviewTeam();
  const active = people.filter(person => person.status === 'active').length;
  const todayRate = activityRate(report.todayReport.summary);
  const yesterdayRate = activityRate(report.trend.daily.find(row => row.day === shiftDay(report.today, -1)));
  const change = todayRate !== null && yesterdayRate !== null ? todayRate - yesterdayRate : null;
  return `<header class="page-heading overview-heading">
    <div><h1>Overview</h1><p>Monitor team activity and workspace health.</p></div>
    <button type="button" class="btn btn-primary overview-invite" data-action="invite">${overviewIcon('invite')}Invite employee</button>
  </header>
  <div class="overview-metrics" aria-label="Workspace metrics">
    ${overviewMetric('Active now', active.toLocaleString(), 'pulse', 'active', { page: 'activity' })}
    ${overviewMetric('Employees', people.length.toLocaleString(), 'people', 'neutral', { page: 'people' })}
    ${overviewMetric('Avg activity rate', todayRate === null ? '—' : `${todayRate}%`, 'target', 'accent', { change })}
    ${overviewMetric('Total tracked today', formatOverviewTime(trackedSeconds(report.todayReport.summary)), 'clock', 'accent')}
  </div>
  <div class="overview-layout">
    ${overviewActivityChart(report)}
    ${overviewHealth(people, active)}
    ${overviewRoster(people, report.todayReport)}
    ${overviewTopApps(report.todayReport)}
  </div>`;
}
function activityFreshness() {
  const seconds = Math.max(0, Math.floor((Date.now() - state.activityUpdatedAt) / 1000));
  return seconds < 1 ? 'Updated just now' : seconds < 60 ? `Updated ${seconds}s ago` : `Updated ${relativeTime(state.activityUpdatedAt)}`;
}

function isLiveDevice(device) {
  return !device.clocked_out_at && (device.clocked_in_at || device.online);
}

function renderActivity() {
  const devices = (state.devices || []).filter(isLiveDevice);
  const counts = { all: devices.length, active: 0, idle: 0, offline: 0, unknown: 0 };
  for (const device of devices) {
    const status = liveDeviceStatus(device);
    counts[status === 'locked' ? 'idle' : status]++;
  }
  const workApps = devices.filter(device => liveDeviceStatus(device) === 'active' && device.category === 'productive').length;
  const rank = { active: 0, idle: 1, locked: 2, unknown: 3, offline: 4 };
  const sorted = devices.slice().sort((a, b) => rank[liveDeviceStatus(a)] - rank[liveDeviceStatus(b)] || nameSorter.compare(a.employee_name || a.label || '', b.employee_name || b.label || '') || deviceSeenAt(b) - deviceSeenAt(a));
  const filters = [['all', 'All'], ['active', 'Active'], ['idle', 'Idle'], ['offline', 'Offline']];
  if (counts.unknown || state.liveStatus === 'unknown') filters.push(['unknown', 'Unknown']);
  return `<header class="page-heading overview-heading live-page-heading">
    <div><div class="live-title-line"><h1>Live Activity</h1><span class="badge badge-soft badge-success"><i class="status status-xs"></i>Real-time</span></div><p>See what your team is working on right now.</p></div>
    <time class="list-meta live-freshness" id="live-updated" datetime="${new Date(state.activityUpdatedAt).toISOString()}">${activityFreshness()}</time>
  </header>
  <div class="overview-metrics live-metrics" aria-label="Live device counts">
    ${overviewMetric('Active now', `${counts.active.toLocaleString()} <span class="live-metric-total">/ ${devices.length.toLocaleString()}</span>`, 'screen', 'active')}
    ${overviewMetric('Using work apps', workApps.toLocaleString(), 'stack', 'accent')}
    ${overviewMetric('Idle', counts.idle.toLocaleString(), 'cup', 'away')}
    ${overviewMetric('Offline', counts.offline.toLocaleString(), 'offline', 'accent')}
  </div>
  <div class="live-toolbar">
    <div class="join live-filters" role="group" aria-label="Filter by device status">${filters.map(([status, label]) => `<button type="button" class="btn btn-sm join-item" id="live-status-${status}" data-live-status="${status}" aria-pressed="${status === state.liveStatus}">${label} (${counts[status].toLocaleString()})</button>`).join('')}</div>
    <div class="live-search">${overviewIcon('search')}<input class="input input-sm" id="activity-search" data-list-filter aria-label="Search employee or application" placeholder="Search employee or application…"></div>
  </div>
  <div class="live-workspace">
  <section class="card card-border workspace-card live-feed" aria-label="Device feed"><div class="card-body">
    <div class="table-scroll overflow-x-auto"><table class="table table-sm table-pin-rows live-activity-table">
      <thead><tr><th scope="col">Employee</th><th scope="col">Current application</th><th scope="col">Activity (last 10 min)</th><th scope="col">Status</th><th scope="col">Session time</th></tr></thead>
      <tbody id="activity-rows">${deviceRows(sorted)}</tbody>
    </table></div>
  </div></section>
  ${renderLiveEmployee()}
  </div>`;
}
function renderEmployeeRow(person, stats) {
  const status = person.status;
  const employeeId = esc(person.employee_id);
  const name = esc(person.name);
  const rate = activityRate(stats);
  const tracked = trackedSeconds(stats);
  const seen = person.lastSeen || person.last_seen;
  const selected = state.selectedEmployees.has(person.employee_id);
  return `<tr data-search="${esc([person.name, person.email, person.role].filter(Boolean).join(' '))}" data-status="${status === 'locked' ? 'idle' : status}">
    <td><input type="checkbox" class="checkbox checkbox-sm employee-select" data-select-employee="${employeeId}" aria-label="Select ${name}"${selected ? ' checked' : ''}${person.email ? '' : ' disabled'}></td>
    <td class="identity-cell"><div class="table-identity">${personAvatar(person.name)}<div><button type="button" class="row-link" data-action="open-person" data-employee="${employeeId}">${name}</button>${person.email ? `<small title="${esc(person.email)}">${esc(person.email)}</small>` : ''}</div></div></td>
    <td>${person.role ? `<span class="badge badge-sm badge-soft employee-role">${esc(person.role)}</span>` : '—'}</td>
    <td>${statusPill(status, '', status !== 'offline')}</td>
    <td>${tracked ? formatOverviewTime(tracked) : '—'}</td>
    <td><div class="employee-activity-rate"><strong>${rate === null ? '—' : `${rate}%`}</strong><progress class="progress progress-primary" value="${rate ?? 0}" max="100" aria-hidden="true"></progress></div></td>
    <td class="employee-last-seen">${esc(relativeTime(seen))}</td>
    <td><button type="button" class="btn btn-ghost btn-square btn-sm" data-action="employee-actions" data-employee="${employeeId}" aria-label="Actions for ${name}">⋯</button></td>
  </tr>`;
}

function periodPicker(period, day) {
  const today = todayKey();
  const previous = day && day > '0001-01-01' ? shiftDay(day, -1) : '';
  const next = day && day < today ? shiftDay(day, 1) : '';
  const presets = [['today', 'Today'], ['yesterday', 'Yesterday'], ['all', 'All time']];
  return `<fieldset class="activity-period" data-period-picker>
    <legend class="sr-only">Activity period</legend>
    <div class="period-presets join">${presets.map(([value, label]) => `<button type="button" id="period-${value}" class="btn btn-sm join-item" data-period="${value}" aria-pressed="${period === value}">${label}</button>`).join('')}</div>
    <div class="period-calendar join">
      <button type="button" id="period-previous" class="btn btn-sm join-item" data-period="${previous}" aria-label="Previous day" ${previous ? '' : 'disabled'}>‹</button>
      <input id="period-date" type="date" class="input input-sm join-item" aria-label="Pick a date" value="${esc(day || '')}" min="0001-01-01" max="${today}">
      <button type="button" id="period-next" class="btn btn-sm join-item" data-period="${next}" aria-label="Next day" ${next ? '' : 'disabled'}>›</button>
    </div>
    <span class="list-meta period-timezone" title="Activity is grouped by your browser’s time zone">${esc(activityTimeZone.replaceAll('_', ' '))}</span>
  </fieldset>`;
}

function renderEmployees() {
  const people = overviewTeam();
  const activity = new Map((state.peopleActivity || []).map(row => [row.employee_id, row]));
  const byName = (a, b) => nameSorter.compare(a.name, b.name);
  if (state.peopleSort === 'name') people.sort(byName);
  if (state.peopleSort === 'active') people.sort((a, b) => trackedSeconds(activity.get(b.employee_id)) - trackedSeconds(activity.get(a.employee_id)) || byName(a, b));
  if (state.peopleSort === 'productive') people.sort((a, b) => Number(activity.get(b.employee_id)?.productive_seconds || 0) - Number(activity.get(a.employee_id)?.productive_seconds || 0) || byName(a, b));
  const counts = { all: people.length, active: 0, idle: 0, offline: 0, unknown: 0 };
  for (const person of people) counts[person.status === 'locked' ? 'idle' : person.status]++;
  const filters = [['all', 'All'], ['active', 'Active'], ['idle', 'Idle'], ['offline', 'Offline']];
  if (counts.unknown || state.employeeStatus === 'unknown') filters.push(['unknown', 'Unknown']);
  const { days, summary } = state.employeeReport;
  const average = people.length ? trackedSeconds(summary) / (people.length * days) : 0;
  const rate = activityRate(summary);
  const trackedLabel = state.peoplePeriod === 'today' ? 'Today (tracked)' : state.peoplePeriod === 'yesterday'
    ? 'Yesterday (tracked)' : state.peopleDay ? `${dateLabel.format(new Date(`${state.peopleDay}T00:00:00Z`))} (tracked)` : 'All time (tracked)';
  const rows = people.map(person => renderEmployeeRow(person, activity.get(person.employee_id))).join('');
  return `<header class="page-heading overview-heading">
    <div><h1>Employees</h1><p>Manage your team and review employee activity.</p></div>
  </header>
  <div class="overview-metrics live-metrics" aria-label="Employee metrics">
    ${overviewMetric('Total employees', counts.all.toLocaleString(), 'people', 'active')}
    ${overviewMetric('Active now', counts.active.toLocaleString(), 'screen', 'accent')}
    ${overviewMetric('Avg. daily time', formatOverviewTime(average), 'clock', 'away', { description: `Average tracked hours per employee per calendar day over the last ${days} days` })}
    ${overviewMetric('Avg. activity rate', rate === null ? '—' : `${rate}%`, 'trend', 'accent', { description: `Active time as a share of tracked time over the last ${days} days` })}
  </div>
  <div class="live-toolbar employee-toolbar">
    <div class="join live-filters" role="group" aria-label="Filter employees by status">${filters.map(([status, label]) => `<button type="button" class="btn btn-sm join-item" id="employee-status-${status}" data-employee-status="${status}" aria-pressed="${status === state.employeeStatus}">${label} (${counts[status].toLocaleString()})</button>`).join('')}</div>
    <div class="employee-directory-tools">
      <div class="live-search">${overviewIcon('search')}<input class="input input-sm" id="people-search" data-list-filter aria-label="Search employees" placeholder="Search employee…"></div>
      <details class="dropdown dropdown-end employee-filter" data-disclosure="employee-filters">
        <summary class="btn btn-sm" id="employee-filter-toggle">${overviewIcon('filter')}Filter</summary>
        <div class="dropdown-content employee-filter-body">
          ${periodPicker(state.peoplePeriod, state.peopleDay)}
          <label class="people-sort"><span>Sort by</span><select class="select select-sm" id="people-sort">
            ${[['status', 'Live status'], ['active', 'Tracked time'], ['productive', 'Productive time'], ['name', 'Name']].map(([key, label]) => `<option value="${key}"${state.peopleSort === key ? ' selected' : ''}>${label}</option>`).join('')}
          </select></label>
        </div>
      </details>
    </div>
  </div>
  <section class="card card-border workspace-card employee-directory" aria-label="Employees"><div class="card-body">
    <button type="button" class="btn btn-sm hidden" id="copy-employee-emails" data-action="copy-employee-emails">Copy selected emails</button>
    <div class="table-scroll overflow-x-auto"><table class="table table-sm employee-directory-table">
      <thead><tr><th scope="col"><input type="checkbox" class="checkbox checkbox-sm employee-select" id="select-employees" aria-label="Select visible employees"${people.some(person => person.email) ? '' : ' disabled'}></th><th scope="col">Employee</th><th scope="col">Role</th><th scope="col">Status</th><th scope="col">${esc(trackedLabel)}</th><th scope="col">Activity rate</th><th scope="col">Last seen</th><th scope="col"><span class="sr-only">Actions</span></th></tr></thead>
      <tbody id="people-rows">${rows || '<tr><td colspan="8" class="empty-row">Employees appear here after registering with an invite code.</td></tr>'}</tbody>
    </table></div></div></section>`;
}

const activityClock = new Intl.DateTimeFormat(undefined, { timeZone: activityTimeZone, hour: 'numeric', minute: '2-digit' });
const activityAxis = new Intl.DateTimeFormat(undefined, { timeZone: activityTimeZone, hour: 'numeric' });
const activityOffsetClock = new Intl.DateTimeFormat(undefined, { timeZone: activityTimeZone, hour: 'numeric', minute: '2-digit', timeZoneName: 'shortOffset' });
const recordedSeconds = hour => Number(hour.active_seconds || 0) + Number(hour.idle_seconds || 0);
const clockTime = timestamp => timestamp ? activityClock.format(new Date(timestamp)) : '—';

function hourlyDetail(hour) {
  const start = new Date(hour.started_at);
  const end = new Date(hour.ended_at || start.getTime() + 3600000);
  const format = start.getTime() !== end.getTime() && activityClock.format(start) === activityClock.format(end) ? activityOffsetClock : activityClock;
  const apps = hour.apps || [];
  return `<div class="hourly-detail-heading"><h3>${esc(format.format(start))} – ${esc(format.format(end))}</h3><span class="list-meta">${duration(hour.active_seconds)} active · ${duration(hour.idle_seconds)} idle</span></div>
    ${apps.length ? `<div class="table-scroll hourly-apps overflow-x-auto" tabindex="0" role="region" aria-label="Applications in the selected hour"><table class="table table-sm"><thead><tr><th scope="col">Application</th><th scope="col">Active</th><th scope="col">Idle</th></tr></thead><tbody>${apps.map(app => `<tr><td>${esc(displayAppName(app.app_name))}</td><td>${duration(app.active_seconds)}</td><td>${duration(app.idle_seconds)}</td></tr>`).join('')}</tbody></table></div>`
      : `<p class="list-meta">${recordedSeconds(hour) ? 'No application breakdown for this hour' : 'No activity recorded in this hour'}</p>`}`;
}

function hourlyActivityChart(hours = []) {
  const first = hours.findIndex(hour => recordedSeconds(hour) > 0);
  if (first < 0) return '<div class="blank-state">No activity recorded for this day</div>';
  const last = hours.findLastIndex(hour => recordedSeconds(hour) > 0);
  const shown = hours.slice(first, last + 1);
  const peak = Math.max(...shown.map(recordedSeconds));
  const busiest = shown.reduce((best, hour) => Number(hour.active_seconds) > Number(best.active_seconds) ? hour : best);
  const selected = shown.find(hour => hour.started_at === state.selectedActivityHour);
  const axisStep = shown.length <= 4 ? 1 : shown.length <= 12 ? 3 : 4;
  const axisLabels = shown.map((hour, index) => {
    const final = index > 0 && index === shown.length - 1;
    const intermediate = index % axisStep === 0 && (shown.length <= 4 || index < shown.length - 2);
    if (!final && !intermediate) return '';
    return `<span${final ? ' class="hourly-axis-end"' : ''} style="grid-column:${index + 1}">${esc(activityAxis.format(new Date(hour.started_at)))}</span>`;
  }).join('');
  return `<div class="hourly-activity" style="--hour-count:${shown.length}">
    <div class="hourly-chart-scroll">
      <div class="hourly-chart-window">
        <ol class="hourly-bars" aria-label="Activity per hour">${shown.map(hour => {
          const total = recordedSeconds(hour);
          const label = `${activityOffsetClock.format(new Date(hour.started_at))} · ${duration(hour.active_seconds)} active · ${duration(hour.idle_seconds)} idle`;
          const activeShare = total ? Number(hour.active_seconds || 0) / total * 100 : 0;
          const fill = total ? `<span class="hourly-fill" style="height:${total / peak * 100}%"><i class="hourly-idle" style="height:${100 - activeShare}%"></i><i class="hourly-active" style="height:${activeShare}%"></i></span>` : '<span class="hourly-gap"></span>';
          return `<li><button type="button" class="btn btn-ghost hourly-hour" data-hour="${esc(hour.started_at)}" aria-pressed="${hour === selected}" aria-controls="hourly-detail-panel" aria-label="${esc(label)}" title="${esc(label)}"><span class="hourly-plot" aria-hidden="true">${fill}</span></button></li>`;
        }).join('')}</ol>
        <div class="hourly-labels" aria-hidden="true">${axisLabels}</div>
      </div>
    </div>
    <div class="chart-legend"><span><i class="legend-swatch active-swatch"></i>Active</span><span><i class="legend-swatch idle-swatch"></i>Idle</span></div>
    <dl class="hourly-summary">
      <div><dt>First recorded</dt><dd>${esc(clockTime(hours[first].first_recorded_at))}</dd></div>
      <div><dt>Last recorded</dt><dd>${esc(clockTime(hours[last].last_recorded_at))}</dd></div>
      <div><dt title="Hour with the most active time">Busiest hour</dt><dd>${esc(clockTime(Number(busiest.active_seconds) > 0 ? busiest.started_at : null))}</dd></div>
    </dl>
    <div id="hourly-detail-panel" class="hourly-detail-panel" aria-live="polite">${selected ? hourlyDetail(selected) : ''}</div>
  </div>`;
}

function bindHourlyActivity(root) {
  const chart = $('.hourly-activity', root);
  if (!chart) return;
  chart.onclick = event => {
    const button = event.target.closest('[data-hour]');
    if (!button) return;
    const hour = state.employeeDetail?.hourly?.find(item => item.started_at === button.dataset.hour);
    if (!hour) return;
    const selected = state.selectedActivityHour !== hour.started_at;
    state.selectedActivityHour = selected ? hour.started_at : null;
    $$('[data-hour]', chart).forEach(item => item.setAttribute('aria-pressed', String(selected && item === button)));
    $('#hourly-detail-panel', chart).innerHTML = selected ? hourlyDetail(hour) : '';
  };
}

function dailyActivityChart(rows=[]) {
  const byDay=new Map(rows.map(row=>[String(row.day).slice(0,10),row]));
  const today=new Date(); today.setUTCHours(0,0,0,0);
  const days=Array.from({length:7},(_,index)=>{const date=new Date(today);date.setUTCDate(date.getUTCDate()-(6-index));const key=date.toISOString().slice(0,10);return {key,date,row:byDay.get(key)||{active_seconds:0,idle_seconds:0}}});
  const max=Math.max(...days.map(day=>Number(day.row.active_seconds||0)+Number(day.row.idle_seconds||0)),1);
  return `<div class="daily-chart">${days.map(day=>{const active=Number(day.row.active_seconds||0),idle=Number(day.row.idle_seconds||0),total=active+idle,width=total/max*100,activeShare=total?active/total*100:0;const label=new Date(`${day.key}T00:00:00Z`).toLocaleDateString([],{weekday:'short',timeZone:'UTC'});return `<div class="daily-chart-row"><span class="daily-chart-day">${label}</span><span class="daily-chart-track" style="width:${width}%" title="${duration(active)} active · ${duration(idle)} idle"><i class="daily-chart-active" style="width:${activeShare}%;flex-basis:${activeShare}%"></i><i class="daily-chart-idle" style="width:${100-activeShare}%;flex-basis:${100-activeShare}%"></i></span><strong>${duration(total)}</strong></div>`}).join('')}<div class="chart-legend"><span><i class="legend-swatch active-swatch"></i>Active</span><span><i class="legend-swatch idle-swatch"></i>Idle</span></div></div>`;
}


function employeeAppsTable(apps = []) {
  if (!apps.length) return '<p class="blank-state">No app activity in this period</p>';
  return `<div class="table-scroll overflow-x-auto"><table class="table table-sm"><thead><tr><th scope="col">Application</th><th scope="col">Category</th><th scope="col" class="numeric">Active time</th></tr></thead><tbody>${apps.slice(0, 8).map(app => `<tr><td>${esc(displayAppName(app.app_name))}</td><td>${esc(categoryName(app.category))}</td><td class="numeric">${duration(app.active_seconds)}</td></tr>`).join('')}</tbody></table></div>`;
}

function liveEvents(logs, detailed = false) {
  if (!logs.length) return '<p class="blank-state">No recorded activity since clock-in</p>';
  return `<ol class="live-events">${logs.map(log => {
    const time = new Date(log.started_at).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
    const app = log.app_name === '__locked__' ? 'Screen locked' : log.app_name === '__none__' ? 'No foreground application' : displayAppName(log.app_name);
    const unproductive = isUnproductiveLog(log);
    return `<li${unproductive ? ' class="live-unproductive"' : ''}>
      <div><strong>${esc(app)}</strong>
        ${detailed ? `${unproductive ? '<span class="badge badge-xs badge-soft badge-error ml-1">Unproductive</span>' : ''}<small>${esc(log.window_title || log.device_label || '')}</small><small>${duration(log.active_seconds)} active · ${duration(log.idle_seconds)} idle</small>` : ''}
      </div><time datetime="${esc(log.started_at)}">${esc(time)}</time>
    </li>`;
  }).join('')}</ol>`;
}

function renderLiveEmployee() {
  if (!state.liveShift) return '<aside class="card card-border workspace-card live-detail"><div class="card-body"><p class="blank-state">Live details appear when a device connects.</p></div></aside>';
  const { name, clocked_in_at: clockedIn, summary, logs, apps } = state.liveShift;
  const devices = state.devices.filter(device => device.employee_id === state.liveSelection && isLiveDevice(device));
  const device = devices.find(item => liveDeviceStatus(item) === 'active') || devices.find(item => item.online) || devices[0];
  const status = device ? liveDeviceStatus(device) : 'offline';
  const app = device?.application;
  const rate = activityRate(summary);
  const tabs = [['activity', 'Activity'], ['apps', 'Apps'], ['timeline', 'Timeline']];
  let content;
  if (state.livePanel === 'apps') {
    content = `<h3>Applications since clock-in</h3>${apps.length ? `<ul class="live-apps">${apps.map(row => `<li><span class="live-app-name">${overviewAppIcon(row.app_name)}${esc(displayAppName(row.app_name))}</span><strong>${duration(row.active_seconds)}</strong></li>`).join('')}</ul>` : '<p class="blank-state">No app activity recorded</p>'}`;
  } else if (state.livePanel === 'timeline') {
    content = `<h3 id="live-log-title">Live logs</h3>${state.liveLogOffset || logs.length > logsPerPage ? activityLogControls(logs, state.liveLogOffset, false) : ''}
      <div class="live-logs-scroll" id="activity-log-scroll">${liveEvents(logs.slice(0, logsPerPage), true)}</div>`;
  } else {
    content = `<section class="live-current-app" aria-label="Current application">
      <h3>Current application</h3>
      <div>${app ? overviewAppIcon(app) : ''}
        <div><strong>${app ? esc(displayAppName(app)) : '—'}</strong>
        ${device?.window_title ? `<p>${esc(device.window_title)}</p>` : ''}
        ${device?.label ? `<small>${esc(device.label)} · ${esc(relativeTime(device.last_seen))}</small>` : ''}
        </div>
      </div>
    </section>
    <div class="live-session-metrics">
      <div>${overviewIcon('pulse')}<span>Activity rate<strong>${rate === null ? '—' : `${rate}%`}</strong></span></div>
      <div>${overviewIcon('clock')}<span>Session time<strong>${liveSessionTime(clockedIn)}</strong></span></div>
    </div>
    <section class="live-recent" aria-label="Recent activity"><h3>Recent activity</h3>${liveEvents(logs.slice(0, 4).reverse())}</section>`;
  }
  return `<aside class="card card-border workspace-card live-detail" aria-labelledby="live-employee-heading"><div class="card-body">
    <div class="live-detail-head">
      <div class="profile-identity">${personAvatar(name, true)}<div><h2 class="card-title" id="live-employee-heading" tabindex="-1">${esc(name)}</h2>
        <p class="live-detail-status">${statusPill(status, status === 'active' ? 'Active now' : '', Boolean(device?.online))}${clockedIn ? `<span class="list-meta">In at ${clockTimeCell(clockedIn, new Date().toDateString())}</span>` : ''}</p></div></div>
      <button type="button" class="btn btn-ghost btn-square btn-sm" data-action="open-person" data-employee="${esc(state.liveSelection)}" aria-label="View employee history">${overviewIcon('external')}</button>
    </div>
    <div role="tablist" class="tabs tabs-box tabs-sm live-detail-tabs" aria-label="Employee live details">
      ${tabs.map(([key, label]) => `<button type="button" role="tab" class="tab${key === state.livePanel ? ' tab-active' : ''}" id="live-panel-${key}" aria-selected="${key === state.livePanel}" aria-controls="live-panel-content" tabindex="${key === state.livePanel ? 0 : -1}" data-live-panel="${key}" data-action="live-panel">${label}</button>`).join('')}
    </div>
    <div role="tabpanel" id="live-panel-content" aria-labelledby="live-panel-${state.livePanel}">${content}</div>
  </div></aside>`;
}

function disclosure(id, title, body, count = '') {
  return `<details class="collapse collapse-arrow dashboard-disclosure bg-base-100" data-disclosure="${id}">
    <summary class="collapse-title"><span>${esc(title)}</span>${count !== '' ? `<span class="list-meta">${esc(count)}</span>` : ''}</summary>
    <div class="collapse-content disclosure-content">${body}</div>
  </details>`;
}

function activityLogControls(logs, offset, showRange) {
  const count = Math.min(logs.length, logsPerPage);
  return `<div class="disclosure-actions list-toolbar">
      ${showRange && count ? `<span class="list-meta">${offset + 1}–${offset + count}</span>` : ''}
      <div class="ml-auto flex flex-wrap items-center gap-2">
        <button type="button" class="btn btn-sm" id="refresh-activity-logs" data-action="refresh" data-log-control>Refresh logs</button>
        ${offset || logs.length > logsPerPage ? `<button type="button" class="btn btn-sm" id="newer-activity-logs" data-action="newer-logs" data-log-control${offset ? '' : ' disabled'}>Newer</button>
        <button type="button" class="btn btn-sm" id="older-activity-logs" data-action="older-logs" data-log-control${logs.length > logsPerPage ? '' : ' disabled'}>Older</button>` : ''}
      </div>
    </div>`;
}

function renderActivityLogPage(logs, offset) {
  const visible = logs.slice(0, logsPerPage);
  const timeFormat = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', second: '2-digit' });
  return `${activityLogControls(logs, offset, true)}
    <div class="table-scroll overflow-x-auto live-logs-scroll" id="activity-log-scroll"><table class="table table-sm table-pin-rows"><thead><tr><th scope="col">Time</th><th scope="col">Device</th><th scope="col">Application</th><th scope="col">Window title</th><th scope="col">Active</th><th scope="col">Idle</th></tr></thead><tbody>${renderActivityLogRows(visible, 'No activity logs in this period', timeFormat)}</tbody></table></div>`;
}

function isUnproductiveLog(log) {
  return /youtube/i.test(log.window_title || '') || ['distracting', 'unproductive'].includes(log.category);
}

function renderActivityLogRows(logs, empty, timeFormat) {
  if (!logs.length) return `<tr><td colspan="6" class="empty-row">${esc(empty)}</td></tr>`;
  return logs.map(log => {
    const title = log.window_title || '';
    const youtube = /youtube/i.test(title);
    const unproductive = isUnproductiveLog(log);
    const label = unproductive
      ? `<span class="badge badge-sm badge-soft badge-error whitespace-nowrap">${youtube ? 'YouTube · Unproductive' : 'Unproductive'}</span>`
      : /claude/i.test(title) ? '<span class="site-tag productive">Claude - Productive</span>' : '';
    const time = timeFormat.format(new Date(log.started_at));
    return `<tr${unproductive ? ' class="bg-error/10"' : ''}>
      <td>${esc(time)}</td>
      <td>${esc(log.device_label || 'Unnamed device')}</td>
      <td><strong>${esc(log.app_name ? displayAppName(log.app_name) : '—')}</strong></td>
      <td class="log-window">${esc(title || '—')} ${label}</td>
      <td>${duration(log.active_seconds)}</td>
      <td>${duration(log.idle_seconds)}</td>
    </tr>`;
  }).join('');
}

function renderEmployeeMessageRows(messages=state.employeeMessages||[]) {
  return messages.length?messages.slice(0,8).map(message=>{
    const status=message.status==='acknowledged'?'Acknowledged':message.status==='delivered'?'Delivered':'Pending delivery';
    return `<article class="manager-message-row" data-message-id="${esc(message.message_id)}"><div><strong>${esc(message.body)}</strong><small>${esc(message.sender_name)} · ${esc(new Date(message.created_at).toLocaleString())}</small></div><span class="badge badge-soft message-status ${esc(message.status)}">${status}</span></article>`;
  }).join(''):'<div class="blank-state">No messages sent</div>';
}

function renderEmployeeMessages(employee) {
  return disclosure('messages', 'Messages', `<form id="employee-message-form" class="manager-message-form">
    <label class="sr-only" for="employee-message-body">Message to ${esc(employee.name)}</label>
    <textarea class="textarea w-full" id="employee-message-body" name="body" maxlength="500" rows="3" placeholder="Write a message…" required></textarea>
    <div class="manager-message-form-footer"><small>Acknowledgements only</small><button class="btn btn-primary" type="submit">Send message</button></div>
  </form><div class="manager-message-history" id="manager-message-history">${renderEmployeeMessageRows()}</div>`);
}

async function refreshEmployeeMessageStatuses() {
  const employee = state.selectedEmployee;
  if(!employee || state.page !== 'person')return;
  try{
    const messages = await api(`/employees/${encodeURIComponent(employee)}/messages`);
    if (state.page !== 'person' || state.selectedEmployee !== employee) return;
    state.employeeMessages = messages;
    const history=$('#manager-message-history');
    if(history)history.innerHTML=renderEmployeeMessageRows();
  }catch{}
}

function renderEmployeeAnalysis(detail, day) {
  const { summary } = detail;
  const scopeLabel = day ? dateLabel.format(new Date(`${day}T00:00:00Z`)) : 'All time';
  const active = Number(summary.active_seconds || 0);
  const idle = Number(summary.idle_seconds || 0);
  return `${metricStrip('Recorded activity', [['Recorded time', duration(active + idle)], ['Active time', duration(active)], ['Idle time', duration(idle)]])}
    <section class="card card-border workspace-card activity-analysis" aria-labelledby="employee-activity-title"><div class="card-body">
      <div class="section-header"><h2 class="card-title" id="employee-activity-title">${day ? 'Hourly activity' : 'Daily activity'}</h2><span class="list-meta">${day ? esc(scopeLabel) : 'Last 7 days'}</span></div>
      ${day ? hourlyActivityChart(detail.hourly) : dailyActivityChart(detail.daily)}
    </div></section>`;
}

function employeeBreakdown(detail) {
  const { summary } = detail;
  const workTime = Number(summary.work_app_active_seconds ?? summary.active_seconds ?? 0);
  const productiveShare = workTime ? Math.round(Number(summary.productive_seconds || 0) / workTime * 100) : 0;
  return `<div class="split-sections"><section><div class="section-header"><h3>Top applications</h3></div>${employeeAppsTable(detail.apps)}</section>
      <section><div class="section-header"><h3>Activity by category</h3><span class="list-meta" title="${productiveShare}% of active work app time">${duration(summary.productive_seconds)} productive</span></div>${categoryBreakdown(detail.productivity)}</section></div>`;
}

async function refreshEmployeePeriod() {
  const cards = $('#employee-period-report');
  const employee = state.selectedEmployee;
  const day = periodDay(state.employeePeriod);
  if (!cards || !employee || $('#page-content').getAttribute('aria-busy') === 'true') return;
  if (day !== state.employeeDay) {
    state.screenshotPlaybackUrl = null;
    state.screenshotPlaybackSegment = null;
    state.selectedActivityHour = null;
    state.historyLogOffset = 0;
    await loadPage(false);
    return;
  }
  if (day !== todayKey()) return;
  const request = pageLoadId;
  try {
    const detail = await api(activityPath(`/reports/employees/${encodeURIComponent(employee)}`, day));
    if (request !== pageLoadId || !cards.isConnected) return;
    const focus = document.activeElement;
    const focusedHour = cards.contains(focus) ? focus.dataset.hour : null;
    const chartScroll = $('.hourly-chart-scroll', cards)?.scrollLeft || 0;
    const appScroll = $('.hourly-apps', cards)?.scrollTop || 0;
    state.employeeDetail = detail;
    cards.innerHTML = renderEmployeeAnalysis(detail, day);
    bindHourlyActivity(cards);
    const breakdown = $('#employee-breakdown');
    if (breakdown) {
      const linkIndex = $$('.legend-link', breakdown).indexOf(focus);
      breakdown.innerHTML = employeeBreakdown(detail);
      bindPageLinks(breakdown);
      if (linkIndex >= 0) $$('.legend-link', breakdown)[linkIndex]?.focus({ preventScroll: true });
    }
    const chart = $('.hourly-chart-scroll', cards);
    if (chart) chart.scrollLeft = chartScroll;
    const apps = $('.hourly-apps', cards);
    if (apps) apps.scrollTop = appScroll;
    if (focusedHour) $$('[data-hour]', cards).find(button => button.dataset.hour === focusedHour)?.focus({ preventScroll: true });
    if (focus?.classList.contains('hourly-apps')) apps?.focus({ preventScroll: true });
    const shiftHistory = $('#employee-shift-history');
    if (shiftHistory) shiftHistory.innerHTML = renderWorkShifts(detail.work_shifts);
  } catch {
    // Keep the last complete report visible if a background refresh fails.
  }
}

function renderWorkShifts(shifts = []) {
  if (!shifts.length) return '<p class="blank-state">No shifts recorded for this period</p>';
  const rows = shifts.map(shift => `<tr><td>${esc(shift.device_label || 'Unnamed device')}</td><td>${clockTimeCell(shift.clocked_in_at)}</td><td>${clockTimeCell(shift.clocked_out_at)}</td></tr>`).join('');
  return `<div class="table-scroll max-h-80 overflow-auto"><table class="table table-sm table-pin-rows">
    <thead><tr><th scope="col">Device</th><th scope="col">Clocked in at</th><th scope="col">Clocked out at</th></tr></thead>
    <tbody>${rows}</tbody>
  </table></div>`;
}

function renderEmployeeDetail() {
  const detail = state.employeeDetail;
  if (!detail) return '<div class="skeleton h-64 w-full"></div>';
  const { employee } = detail;
  const day = state.employeeDay;
  return `<div class="employee-back"><button type="button" class="btn btn-ghost btn-sm" data-action="back-people">← Employees</button></div>
    <section class="card card-border workspace-card profile-card"><div class="card-body">
    <header class="page-heading employee-heading"><div class="profile-identity">${personAvatar(employee.name, true)}<h1>${esc(employee.name)}</h1></div>
      <details class="dropdown dropdown-end actions-menu"><summary class="btn btn-sm">Actions</summary><div class="dropdown-content action-list"><button type="button" class="btn btn-ghost text-error" data-action="delete-employee" data-employee="${esc(employee.employee_id)}">Remove employee</button></div></details>
    </header>
    ${periodPicker(state.employeePeriod, day)}
    </div></section>
    <div class="mb-4" id="employee-period-report">${renderEmployeeAnalysis(detail, day)}</div>
    <div class="disclosure-group">${disclosure('logs', 'Activity logs', renderActivityLogPage(state.employeeActivityLogs, state.historyLogOffset))}${disclosure('shifts', 'Shift history', `<div id="employee-shift-history">${renderWorkShifts(detail.work_shifts)}</div>`)}${disclosure('breakdown', 'Applications and categories', `<div id="employee-breakdown">${employeeBreakdown(detail)}</div>`)}${renderEmployeeMessages(employee)}${renderScreenshotReview()}</div>`;
}
function renderScreenshotReview() {
  const segments = state.screenshotSegments || [];
  const refresh = '<button type="button" class="btn btn-sm" data-action="refresh">Refresh clips</button>';
  if (!segments.length) return disclosure('clips', 'Screen clips', `<div class="blank-state">No screen clips for this period</div>${refresh}`);
  const options = segments.map(segment => {
    const time = new Date(segment.started_at).toLocaleString();
    return `<option value="${esc(segment.uuid)}"${state.screenshotPlaybackSegment === segment.uuid ? ' selected' : ''}>${esc(time)} · ${Number(segment.frame_count)} screenshots</option>`;
  }).join('');
  const playing = segments.find(segment => segment.uuid === state.screenshotPlaybackSegment);
  let player = '';
  if (playing && state.screenshotPlaybackUrl) {
    const capturedAt = Date.parse(playing.started_at);
    const frames = (playing.offsets_ms || []).map((offset, index) => {
      const time = new Date(capturedAt + Number(offset)).toLocaleTimeString();
      return `<option value="${(index + 0.05) / (Number(playing.fps) || 1)}">${esc(time)}</option>`;
    }).join('');
    player = `<video class="screenshot-player" controls playsinline preload="metadata" src="${esc(state.screenshotPlaybackUrl)}"></video>
      <p id="screenshot-playback-error" class="form-error" role="alert"></p>
      ${frames ? `<select id="screenshot-frame-select" class="select select-sm" aria-label="Jump to a screenshot"><option value="">Jump to a screenshot</option>${frames}</select>` : ''}`;
  }
  return disclosure('clips', 'Screen clips', `<div class="screenshot-tools"><select class="select select-sm select-control" id="screenshot-segment-select" aria-label="Choose a screen clip">${options}</select><button type="button" class="btn btn-sm" data-action="play-segment">Play clip</button>${refresh}</div>${player}`, segments.length);
}
function weekStart(day) {
  const weekday = new Date(`${day}T00:00:00Z`).getUTCDay();
  return shiftDay(day, -((weekday + 6) % 7));
}

function selectedReportRange() {
  const today = todayKey();
  const choice = state.reportChoice;
  const custom = choice === 'custom' ? state.reportCustom : null;
  const days = { last7: 7, last30: 30 }[choice];
  const day = !days && !custom && choice !== 'week' ? periodDay(choice) : null;
  const week = day ? weekStart(day) : state.reportWeek || weekStart(custom?.to || today);
  const weekEnd = shiftDay(week, 6);
  const from = custom?.from || (days ? shiftDay(today, 1 - days) : day || week);
  const to = custom?.to || (days ? today : day || (weekEnd > today ? today : weekEnd));
  return { choice, day, today, week, weekEnd, from, to };
}

const reportDayCount = ({ from, to }) => (Date.parse(to) - Date.parse(from)) / 86_400_000 + 1;

function selectReportPreset(choice) {
  if (choice === 'custom') {
    state.reportTab = 'custom';
    renderPage();
  } else if (['last7', 'last30', 'today', 'yesterday'].includes(choice)) {
    state.reportChoice = choice;
    state.reportWeek = null;
    loadPage(false);
  }
}

function reportQuery({ from, to }) {
  return new URLSearchParams({ date_from: from, date_to: to, timezone_name: activityTimeZone });
}

function reportDateRange(from, to) {
  return dateLabel.formatRange(new Date(`${from}T00:00:00Z`), new Date(`${to}T00:00:00Z`));
}

const reportWeekdayLabel = new Intl.DateTimeFormat(undefined, { timeZone: 'UTC', weekday: 'short' });
const reportDayLabel = new Intl.DateTimeFormat(undefined, { timeZone: 'UTC', dateStyle: 'full' });
const reportWeekRangeLabel = new Intl.DateTimeFormat(undefined, { timeZone: 'UTC', month: 'short', day: 'numeric' });

function renderReportWeekPicker({ choice, day, today, week, weekEnd }, prefix = 'report') {
  const range = reportWeekRangeLabel.formatRange(new Date(`${week}T00:00:00Z`), new Date(`${weekEnd}T00:00:00Z`));
  const fullRange = reportDateRange(week, weekEnd);
  const buttons = Array.from({ length: 7 }, (_, index) => {
    const key = shiftDay(week, index);
    const date = new Date(`${key}T00:00:00Z`);
    const selected = key === day;
    return `<button type="button" id="${prefix}-weekday-${index}" class="btn btn-sm btn-ghost h-8 min-w-0 flex-col gap-0 px-0! text-xs! leading-none! sm:flex-row sm:gap-1 sm:px-1.5! ${selected ? 'btn-active bg-base-300' : ''}" data-action="report-select" data-day="${key}" aria-label="${esc(reportDayLabel.format(date))}" aria-pressed="${selected}"${key > today ? ' disabled' : ''}>
      <span class="font-normal">${esc(reportWeekdayLabel.format(date))}</span><span class="tabular-nums">${date.getUTCDate()}</span>
    </button>`;
  }).join('');
  return `<section id="${prefix}-week-picker" class="mb-4 flex flex-wrap items-center gap-x-1.5 gap-y-1 border-b border-base-300 pb-2 sm:gap-x-4" aria-label="Report period">
    <div class="join shrink-0" role="group" aria-label="Quick periods">
      <button type="button" id="${prefix}-today" class="btn btn-sm join-item h-8 px-1.5! text-xs! sm:px-2! ${choice === 'today' ? 'btn-active bg-base-300!' : ''}" data-action="report-select" data-day="today" aria-pressed="${choice === 'today'}">Today</button>
      <button type="button" id="${prefix}-yesterday" class="btn btn-sm join-item h-8 px-1.5! text-xs! sm:px-2! ${choice === 'yesterday' ? 'btn-active bg-base-300!' : ''}" data-action="report-select" data-day="yesterday" aria-pressed="${choice === 'yesterday'}">Yesterday</button>
      ${prefix === 'report' ? `<button type="button" id="report-whole-week" class="btn btn-sm join-item h-8 px-1.5! text-xs! sm:px-2! ${choice === 'week' ? 'btn-active bg-base-300!' : ''}" data-action="report-week" data-day="${week}" aria-label="Whole week" aria-pressed="${choice === 'week'}"><span class="hidden sm:inline">Whole </span>Week</button>` : ''}
    </div>
    <div class="flex shrink-0 items-center" role="group" aria-label="Browse weeks">
      <button type="button" id="${prefix}-previous-week" class="btn btn-sm btn-ghost btn-square h-8 w-6 sm:w-7" data-action="report-week" data-day="${shiftDay(week, -7)}" aria-label="Previous week"${week <= '0001-01-07' ? ' disabled' : ''}>&lsaquo;</button>
      <span class="text-xs whitespace-nowrap text-base-content/70" id="${prefix}-week-label" title="${esc(fullRange)}" aria-label="${esc(fullRange)}">${esc(range)}</span>
      <button type="button" id="${prefix}-next-week" class="btn btn-sm btn-ghost btn-square h-8 w-6 sm:w-7" data-action="report-week" data-day="${shiftDay(week, 7)}" aria-label="Next week"${weekEnd >= today ? ' disabled' : ''}>&rsaquo;</button>
    </div>
    <div class="grid w-full grid-cols-7 gap-px sm:w-auto sm:gap-1" role="group" aria-labelledby="${prefix}-week-label">${buttons}</div>
  </section>`;
}

const reportsTabs = [
  ['activity', 'Activity', 'chart'], ['applications', 'Applications', 'grid'],
  ['employees', 'Employees', 'people'], ['productivity', 'Productivity', 'target'],
  ['custom', 'Custom', 'calendar'],
];

function reportTrendSeries(rows, range) {
  const days = reportDayCount(range);
  const step = Math.max(1, Math.ceil(days / 30));
  const series = Array.from({ length: Math.ceil(days / step) }, (_, index) => {
    const day = shiftDay(range.from, index * step);
    const through = shiftDay(range.from, Math.min(days, (index + 1) * step) - 1);
    return { day, through: step > 1 ? through : null, active: 0, idle: 0 };
  });
  const from = Date.parse(range.from);
  for (const row of rows) {
    const interval = series[Math.floor((Date.parse(row.day) - from) / (step * 86_400_000))];
    if (!interval) continue;
    interval.active += Number(row.active_seconds || 0);
    interval.idle += Number(row.idle_seconds || 0);
  }
  return series;
}

function reportCard(title, body, { subtitle = '', extraClass = '' } = {}) {
  return `<section class="card card-border workspace-card overview-card report-card ${extraClass}"><div class="card-body">
    <div class="section-header"><div><h2 class="card-title">${esc(title)}</h2>${subtitle ? `<p class="list-meta">${esc(subtitle)}</p>` : ''}</div></div>
    ${body}
  </div></section>`;
}

function reportApplicationUsage(apps, tracked) {
  const palette = ['#245bbf', '#ad5a00', '#713db5', '#007a65', '#5b6473'];
  const top = apps.slice(0, 4).map(app => ({ name: displayAppName(app.app_name), seconds: trackedSeconds(app) }));
  const leftover = Math.max(0, tracked - top.reduce((sum, app) => sum + app.seconds, 0));
  if (leftover > 0) top.push({ name: 'Others', seconds: leftover });
  let edge = 0;
  const segments = top.map((app, index) => {
    const start = edge;
    edge = Math.min(100, edge + app.seconds / tracked * 100);
    return `${palette[index]} ${start}% ${edge}%`;
  });
  return reportCard('Application usage', tracked ? `<div class="report-application-usage">
    <div class="report-donut" style="--report-slices:${segments.join(', ')}" role="img" aria-label="${esc(formatOverviewTime(tracked))} total tracked in applications">
      <div><strong>${formatOverviewTime(tracked)}</strong><span>Total</span></div>
    </div>
    <dl class="report-donut-key">${top.map(({ name, seconds }, index) => `<div><dt><i style="background:${palette[index]}" aria-hidden="true"></i>${esc(name)}</dt><dd>${formatOverviewTime(seconds)}</dd><dd class="list-meta">${Math.round(seconds / tracked * 100)}%</dd></div>`).join('')}</dl>
  </div>` : '<p class="blank-state">No application activity in this period.</p>', { subtitle: 'Total time spent by application' });
}

function reportEmployeeName(person) {
  return `<span class="table-identity">${personAvatar(person.name)}<button class="row-link" type="button" data-action="report-employee" data-employee="${esc(person.employee_id)}" aria-label="View report for ${esc(person.name)}">${esc(person.name)}</button></span>`;
}

function reportEmployeeRanking(employees) {
  const top = employees.filter(person => Number(person.active_seconds) > 0)
    .sort((a, b) => Number(b.active_seconds) - Number(a.active_seconds)).slice(0, 3);
  const max = Number(top[0]?.active_seconds || 1);
  return reportCard('Top employees', top.length ? `<ol class="report-employee-rank">${top.map((person, index) => `<li><span class="report-rank-number">${index + 1}</span>${reportEmployeeName(person)}
    <progress class="progress progress-primary" value="${Number(person.active_seconds)}" max="${max}" aria-label="Relative active time"></progress><strong>${formatOverviewTime(Number(person.active_seconds))}</strong></li>`).join('')}</ol>` : '<p class="blank-state">No employee activity in this period.</p>', { subtitle: 'By active time' });
}

function reportDailySummary(daily, range, totalEmployees) {
  const byDay = new Map(daily.map(row => [row.day, row]));
  for (let index = 0; index < Math.min(3, reportDayCount(range)); index++) {
    const day = shiftDay(range.to, -index);
    if (!byDay.has(day)) byDay.set(day, { day, active_employees: 0 });
  }
  const rows = [...byDay.values()].sort((a, b) => b.day.localeCompare(a.day)).map(row => {
    const date = new Date(`${row.day}T00:00:00Z`);
    const rate = activityRate(row);
    return `<tr><td><button type="button" class="row-link" data-action="report-day" data-day="${esc(row.day)}">${esc(reportWeekdayLabel.format(date))}, ${esc(overviewDate.format(date))}</button></td>
      <td>${formatOverviewTime(trackedSeconds(row))}</td><td>${rate === null ? '—' : `${rate}%`}</td><td>${Number(row.active_employees || 0)} / ${totalEmployees}</td></tr>`;
  }).join('');
  return reportCard('Daily summary', `<div class="table-scroll overflow-x-auto report-daily-scroll"><table class="table table-sm table-pin-rows">
    <thead><tr><th scope="col">Date</th><th scope="col">Work time</th><th scope="col">Activity rate</th><th scope="col">Active employees</th></tr></thead><tbody>${rows}</tbody></table></div>`);
}

function reportDetailTable(headers, rows, empty) {
  if (!rows.length) return `<p class="blank-state">${esc(empty)}</p>`;
  return `<div class="table-scroll overflow-x-auto"><table class="table table-sm"><thead><tr>${headers.map(label => `<th scope="col">${esc(label)}</th>`).join('')}</tr></thead>
    <tbody>${rows.map(cells => `<tr>${cells.map(value => `<td>${value}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}

function reportEmployeeAttention(employees) {
  const now = Date.now();
  const entries = employees.flatMap(person => {
    const tracked = trackedSeconds(person);
    const idle = Number(person.idle_seconds || 0);
    const lastSeen = Date.parse(person.last_seen);
    const issues = [];
    if (!tracked) issues.push('No activity in this period');
    if (!lastSeen || now - lastSeen > 86_400_000) issues.push(lastSeen ? `Last device check-in ${relativeTime(person.last_seen)}` : 'No device check-in');
    if (tracked >= 3600 && idle / tracked >= 0.5) issues.push(`${Math.round(idle / tracked * 100)}% of tracked time idle`);
    return issues.length ? [{ name: person.name, issues }] : [];
  });
  if (!entries.length) return '';
  const rows = entries.map(({ name, issues }) => `<li class="py-2"><strong>${esc(name)}</strong><p class="list-meta">${issues.map(esc).join(' · ')}</p></li>`).join('');
  return `<div class="disclosure-group mt-4">${disclosure('attention', 'Needs attention', `<ul class="divide-y divide-base-300">${rows}</ul>`, entries.reduce((sum, entry) => sum + entry.issues.length, 0))}</div>`;
}

function renderReportMetrics(report, range) {
  const tracked = trackedSeconds(report.summary);
  const prior = state.reportComparison?.summary;
  const previousTracked = trackedSeconds(prior);
  const rate = activityRate(report.summary);
  const previousRate = activityRate(prior);
  const active = report.employees.filter(person => Number(person.active_seconds) > 0).length;
  const average = report.employees.length ? tracked / (reportDayCount(range) * report.employees.length) : 0;
  const change = previousTracked ? Math.round((tracked - previousTracked) / previousTracked * 100) : null;
  const comparison = 'Compared with the preceding period';
  return `<div class="overview-metrics live-metrics report-metrics" aria-label="Report metrics">
    ${overviewMetric('Total work time', formatOverviewTime(tracked), 'clock', 'active', { change, changeUnit: '%', comparison, description: 'Total active and idle time in the selected period' })}
    ${overviewMetric('Avg. daily time', formatOverviewTime(average), 'screen', 'accent', { change, changeUnit: '%', comparison, description: 'Average tracked time per employee per calendar day' })}
    ${overviewMetric('Avg. activity rate', rate === null ? '—' : `${rate}%`, 'pulse', 'away', { change: rate !== null && previousRate !== null ? rate - previousRate : null, comparison })}
    ${overviewMetric('Active employees', `${active} <span class="live-metric-total">/ ${report.employees.length}</span>`, 'people', 'accent', { description: 'Employees with active time in the selected period' })}
  </div>`;
}

function renderCustomReportFilters(range) {
  return `<section class="card card-border workspace-card report-custom"><div class="card-body">
    <div class="join report-mobile-presets" role="group" aria-label="Recent periods">
      <button type="button" class="btn btn-sm join-item" data-action="report-preset" data-day="last7">Last 7 days</button>
      <button type="button" class="btn btn-sm join-item" data-action="report-preset" data-day="last30">Last 30 days</button>
    </div>
    ${renderReportWeekPicker(range)}
    <form id="report-custom-form" class="report-custom-form">
      <label>From <input class="input input-sm" type="date" name="from" min="0001-01-01" max="${range.today}" value="${range.from}" required></label>
      <label>To <input class="input input-sm" type="date" name="to" min="0001-01-01" max="${range.today}" value="${range.to}" required></label>
      <button type="submit" class="btn btn-sm">Apply range</button><p class="form-error" role="alert"></p>
    </form>
  </div></section>`;
}

function renderReports() {
  const report = state.report;
  const range = state.reportRange;
  const { summary, productivity, employees, daily } = report;
  const apps = report.apps.map(app => ({ ...app, active_seconds: Number(app.seconds || 0) }))
    .filter(app => trackedSeconds(app) > 0).sort((a, b) => trackedSeconds(b) - trackedSeconds(a));
  const applications = reportApplicationUsage(apps, trackedSeconds(summary));
  const tab = state.reportTab;
  let content;
  if (tab === 'applications') {
    content = `<div class="report-grid">${applications}${reportCard('Applications', reportDetailTable(
      ['Application', 'Active', 'Idle', 'Tracked'], apps.map(app => [esc(displayAppName(app.app_name)), duration(app.active_seconds), duration(app.idle_seconds), formatOverviewTime(trackedSeconds(app))]),
      'No app activity in this period.'))}</div>`;
  } else if (tab === 'employees') {
    content = reportCard('Employee activity', reportDetailTable(['Employee', 'Active', 'Idle', 'Productive'],
      employees.map(person => [reportEmployeeName(person), duration(person.active_seconds), duration(person.idle_seconds), duration(person.productive_seconds)]),
      'No employees in this workspace.')) + reportEmployeeAttention(employees);
  } else if (tab === 'productivity') {
    const productive = productivity.find(row => row.category === 'productive');
    const total = productivity.reduce((sum, row) => sum + Number(row.seconds), 0);
    const share = total ? `<p class="report-productivity-share"><strong>${Math.round(Number(productive?.seconds || 0) / total * 100)}%</strong> of work app time was productive</p>` : '';
    content = `<div class="report-grid">${reportCard('Productivity by category', share + categoryBreakdown(productivity))}
      ${reportCard('Productive time by employee', reportDetailTable(['Employee', 'Productive time'], employees.slice()
        .sort((a, b) => Number(b.productive_seconds) - Number(a.productive_seconds))
        .map(person => [reportEmployeeName(person), duration(person.productive_seconds)]), 'No employees in this workspace.'))}</div>`;
  } else {
    const series = reportTrendSeries(daily, range);
    content = `<div class="report-grid">
      ${reportCard('Activity trend', renderActivityChart(series), { subtitle: 'Team active vs. idle time', extraClass: 'report-trend' })}
      ${applications}
    </div><div class="report-grid report-grid-bottom">${reportEmployeeRanking(employees)}${reportDailySummary(daily, range, employees.length)}</div>`;
  }
  $('#report-range-select').value = ['last7', 'last30', 'today', 'yesterday'].includes(range.choice) ? range.choice : 'custom';
  return `<header class="page-heading overview-heading report-heading">
    <div><h1>Reports</h1><p>Insights on productivity, app usage, and team activity.</p></div>
    <button class="btn btn-primary report-export" type="button" data-action="export-report">${overviewIcon('download')}Export report</button>
  </header>
  <nav class="tabs tabs-box reports-tabs" role="tablist" aria-label="Report views">${reportsTabs.map(([value, label, icon]) => `<button type="button" class="tab${value === tab ? ' tab-active' : ''}" id="report-tab-${value}" role="tab" aria-selected="${value === tab}" aria-controls="report-tab-panel" tabindex="${value === tab ? 0 : -1}" data-report-tab="${value}" data-action="report-tab">${overviewIcon(icon)}${label}</button>`).join('')}</nav>
  <div id="report-tab-panel" role="tabpanel" aria-labelledby="report-tab-${tab}">
    ${tab === 'custom' ? renderCustomReportFilters(range) : ''}
    ${renderReportMetrics(report, range)}
    ${content}
  </div>`;
}

function exportReport() {
  const { apps, daily, employees, productivity } = state.report;
  const tab = state.reportTab;
  const { from, to } = state.reportRange;
  let headers, rows;
  if (tab === 'applications') {
    headers = ['Application', 'Active seconds', 'Idle seconds'];
    rows = apps.map(app => [displayAppName(app.app_name), app.seconds, app.idle_seconds || 0]);
  } else if (tab === 'employees') {
    headers = ['Employee', 'Active seconds', 'Idle seconds', 'Productive seconds'];
    rows = employees.map(person => [person.name, person.active_seconds, person.idle_seconds, person.productive_seconds]);
  } else if (tab === 'productivity') {
    headers = ['Category', 'Active seconds'];
    rows = productivity.map(row => [categoryName(row.category), row.seconds]);
  } else {
    headers = ['Date', 'Active seconds', 'Idle seconds', 'Active employees'];
    rows = daily.map(row => [row.day, row.active_seconds, row.idle_seconds, row.active_employees || 0]);
  }
  const quote = value => {
    const cell = String(value ?? '');
    const safe = typeof value === 'string' && /^[\s]*[=+\-@]/.test(cell) ? `'${cell}` : cell;
    return `"${safe.replaceAll('"', '""')}"`;
  };
  const csv = [headers, ...rows].map(row => row.map(quote).join(',')).join('\r\n');
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = `mycelium-${tab}-${from}-to-${to}.csv`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const appCategoryGroups = [
  { key: 'productive', label: 'Productive', description: 'Apps that support work', icon: 'target', color: 'var(--color-success)' },
  { key: 'neutral', label: 'Neutral', description: 'General-purpose apps', icon: 'stack', color: '#245bbf' },
  { key: 'distracting', label: 'Unproductive', description: 'Apps classified as distractions', icon: 'pulse', color: 'var(--chart-unproductive)' },
  { key: 'uncategorized', label: 'Uncategorized', description: 'Apps awaiting a rule', icon: 'grid', color: 'var(--chart-uncategorized)' },
];

function categoryApplications() {
  const rules = new Map(state.categories.map(rule => [rule.app_name, rule]));
  const names = new Map(state.discoveredApps.map(app => [app.app_name, app]));
  for (const name of rules.keys()) if (!names.has(name)) names.set(name, { app_name: name });
  return [...names.values()].map(app => {
    const rule = rules.get(app.app_name);
    const utility = app.is_utility || isUtilityApp(app.app_name);
    return { ...app, rule, group: utility ? 'utility' : rule?.category || 'uncategorized', seconds: trackedSeconds(app) };
  }).sort((a, b) => b.seconds - a.seconds || a.app_name.localeCompare(b.app_name));
}

function renderCategoryUsage(groups, total) {
  if (!total) return '<p class="blank-state">No tracked app time in this period.</p>';
  let edge = 0;
  const slices = groups.filter(group => group.seconds > 0).map(group => {
    const start = edge;
    edge += group.seconds / total * 100;
    return `${group.color} ${start}% ${edge}%`;
  });
  return `<div class="report-application-usage category-usage">
    <div class="report-donut" style="--report-slices:${slices.join(', ')}" role="img" aria-label="${esc(formatOverviewTime(total))} total tracked in categories"><div><strong>${formatOverviewTime(total)}</strong><span>Total</span></div></div>
    <dl class="report-donut-key category-usage-key">${groups.map(group => `<div><dt><i style="background:${group.color}" aria-hidden="true"></i>${group.label}</dt><dd>${Math.round(group.seconds / total * 100)}%</dd></div>`).join('')}</dl>
  </div>`;
}

function renderCategoryRules(apps, scope) {
  const group = appCategoryGroups.find(group => group.key === scope);
  const title = group ? `${group.label} applications` : scope === 'utility' ? 'Excluded Windows utilities' : 'Application rules';
  const rows = apps.filter(app => scope === 'all' ? app.group !== 'utility' : app.group === scope).map(app => {
    const name = app.app_name;
    return `<tr data-search="${esc(name)}"><td class="identity-cell"><strong title="${esc(name)}">${esc(displayAppName(name))}</strong></td><td>${esc(appCategoryGroups.find(group => group.key === app.group)?.label || 'Excluded utility')}</td><td>${formatOverviewTime(app.seconds)}</td><td><div class="row-actions">
      ${scope === 'utility' ? '' : `<button type="button" class="btn btn-sm" data-action="edit-category" data-app="${esc(name)}">${app.rule ? 'Edit' : 'Categorize'}</button>`}
      ${app.rule ? `<button type="button" class="btn btn-ghost btn-sm" data-action="delete-category" data-app="${esc(name)}">Remove</button>` : ''}
    </div></td></tr>`;
  }).join('');
  return `<section class="card card-border workspace-card page-section category-rules" id="category-rules" aria-labelledby="category-rules-title"><div class="card-body">
    <div class="section-header list-toolbar"><h2 class="card-title" id="category-rules-title" tabindex="-1">${title}</h2><div class="table-tools">
      <input class="input input-sm search-box" id="category-search" data-list-filter aria-label="Search application rules" placeholder="Search applications…">
      <button type="button" class="btn btn-sm" data-action="close-category-rules">Close</button>
    </div></div>
    <div class="table-scroll overflow-x-auto"><table class="table table-sm categories-table"><thead><tr><th scope="col">Application</th><th scope="col">Category</th><th scope="col">Tracked time</th><th scope="col">Actions</th></tr></thead><tbody id="category-rows">${rows || '<tr><td colspan="4" class="empty-row">No applications in this group.</td></tr>'}</tbody></table></div>
  </div></section>`;
}

function renderCategories() {
  const apps = categoryApplications();
  const groups = appCategoryGroups.map(group => {
    const members = apps.filter(app => app.group === group.key);
    return { ...group, apps: members, seconds: members.reduce((sum, app) => sum + app.seconds, 0) };
  });
  const total = groups.reduce((sum, group) => sum + group.seconds, 0);
  const appCount = groups.reduce((sum, group) => sum + group.apps.length, 0);
  const top = groups.reduce((best, group) => group.seconds > (best?.seconds || 0) ? group : best, null);
  const filters = [{ key: 'all', label: 'All Categories' }, ...groups.filter(group => group.key !== 'uncategorized')];
  const rows = groups.map(group => {
    const share = total ? group.seconds / total * 100 : 0;
    const previews = group.apps.slice(0, 3).map(({ app_name: name }) => `<span title="${esc(displayAppName(name))}">${overviewAppIcon(name)}</span>`).join('');
    const remaining = group.apps.length - 3;
    return `<tr data-category-group="${group.key}" data-search="${esc(`${group.label} ${group.description} ${group.apps.map(app => `${app.app_name} ${displayAppName(app.app_name)}`).join(' ')}`)}"${state.categoryFilter === 'all' || state.categoryFilter === group.key ? '' : ' hidden'}>
      <th scope="row"><button class="category-identity" type="button" data-action="open-category-rules" data-group="${group.key}"><span class="category-icon">${overviewIcon(group.icon)}</span><span><strong>${group.label}</strong><small>${group.description}</small></span></button></th>
      <td><div class="category-app-previews" aria-label="${group.apps.length} applications">${previews || '—'}${remaining > 0 ? `<span class="badge badge-sm">+${remaining}</span>` : ''}</div></td>
      <td><strong>${formatOverviewTime(group.seconds)}</strong></td>
      <td><div class="category-share"><progress class="progress progress-primary" value="${share}" max="100" aria-hidden="true"></progress><span>${Math.round(share)}%</span></div></td>
    </tr>`;
  }).join('');
  const management = [
    ['tag', 'Categorize applications', 'Assign rules to uncategorized apps', 'uncategorized'],
    ['grid', 'Application rules', 'Review or change app classifications', 'all'],
    ['filter', 'Automatic utility exclusion', 'Review excluded Windows tools', 'utility'],
  ].map(([icon, title, description, group]) => `<button class="category-manage-item" type="button" data-action="open-category-rules" data-group="${group}"><span class="category-icon">${overviewIcon(icon)}</span><span><strong>${title}</strong><small>${description}</small></span>${overviewIcon('arrow')}</button>`).join('');
  return `<header class="page-heading overview-heading report-heading"><div><h1>App Categories</h1><p>Classify applications and analyze time spent by category.</p></div>
    <button class="btn btn-primary report-export" type="button" data-action="add-category">${overviewIcon('plus')}Add category rule</button>
  </header>
  <div class="overview-metrics live-metrics category-metrics" aria-label="Category metrics">
    ${overviewMetric('Total applications', appCount, 'stack', 'accent', { description: 'Discovered and configured work apps' })}
    ${overviewMetric('Categories', groups.length, 'grid', 'away')}
    ${overviewMetric('Tracked time', formatOverviewTime(total), 'clock', 'active')}
    ${overviewMetric('Top category', top?.label || '—', 'trend', 'accent')}
  </div>
  <div class="join report-mobile-presets category-mobile-period" role="group" aria-label="Category date range">
    <button class="btn btn-sm join-item" type="button" data-action="overview-period" data-overview-period="7" aria-pressed="${state.overviewDays === 7}">Last 7 days</button>
    <button class="btn btn-sm join-item" type="button" data-action="overview-period" data-overview-period="30" aria-pressed="${state.overviewDays === 30}">Last 30 days</button>
  </div>
  <div class="category-dashboard">
    <section class="card card-border workspace-card overview-card category-overview" aria-label="Category breakdown"><div class="card-body">
      <div class="live-toolbar category-toolbar">
        <div class="join live-filters" role="group" aria-label="Filter categories">${filters.map(({ key, label }) => `<button type="button" class="btn btn-sm join-item" data-category-filter="${key}" aria-pressed="${key === state.categoryFilter}">${label}</button>`).join('')}</div>
        <label class="live-search">${overviewIcon('search')}<input type="search" class="input input-sm" id="category-group-search" data-list-filter aria-label="Search categories or applications" placeholder="Search categories…"></label>
      </div>
      <div class="table-scroll overflow-x-auto"><table class="table table-sm category-summary-table"><thead><tr><th scope="col">Category</th><th scope="col">Applications</th><th scope="col">Total time</th><th scope="col">Usage share</th></tr></thead><tbody>${rows}<tr id="category-no-matches" hidden><td class="empty-row" colspan="4">No matching categories</td></tr></tbody></table></div>
    </div></section>
    <div class="category-side">
      ${reportCard('Time by category', renderCategoryUsage(groups, total))}
      ${reportCard('Manage categories', `<div class="category-manage">${management}</div>`)}
    </div>
  </div>
  ${state.categoryRules ? renderCategoryRules(apps, state.categoryRules) : ''}`;
}
function bindPageLinks(root) {
  $$('[data-page]', root).forEach(link => link.onclick = () => navigate(link.dataset.page));
}

function bindPageActions() {
  bindPageLinks($('#page-content'));
  bindHourlyActivity($('#page-content'));
  const categorySearch = $('#category-group-search');
  if (categorySearch) {
    const controls = $$('[data-category-filter]');
    const rows = $$('[data-category-group]');
    const filter = () => {
      const query = categorySearch.value.trim().toLowerCase();
      for (const row of rows) {
        const matchesGroup = state.categoryFilter === 'all' || state.categoryFilter === row.dataset.categoryGroup;
        row.hidden = !matchesGroup || !row.dataset.search.toLowerCase().includes(query);
      }
      $('#category-no-matches').hidden = rows.some(row => !row.hidden);
    };
    categorySearch.addEventListener('input', filter);
    for (const control of controls) control.addEventListener('click', () => {
      state.categoryFilter = control.dataset.categoryFilter;
      for (const button of controls) button.setAttribute('aria-pressed', String(button === control));
      filter();
    });
    filter();
  }
  const screenshotPlayer = $('.screenshot-player');
  const screenshotError = $('#screenshot-playback-error');
  screenshotPlayer?.addEventListener('error', () => {
    screenshotError.textContent = 'Could not play this clip. Select Play clip to request a new link.';
  });
  $('#screenshot-frame-select')?.addEventListener('change', event => {
    if (!event.currentTarget.value) return;
    screenshotPlayer.pause();
    screenshotPlayer.currentTime = Number(event.currentTarget.value);
  });
  $$('[data-action]', $('#page-content')).forEach(el=>el.addEventListener('click', actionHandler));
  $$('.clickable-row').forEach(el=>el.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();el.click()}}));
  $$('[data-period-picker] [data-period]').forEach(button => button.addEventListener('click', () => selectActivityPeriod(button.dataset.period)));
  $('#period-date')?.addEventListener('change', event => {
    const input = event.currentTarget;
    if (!validPeriod(input.value)) {
      input.value = (state.page === 'people' ? state.peopleDay : state.employeeDay) || '';
      return;
    }
    selectActivityPeriod(input.value);
  });
  $('#people-sort')?.addEventListener('change', event => {
    state.peopleSort = event.currentTarget.value;
    if ($('#page-content').getAttribute('aria-busy') === 'true') return;
    renderPage();
    $('#people-sort')?.focus({ preventScroll: true });
  });
  for (const tablist of $$('.live-detail-tabs, .reports-tabs')) tablist.addEventListener('keydown', event => {
    const tabs = $$('[role="tab"]', event.currentTarget);
    const index = tabs.indexOf(document.activeElement);
    const targets = { ArrowLeft: (index - 1 + tabs.length) % tabs.length, ArrowRight: (index + 1) % tabs.length, Home: 0, End: tabs.length - 1 };
    if (!Object.hasOwn(targets, event.key)) return;
    event.preventDefault();
    const target = tabs[targets[event.key]];
    target.focus();
    target.click();
  });
  for (const list of ['activity', 'category', 'people']) {
    const input = $(`#${list}-search`);
    if (!input) continue;
    const statusKey = { activity: 'liveStatus', people: 'employeeStatus' }[list];
    const statusControls = statusKey ? $$(`[data-${list === 'people' ? 'employee' : 'live'}-status]`) : [];
    const rows = $(`#${list}-rows`);
    const items = $$('tr[data-search]', rows);
    if (!items.length) continue;
    const empty = rows.insertRow();
    const emptyCell = empty.insertCell();
    emptyCell.colSpan = items[0].cells.length;
    emptyCell.className = 'empty-row';
    emptyCell.textContent = 'No matches';
    const filter = () => {
      const query = input.value.trim().toLowerCase();
      let matches = 0;
      for (const item of items) {
        const matchesText = `${item.dataset.search || ''} ${item.textContent}`.toLowerCase().includes(query);
        const matchesStatus = !statusKey || state[statusKey] === 'all' || item.dataset.status === state[statusKey];
        item.classList.toggle('hidden', !matchesText || !matchesStatus);
        if (matchesText && matchesStatus) matches++;
      }
      empty.classList.toggle('hidden', matches > 0);
      if (list === 'people') updateEmployeeSelection();
    };
    input.addEventListener('input', filter);
    for (const control of statusControls) control.addEventListener('click', () => {
      state[statusKey] = control.dataset[statusKey];
      for (const option of statusControls) option.setAttribute('aria-pressed', String(option === control));
      filter();
    });
    filter();
  }
  $('#people-rows')?.addEventListener('change', event => {
    const input = event.target;
    if (!input.matches('[data-select-employee]')) return;
    if (input.checked) state.selectedEmployees.add(input.dataset.selectEmployee);
    else state.selectedEmployees.delete(input.dataset.selectEmployee);
    updateEmployeeSelection();
  });
  $('#select-employees')?.addEventListener('change', event => {
    const checked = event.currentTarget.checked;
    for (const input of $$('#people-rows tr:not(.hidden) [data-select-employee]:enabled')) {
      input.checked = checked;
      if (checked) state.selectedEmployees.add(input.dataset.selectEmployee);
      else state.selectedEmployees.delete(input.dataset.selectEmployee);
    }
    updateEmployeeSelection();
  });
  $('#employee-message-form')?.addEventListener('submit',sendEmployeeMessage);
  $('#report-custom-form')?.addEventListener('submit', event => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const from = String(data.get('from'));
    const to = String(data.get('to'));
    if (!validPeriod(from) || !validPeriod(to) || from > to) {
      $('.form-error', event.currentTarget).textContent = 'Choose a valid date range.';
      return;
    }
    state.reportChoice = 'custom';
    state.reportCustom = { from, to };
    state.reportWeek = null;
    loadPage(false);
  });
}

function updateEmployeeSelection() {
  const selectAll = $('#select-employees');
  if (!selectAll) return;
  const visible = $$('#people-rows tr:not(.hidden) [data-select-employee]:enabled');
  const checked = visible.filter(input => input.checked).length;
  selectAll.disabled = !visible.length;
  selectAll.checked = visible.length > 0 && checked === visible.length;
  selectAll.indeterminate = checked > 0 && checked < visible.length;
  const count = state.people.filter(person => person.email && state.selectedEmployees.has(person.employee_id)).length;
  const copy = $('#copy-employee-emails');
  copy.classList.toggle('hidden', !count);
  copy.textContent = `Copy ${count} selected email${count === 1 ? '' : 's'}`;
}
function selectActivityPeriod(period) {
  if (!validPeriod(period)) return;
  if (state.page === 'people') state.peoplePeriod = period;
  else if (state.page === 'person') {
    state.employeePeriod = period;
    state.screenshotPlaybackUrl = null;
    state.screenshotPlaybackSegment = null;
    state.selectedActivityHour = null;
    state.historyLogOffset = 0;
  }
  updateRoute(state.page);
  loadPage(false);
}
function renderEmployeeReportDay({ day, clock_ins, apps }, today) {
  const label = day === today ? 'Today' : day === shiftDay(today, -1)
    ? 'Yesterday' : reportDayLabel.format(new Date(`${day}T00:00:00Z`));
  const clockIns = clock_ins.map(value => clockTimeCell(value, new Date(value).toDateString())).join(', ');
  const appRows = apps.map(app => `<tr><td>${esc(displayAppName(app.app_name))}</td><td class="numeric">${duration(app.active_seconds)}</td><td class="numeric">${duration(app.idle_seconds)}</td></tr>`).join('');
  return `<section id="employee-report-day-${esc(day)}" class="border-b border-base-300 py-3" aria-labelledby="employee-report-label-${esc(day)}">
    <h3 id="employee-report-label-${esc(day)}" class="font-semibold"><time datetime="${esc(day)}">${esc(label)}</time></h3>
    <p class="list-meta mt-1">${clockIns ? `Clocked in at ${clockIns}` : 'No clock-in recorded'}</p>
    <h4 class="mt-3 font-medium">Applications</h4>
    ${appRows ? `<div class="table-scroll overflow-x-auto"><table class="table table-sm"><thead><tr><th scope="col">Application</th><th scope="col" class="numeric">Active</th><th scope="col" class="numeric">Idle</th></tr></thead><tbody>${appRows}</tbody></table></div>` : '<p class="list-meta mt-1">No app activity</p>'}
  </section>`;
}

function openEmployeeReport(employeeId) {
  const employee = state.report.employees.find(row => row.employee_id === employeeId);
  if (!employee) return;
  const today = todayKey();
  const initial = state.reportRange.to === today ? 'today' : state.reportRange.to;
  const dialog = showModal(employee.name, '', `
    <div id="employee-report-picker"></div>
    <input type="date" id="employee-report-date" class="input input-sm mb-2 w-auto" aria-label="Choose report date" min="0001-01-01" max="${today}" value="${periodDay(initial)}">
    <p id="employee-report-error" class="form-error" role="alert"></p>
    <div id="employee-report-days" class="max-h-[52dvh] overflow-y-auto overscroll-contain pe-2" role="region" aria-label="Daily employee activity" tabindex="0"></div>`);
  const picker = $('#employee-report-picker', dialog);
  const input = $('#employee-report-date', dialog);
  const days = $('#employee-report-days', dialog);
  const error = $('#employee-report-error', dialog);
  let requestId = 0;
  let loadedWeek = '';
  let selected = periodDay(initial);

  async function selectDay(choice) {
    if (choice === 'all' || !validPeriod(choice)) return;
    const day = periodDay(choice);
    const week = weekStart(day);
    const weekEnd = shiftDay(week, 6);
    const to = weekEnd > today ? today : weekEnd;
    const from = to < weekEnd ? shiftDay(to, -6) : week;
    const request = ++requestId;
    const focus = document.activeElement?.id;
    error.textContent = '';
    picker.innerHTML = renderReportWeekPicker({ choice, day, today, week, weekEnd }, 'employee-report');
    input.value = day;
    const button = focus && document.getElementById(focus);
    if (button && picker.contains(button)) (button.disabled ? input : button).focus({ preventScroll: true });
    try {
      if (loadedWeek !== week) {
        loadedWeek = '';
        days.replaceChildren();
        days.setAttribute('aria-busy', 'true');
        const report = await api(`/reports/employees/${encodeURIComponent(employeeId)}/daily?${reportQuery({ from, to })}`);
        if (request !== requestId || !dialog.open) return;
        days.innerHTML = [...report.days].reverse().map(entry => renderEmployeeReportDay(entry, today)).join('');
        loadedWeek = week;
      }
      selected = day;
      const section = $(`#employee-report-day-${day}`, days);
      if (section) days.scrollTop += section.getBoundingClientRect().top - days.getBoundingClientRect().top;
    } catch (err) {
      if (request !== requestId || !dialog.open) return;
      error.textContent = err.message;
    } finally {
      if (request === requestId) days.removeAttribute('aria-busy');
    }
  }

  picker.addEventListener('click', event => {
    const button = event.target.closest('button[data-day]');
    if (!button || button.disabled) return;
    let choice = button.dataset.day;
    if (button.dataset.action === 'report-week') {
      const end = shiftDay(choice, 6);
      choice = end > today ? today : end;
    }
    selectDay(choice);
  });
  input.addEventListener('change', () => {
    if (validPeriod(input.value)) selectDay(input.value);
    else input.value = selected;
  });
  selectDay(initial);
}

async function openReportDrilldown(day) {
  const range = state.reportRange;
  const request = pageLoadId;
  const query = reportQuery(range);
  query.set('day', day);
  const data = await api(`/reports/drilldown?${query}`);
  if (request !== pageLoadId || state.page !== 'reports') return;
  const scope = reportDateRange(day, day);
  const appRows=data.apps.length?data.apps.map(row=>`<tr><td>${esc(row.app_name)}</td><td>${duration(row.active_seconds)}</td><td>${duration(row.idle_seconds)}</td><td>${Number(row.intervals).toLocaleString()}</td></tr>`).join(''):'<tr><td colspan="4" class="empty-row">No app activity in this selection.</td></tr>';
  const intervalRows=data.intervals.length?data.intervals.map(row=>`<tr><td>${esc(row.employee_name)}</td><td>${esc(row.app_name)}<small class="employee-app-category">${esc(categoryName(row.category||'uncategorized'))}</small></td><td>${new Date(row.started_at).toLocaleString()}</td><td>${duration(row.active_seconds)}</td><td>${duration(row.idle_seconds)}</td></tr>`).join(''):'<tr><td colspan="5" class="empty-row">No recorded intervals.</td></tr>';
  const limited = data.intervals_limited ? `<span class="list-meta">Latest ${data.intervals.length} of ${Number(data.total_intervals).toLocaleString()}</span>` : '';
  showModal(`${scope} activity`, '', `<h3 class="drilldown-heading">Applications</h3><div class="table-scroll overflow-x-auto"><table class="table table-sm"><thead><tr><th>Application</th><th>Active</th><th>Idle</th><th>Intervals</th></tr></thead><tbody>${appRows}</tbody></table></div><div class="drilldown-heading drilldown-heading-row"><h3>Recorded intervals</h3>${limited}</div><div class="table-scroll overflow-x-auto drilldown-intervals"><table class="table table-sm"><thead><tr><th>Employee</th><th>Application</th><th>Started</th><th>Active</th><th>Idle</th></tr></thead><tbody>${intervalRows}</tbody></table></div>`);
}
async function actionHandler(event) {
  const { action, app, employee, day } = event.currentTarget.dataset;
  try {
    switch (action) {
      case 'invite': showInviteModal(); break;
      case 'employee-actions': showEmployeeActions(employee); break;
      case 'copy-employee-emails': {
        const emails = state.people.filter(person => state.selectedEmployees.has(person.employee_id) && person.email)
          .map(person => person.email);
        if (!emails.length) break;
        await navigator.clipboard.writeText(emails.join(', '));
        notify(`Copied ${emails.length} email${emails.length === 1 ? '' : 's'}`);
        break;
      }
      case 'overview-period': selectOverviewPeriod(event.currentTarget.dataset.overviewPeriod); break;
      case 'open-category-rules':
        state.categoryRules = event.currentTarget.dataset.group;
        renderPage();
        $('#category-rules-title')?.focus();
        break;
      case 'close-category-rules': {
        const group = state.categoryRules;
        state.categoryRules = null;
        renderPage();
        $(`[data-action="open-category-rules"][data-group="${group}"]`)?.focus();
        break;
      }
      case 'add-category': showCategoryModal(); break;
      case 'open-live-person':
        state.liveEmployee = employee;
        state.liveLogOffset = 0;
        state.livePanel = 'activity';
        updateRoute('activity');
        await loadPage(false);
        if (state.page === 'activity' && state.liveEmployee === employee) $('#live-employee-heading')?.focus();
        break;
      case 'live-panel': {
        state.livePanel = event.currentTarget.dataset.livePanel;
        if (state.liveLogOffset && state.livePanel !== 'timeline') {
          state.liveLogOffset = 0;
          await loadPage(false);
        } else {
          renderPage();
        }
        break;
      }
      case 'open-person':
        openEmployeeActivity(employee);
        break;
      case 'back-people': navigate('people'); break;
      case 'delete-employee': {
        const menu = event.currentTarget.closest('details');
        if (menu) {
          menu.open = false;
          $('summary', menu).focus();
        }
        await deleteEmployee(employee);
        break;
      }
      case 'report-select':
        state.reportChoice = day;
        await loadPage(false);
        break;
      case 'report-week':
        state.reportChoice = 'week';
        state.reportWeek = day === weekStart(todayKey()) ? null : day;
        await loadPage(false);
        break;
      case 'report-preset': selectReportPreset(day); break;
      case 'report-tab':
        state.reportTab = event.currentTarget.dataset.reportTab;
        renderPage();
        break;
      case 'export-report': exportReport(); break;
      case 'report-employee': openEmployeeReport(employee); break;
      case 'report-day': await openReportDrilldown(day); break;
      case 'play-segment': {
        const id = $('#screenshot-segment-select')?.value;
        if (!id) break;
        const employeeId = state.selectedEmployee;
        const period = state.employeePeriod;
        const result = await api(`/screenshots/segments/${encodeURIComponent(id)}/playback`);
        if (state.page !== 'person' || employeeId !== state.selectedEmployee || period !== state.employeePeriod) break;
        state.screenshotPlaybackUrl = result.playback_url;
        state.screenshotPlaybackSegment = id;
        renderPage();
        try {
          await $('.screenshot-player')?.play();
        } catch (error) {
          if (error.name !== 'NotAllowedError') throw error;
        }
        break;
      }
      case 'edit-category': showCategoryModal(app); break;
      case 'delete-category': await deleteCategory(app); break;
      case 'newer-logs':
      case 'older-logs': {
        const offset = state.page === 'activity' ? 'liveLogOffset' : 'historyLogOffset';
        state[offset] = Math.max(0, state[offset] + (action === 'older-logs' ? logsPerPage : -logsPerPage));
        const table = $('#activity-log-scroll');
        if (table) table.scrollTop = 0;
        await loadPage(false);
        break;
      }
      case 'refresh':
      case 'retry': await loadPage(true); break;
    }
  } catch (error) {
    notify(error.message);
  }
}
function showModal(title, subtitle, body, onSubmit) {
  const root = $('#modal-root');
  root.innerHTML = `<dialog id="dashboard-dialog" class="modal" aria-labelledby="dialog-title">
    <div class="modal-box">
      <div class="modal-head"><div><h2 id="dialog-title">${esc(title)}</h2>${subtitle ? `<p>${esc(subtitle)}</p>` : ''}</div>
        <button class="btn btn-ghost btn-square btn-sm" type="button" data-close aria-label="Close">×</button>
      </div>
      ${body}
    </div>
    <form method="dialog" class="modal-backdrop"><button aria-label="Close dialog">Close</button></form>
  </dialog>`;
  const dialog = $('#dashboard-dialog', root);
  dialog.addEventListener('close', () => dialog.remove());
  dialog.addEventListener('click', event => {
    if (event.target.closest('[data-close]')) dialog.close();
  });
  const form = $('.modal-form', dialog);
  if (form && onSubmit) form.addEventListener('submit', async event => {
    event.preventDefault();
    const submit = $('button[type="submit"]', form);
    submit.disabled = true;
    $('.form-error', form).textContent = '';
    try {
      const result = await onSubmit(new FormData(form), form);
      if (result !== false && dialog.open) dialog.close();
    } catch (error) {
      if (dialog.open) $('.form-error', form).textContent = error.message;
    } finally {
      submit.disabled = false;
    }
  });
  dialog.showModal();
  return dialog;
}

function showInviteModal() {
  showModal('Invite employee', '', `
    <form class="modal-form">
      <div class="form-row">
        <div><label for="invite-hours">Expires after</label><select class="select w-full" id="invite-hours" name="expires_in_hours">
          <option value="24">24 hours</option><option value="72">3 days</option><option value="168">7 days</option>
        </select></div>
        <div><label for="invite-uses">Number of uses</label><select class="select w-full" id="invite-uses" name="max_uses">
          <option value="1">One person</option><option value="5">5 people</option><option value="10">10 people</option><option value="100">100 people</option>
        </select></div>
      </div>
      <p class="form-error" role="alert"></p>
      <div class="modal-action"><button type="button" class="btn" data-close>Cancel</button>
        <button type="submit" class="btn btn-primary">Generate code</button></div>
    </form>`, async (data, form) => {
      const result = await api('/enrollment/codes', {
        method: 'POST',
        body: JSON.stringify({ expires_in_hours: Number(data.get('expires_in_hours')), max_uses: Number(data.get('max_uses')) }),
      });
      form.innerHTML = `<div class="code-result"><strong>${esc(result.code)}</strong><small>Expires ${esc(new Date(result.expires_at).toLocaleString())} · ${Number(result.max_uses)} use${result.max_uses===1?'':'s'}</small></div>
        <p class="list-meta">Save this code before closing.</p><p class="form-error" role="alert"></p>
        <div class="modal-action"><button type="button" class="btn" data-copy>Copy code</button>
          <button type="button" class="btn btn-primary" data-close>Done</button></div>`;
      const copy = $('[data-copy]', form);
      copy.addEventListener('click', async () => {
        try {
          await navigator.clipboard.writeText(result.code);
          copy.textContent = 'Copied';
        } catch {
          $('.form-error', form).textContent = 'Select and copy the code above.';
        }
      });
      if (form.isConnected) copy.focus();
      return false;
    });
}

function showEmployeeActions(employeeId) {
  const employee = state.people.find(person => person.employee_id === employeeId);
  if (!employee) return;
  const dialog = showModal(employee.name, '', `<div class="employee-actions-dialog">
    <button type="button" class="btn" data-employee-action="activity">View employee activity</button>
    <button type="button" class="btn" data-employee-action="role">Edit role</button>
    <button type="button" class="btn btn-ghost text-error" data-employee-action="remove">Remove employee</button>
  </div>`);
  dialog.addEventListener('click', event => {
    const action = event.target.closest('[data-employee-action]')?.dataset.employeeAction;
    if (!action) return;
    dialog.close();
    if (action === 'role') showEmployeeRole(employee);
    if (action === 'remove') deleteEmployee(employeeId).catch(error => notify(error.message));
    if (action === 'activity') openEmployeeActivity(employeeId);
  });
}

function openEmployeeActivity(employeeId) {
  state.employeePeriod = state.page === 'people' ? state.peoplePeriod : 'today';
  state.historyLogOffset = 0;
  state.selectedEmployee = employeeId;
  state.employeeDetail = null;
  state.screenshotPlaybackUrl = null;
  state.screenshotPlaybackSegment = null;
  state.selectedActivityHour = null;
  navigate('person');
}

function showEmployeeRole(employee) {
  showModal('Edit role', employee.name, `<form class="modal-form">
    <label for="employee-role-input">Job role</label>
    <input type="text" id="employee-role-input" name="role" class="input w-full" maxlength="80" value="${esc(employee.role || '')}">
    <p class="form-error" role="alert"></p>
    <div class="modal-action"><button type="button" class="btn" data-close>Cancel</button><button type="submit" class="btn btn-primary">Save role</button></div>
  </form>`, async data => {
    await api(`/employees/${encodeURIComponent(employee.employee_id)}/role`, {
      method: 'PATCH', body: JSON.stringify({ role: String(data.get('role')).trim() || null }),
    });
    await loadPage(false);
    notify('Role updated');
  });
}

function showCategoryModal(appName) {
  const existing = state.categories.find(row => row.app_name === appName);
  const appField = appName ? '' : `<label for="rule-app-name">Application name</label>
    <input class="input w-full" id="rule-app-name" name="app_name" list="uncategorized-apps" maxlength="200" placeholder="e.g. code.exe" required autofocus>
    <datalist id="uncategorized-apps">${categoryApplications().filter(app => app.group === 'uncategorized').map(app => `<option value="${esc(app.app_name)}"></option>`).join('')}</datalist>`;
  showModal(appName ? displayAppName(appName) : 'Add category rule', '', `<form class="modal-form">
    ${appField}
    <label for="app-category">Workspace category</label><select class="select w-full" id="app-category" name="category">
      <option value="productive" ${existing?.category === 'productive' ? 'selected' : ''}>Productive</option>
      <option value="neutral" ${existing?.category === 'neutral' ? 'selected' : ''}>Neutral</option>
      <option value="distracting" ${existing?.category === 'distracting' ? 'selected' : ''}>Unproductive</option>
    </select><p class="form-error" role="alert"></p>
    <div class="modal-action"><button type="button" class="btn" data-close>Cancel</button><button type="submit" class="btn btn-primary">Save category</button></div>
  </form>`, async data => {
    const name = appName || String(data.get('app_name')).trim();
    if (!name) throw new Error('Enter an application name.');
    const category = data.get('category');
    await api(existing ? `/app-categories/${encodeURIComponent(appName)}` : '/app-categories', {
      method: existing ? 'PATCH' : 'POST', body: JSON.stringify(existing ? { category } : { app_name: name, category }),
    });
    notify('Category saved');
    await loadPage(false);
  });
}
async function deleteCategory(appName) { if(!confirm(`Remove the category rule for ${appName}?`))return; try{await api(`/app-categories/${encodeURIComponent(appName)}`,{method:'DELETE'});notify('Category rule removed');await loadPage(false)}catch(error){notify(error.message)} }
async function deleteEmployee(employeeId) {
  const detail = state.employeeDetail?.employee;
  const employee = detail?.employee_id === employeeId ? detail : state.people.find(person => person.employee_id === employeeId);
  if (!employee) return;
  if(!confirm(`Permanently remove ${employee.name}? Their enrolled devices, activity history, and stored screenshots will also be deleted.`))return;
  try{
    const result=await api(`/employees/${encodeURIComponent(employeeId)}`,{method:'DELETE'});
    state.selectedEmployee=null;state.employeeDetail=null;state.screenshotSegments=[];
    state.selectedEmployees.delete(employeeId);
    notify(`${employee.name} removed · ${Number(result.devices_deleted||0)} device(s) deleted`);
    navigate('people');
  }catch(error){notify(error.message)}
}
async function sendEmployeeMessage(event) {
  event.preventDefault();
  const form=event.currentTarget,textarea=$('#employee-message-body',form),body=textarea.value.trim(),button=$('button[type="submit"]',form);
  if(!body)return;
  const employee = state.selectedEmployee;
  button.disabled=true;
  try{
    const message=await api(`/employees/${encodeURIComponent(employee)}/messages`,{method:'POST',body:JSON.stringify({body})});
    if (state.page !== 'person' || state.selectedEmployee !== employee) return;
    state.employeeMessages=[message,...(state.employeeMessages||[])].slice(0,50);
    const currentDraft = $('#employee-message-body');
    if (currentDraft?.value.trim() === body) currentDraft.value = '';
    const history = $('#manager-message-history');
    if (history) history.innerHTML = renderEmployeeMessageRows();
    notify('Message sent');
  }catch(error){notify(error.message)}finally{if(button.isConnected)button.disabled=false}
}
async function initialize() {
  if (demoMode) {
    const exit = $('#logout-button');
    exit.title = 'Exit demo';
    exit.setAttribute('aria-label', 'Exit demo');
    exit.textContent = 'Exit demo';
    showApp({ name: 'Demo admin', organisation_name: 'Sample workspace' });
    return;
  }
  if (!state.token) { showAuth(); return; }
  try {
    showApp(await api('/auth/me'));
  } catch {
    state.token = null;
    sessionStorage.removeItem('admin_token');
    showAuth();
  }
}
initialize();
setInterval(() => {
  const label = $('#live-updated');
  if (label && state.activityUpdatedAt) label.textContent = activityFreshness();
}, 1000);
