const dayMs = 86_400_000;
const hourMs = 3_600_000;
const now = Date.now();
const iso = timestamp => new Date(timestamp).toISOString();

function localTime(daysAgo, hour = 0) {
  const date = new Date(now);
  date.setDate(date.getDate() - daysAgo);
  date.setHours(hour, 0, 0, 0);
  return date.getTime();
}

const people = [
  'Avery Morgan', 'Jordan Lee', 'Casey Rivera', 'Samira Khan',
  'Theo Campbell', 'Maya Chen', 'Riley Brooks', 'Nora Patel',
  'Elliot Reed', 'Zoe Bennett', 'Mateo Silva', 'Amara Okafor',
].map((name, index) => ({
  employee_id: `sample-${index + 1}`,
  name,
  email: `${name.toLowerCase().replaceAll(' ', '.')}@example.test`,
  role: ['Developer', 'Designer', 'Developer', 'QA', 'Project Manager', 'Researcher'][index % 6],
  created_at: iso(localTime(70 - index, 9)),
}));

const toolsUsed = [
  ['code.exe', 'Mycelium workspace', 'productive'],
  ['figma.exe', 'Dashboard design', 'productive'],
  ['excel.exe', 'Weekly planning', 'productive'],
  ['slack.exe', 'Team stand-up', 'neutral'],
  ['chrome.exe', 'Project reference', 'neutral'],
  ['spotify.exe', 'Daily playlist', 'distracting'],
];
const statuses = [
  'active', 'active', 'active', 'active', 'active', 'idle',
  'idle', 'locked', 'offline', 'offline', 'unknown',
];

const sampleMessages = [
  { body: 'Thanks for updating the dashboard. Please add the latest screenshots to the handoff.', status: 'acknowledged', daysAgo: 1 },
  { body: 'Please flag any blockers in the team channel before the next stand-up.', status: 'delivered', daysAgo: 2 },
  { body: 'The weekly report draft is ready for your review.', status: 'pending', daysAgo: 3 },
];

function employeeMessages(employeeId) {
  const index = people.findIndex(person => person.employee_id === employeeId);
  if (index >= statuses.length) return [];
  return sampleMessages.slice(0, 3 - index % 3).map(({ body, status, daysAgo }) => ({
    message_id: `${employeeId}-message-${daysAgo}`,
    sender_name: 'Demo admin',
    body,
    status,
    created_at: iso(localTime(daysAgo, 10)),
  }));
}

function liveDevices(includeActivity = false) {
  return statuses.map((status, index) => {
    const [application, window_title, category] = toolsUsed[index % toolsUsed.length];
    const online = status !== 'offline';
    const hasActivity = online && status !== 'unknown';
    const clockIn = online
      ? Math.min(localTime(0, 8) + index * 180_000, now - (25 + index) * 60_000)
      : localTime(index - 7, 8) + index * 180_000;
    return {
      device_id: `sample-device-${index + 1}`,
      employee_id: people[index].employee_id,
      employee_name: people[index].name,
      label: `${people[index].name.split(' ')[0]}'s laptop`,
      status,
      online,
      application: hasActivity ? application : null,
      window_title: hasActivity ? window_title : null,
      category: hasActivity ? category : null,
      clocked_in_at: status === 'unknown' ? null : iso(clockIn),
      clocked_out_at: online || index === 8 ? null : iso(localTime(index - 7, 17) + index * 60_000),
      last_seen: iso(Date.now() - (online ? (index + 1) * 2000 : (index - 7) * dayMs)),
      ...(includeActivity ? {
        activity_minutes: Array.from({ length: 10 }, (_, minute) => {
          if (status === 'offline' || status === 'locked' || status === 'unknown') return 0;
          const seconds = Math.max(0, 48 - Math.abs(5 - minute) * 8 + ((index + minute * 3) % 6) * 3);
          return status === 'idle' ? (minute < 5 ? Math.round(seconds * 0.7) : 0) : seconds;
        }),
      } : {}),
    };
  });
}

const intervals = [];
const firstStartToday = Math.max(localTime(0), Math.min(localTime(0, 8), now - hourMs));
for (const [employeeIndex, person] of people.entries()) {
  if (employeeIndex >= statuses.length) continue;
  const firstDay = statuses[employeeIndex] === 'offline' ? 2 : 0;
  for (let day = firstDay; day < 30; day++) {
    const weekday = new Date(localTime(day)).getDay();
    if ((weekday === 0 || weekday === 6) && employeeIndex >= 7 && day !== 0) continue;
    const blocks = 3 + (employeeIndex + day) % 3;
    const firstStart = day === 0 ? firstStartToday : localTime(day, 8);
    for (let block = 0; block < blocks; block++) {
      const start = firstStart + (block * 2) * hourMs + (employeeIndex % 6) * 180_000;
      const [app_name, window_title, category] = toolsUsed[(employeeIndex + block + day) % toolsUsed.length];
      const active_seconds = 1800 + ((employeeIndex * 5 + day * 7 + block) % 11) * 120;
      const idle_seconds = ((employeeIndex + day * 3 + block * 2) % 9) * 100;
      const elapsed = Math.min(active_seconds + idle_seconds, Math.floor((now - start) / 1000));
      if (elapsed <= 0) continue;
      const active = Math.min(active_seconds, elapsed);
      intervals.push({
        employee_id: person.employee_id, employee_name: person.name, app_name, window_title,
        category, active_seconds: active, idle_seconds: elapsed - active,
        started_at: iso(start), ended_at: iso(start + elapsed * 1000),
      });
    }
  }
}
intervals.sort((a, b) => b.started_at.localeCompare(a.started_at));

const utcDay = timestamp => timestamp.slice(0, 10);

function summarize(rows, dayOf = utcDay) {
  const summary = { records: rows.length, active_seconds: 0, idle_seconds: 0, productive_seconds: 0 };
  const byApp = new Map();
  const byDay = new Map();
  const categories = new Map();
  for (const { app_name, category, active_seconds, idle_seconds, started_at, employee_id } of rows) {
    summary.active_seconds += active_seconds;
    summary.idle_seconds += idle_seconds;
    if (category === 'productive') summary.productive_seconds += active_seconds;

    const app = byApp.get(app_name) || { app_name, category, intervals: 0, active_seconds: 0, idle_seconds: 0 };
    app.intervals++;
    app.active_seconds += active_seconds;
    app.idle_seconds += idle_seconds;
    byApp.set(app_name, app);

    const day = dayOf(started_at);
    const totals = byDay.get(day) || { day, active_seconds: 0, idle_seconds: 0, employees: new Set() };
    totals.active_seconds += active_seconds;
    totals.idle_seconds += idle_seconds;
    if (active_seconds > 0) totals.employees.add(employee_id);
    byDay.set(day, totals);
    categories.set(category, (categories.get(category) || 0) + active_seconds);
  }
  return {
    summary: { ...summary, apps_used: byApp.size, work_app_active_seconds: summary.active_seconds },
    apps: [...byApp.values()].sort((a, b) => b.active_seconds - a.active_seconds)
      .map(app => ({ ...app, seconds: app.active_seconds })),
    daily: [...byDay.values()].sort((a, b) => a.day.localeCompare(b.day))
      .map(({ employees, ...day }) => ({ ...day, active_employees: employees.size })),
    productivity: [...categories].map(([category, seconds]) => ({ category, seconds })),
  };
}

function employeeStats(rows) {
  const seen = new Map(liveDevices().map(device => [device.employee_id, device.last_seen]));
  return people.map(person => {
    const personalRows = rows.filter(row => row.employee_id === person.employee_id);
    return {
      ...person, ...summarize(personalRows).summary,
      last_seen: seen.get(person.employee_id) ?? null,
      last_active: personalRows[0]?.ended_at ?? null,
    };
  });
}

function reportDayOf(query) {
  const timeZone = query.get('timezone_name');
  if (!timeZone || timeZone === 'UTC') return utcDay;
  const formatter = new Intl.DateTimeFormat('sv-SE', { timeZone, year: 'numeric', month: '2-digit', day: '2-digit' });
  return timestamp => formatter.format(new Date(timestamp));
}

function employeeWorkShifts(employeeId, query) {
  const device = liveDevices().find(row => row.employee_id === employeeId);
  if (!device?.clocked_in_at) return [];
  const index = people.findIndex(person => person.employee_id === employeeId);
  const shifts = [{ clocked_in_at: device.clocked_in_at, clocked_out_at: device.clocked_out_at }];
  for (let day = 1; day < 8; day++) {
    const start = iso(localTime(day, 8) + index * 180_000);
    if (start >= device.clocked_in_at) continue;
    shifts.push({ clocked_in_at: start, clocked_out_at: iso(localTime(day, 17) + index * 60_000) });
  }
  const dayOf = reportDayOf(query);
  const from = query.get('day') || query.get('date_from');
  const to = query.get('day') || query.get('date_to');
  return shifts.filter(shift => {
    const start = dayOf(shift.clocked_in_at);
    const end = shift.clocked_out_at ? dayOf(shift.clocked_out_at) : start;
    return (!from || end >= from) && (!to || start <= to);
  }).map(shift => ({ ...shift, device_label: device.label }));
}

function filteredIntervals(query, dayOf) {
  const from = query.get('day') || query.get('date_from');
  const to = query.get('day') || query.get('date_to');
  const employeeId = query.get('employee_id');
  return intervals.filter(row => {
    const day = dayOf(row.started_at);
    return (!from || day >= from) && (!to || day <= to) && (!employeeId || row.employee_id === employeeId);
  });
}

function demoDayBounds(query) {
  const day = query.get('day');
  if (!day) return null;
  const zone = query.get('timezone_name') || 'UTC';
  const formatter = new Intl.DateTimeFormat('en-CA', { timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit' });
  const midnight = Date.parse(`${day}T00:00:00Z`);
  const nextDay = iso(midnight + dayMs).slice(0, 10);
  const boundary = (key, estimate) => {
    let low = estimate - 2 * dayMs;
    let high = estimate + 2 * dayMs;
    while (low < high) {
      const middle = Math.floor((low + high) / 2);
      const parts = Object.fromEntries(formatter.formatToParts(middle).map(({ type, value }) => [type, value]));
      if (`${parts.year}-${parts.month}-${parts.day}` < key) low = middle + 1;
      else high = middle;
    }
    return low;
  };
  return [boundary(day, midnight), boundary(nextDay, midnight + dayMs)];
}

function rowsWithin(rows, bounds) {
  if (!bounds) return rows;
  const [start, end] = bounds;
  return rows.flatMap(row => {
    const originalStart = Date.parse(row.started_at);
    const originalEnd = Date.parse(row.ended_at);
    const from = Math.max(start, originalStart);
    const to = Math.min(end, originalEnd);
    if (from >= to) return [];
    const fraction = (to - from) / (originalEnd - originalStart);
    return [{ ...row, started_at: iso(from), ended_at: iso(to), active_seconds: row.active_seconds * fraction, idle_seconds: row.idle_seconds * fraction }];
  });
}

function demoHourly(rows, [start, end]) {
  const hours = [];
  for (let time = start; time < end; time += hourMs) {
    const endTime = Math.min(end, time + hourMs);
    const recorded = rowsWithin(rows, [time, endTime]);
    const { summary, apps } = summarize(recorded);
    hours.push({
      started_at: iso(time), ended_at: iso(endTime),
      active_seconds: summary.active_seconds, idle_seconds: summary.idle_seconds,
      first_recorded_at: recorded.length ? iso(Math.min(...recorded.map(row => Date.parse(row.started_at)))) : null,
      last_recorded_at: recorded.length ? iso(Math.max(...recorded.map(row => Date.parse(row.ended_at)))) : null,
      apps: apps.sort((a, b) => b.active_seconds - a.active_seconds || b.idle_seconds - a.idle_seconds || a.app_name.localeCompare(b.app_name)),
    });
  }
  return hours;
}

export function demoRequest(path, method = 'GET') {
  if (method !== 'GET') throw new Error('Demo data is read-only. Exit the demo to make changes.');
  const { pathname, searchParams } = new URL(path, 'http://localhost');
  if (pathname === '/employees') return people;
  if (pathname === '/devices/live') return liveDevices(searchParams.get('include_activity') === 'true');
  if (pathname === '/reports/employees') return employeeStats(rowsWithin(intervals, demoDayBounds(searchParams)));
  if (pathname === '/reports/workspace') {
    const dayOf = reportDayOf(searchParams);
    const rows = filteredIntervals(searchParams, dayOf);
    const report = summarize(rows, dayOf);
    return { ...report, summary: { ...report.summary, devices: statuses.length }, employees: employeeStats(rows) };
  }
  if (pathname === '/reports/drilldown') {
    const employeeId = searchParams.get('employee_id');
    const rows = filteredIntervals(searchParams, reportDayOf(searchParams));
    return {
      employee: people.find(person => person.employee_id === employeeId),
      apps: summarize(rows).apps, intervals: rows.slice(0, 100),
      total_intervals: rows.length, intervals_limited: rows.length > 100,
      work_shifts: employeeWorkShifts(employeeId, searchParams),
    };
  }
  if (pathname === '/app-categories') {
    return toolsUsed.map(([app_name, , category]) => ({ app_name, category }));
  }
  if (pathname === '/app-categories/discovered') {
    const recent = new Map(summarize(filteredIntervals(searchParams, reportDayOf(searchParams))).apps.map(app => [app.app_name, app]));
    return summarize(intervals).apps.map(app => recent.get(app.app_name) || { ...app, active_seconds: 0, idle_seconds: 0 });
  }
  if (pathname === '/screenshots/segments') return [];

  const [, group, employeeId, subRoute] = pathname.match(/^\/(reports\/employees|employees)\/([^/]+)(?:\/([^/]+))?$/) || [];
  const employee = people.find(person => person.employee_id === employeeId);
  if (employee) {
    if (group === 'reports/employees' && subRoute === 'daily') {
      const dayOf = reportDayOf(searchParams);
      const from = Date.parse(searchParams.get('date_from'));
      const to = Date.parse(searchParams.get('date_to'));
      const shifts = employeeWorkShifts(employeeId, searchParams);
      const query = new URLSearchParams(searchParams);
      query.set('employee_id', employeeId);
      const rows = filteredIntervals(query, dayOf);
      const days = [];
      for (let date = from; date <= to; date += dayMs) {
        const day = utcDay(iso(date));
        days.push({
          day,
          clock_ins: shifts.map(shift => shift.clocked_in_at).filter(value => dayOf(value) === day).sort(),
          apps: summarize(rows.filter(row => dayOf(row.started_at) === day)).apps,
        });
      }
      return { name: employee.name, days };
    }
    const bounds = demoDayBounds(searchParams);
    const rows = rowsWithin(intervals.filter(row => row.employee_id === employeeId), bounds);
    const device = liveDevices().find(row => row.employee_id === employeeId);
    const offset = Math.max(0, Number(searchParams.get('offset')) || 0);
    const limit = Math.max(1, Math.min(250, Number(searchParams.get('limit')) || 100));
    if (subRoute === 'current-shift') {
      const clocked_in_at = device?.clocked_out_at ? null : device?.clocked_in_at ?? null;
      const logs = clocked_in_at ? rowsWithin(rows, [Date.parse(clocked_in_at), Date.now()]) : [];
      const { summary, apps } = summarize(logs);
      return {
        name: employee.name, clocked_in_at, summary, apps,
        logs: logs.slice(offset, offset + limit).map(row => ({ ...row, device_label: device.label })),
      };
    }
    if (group === 'reports/employees' && !subRoute) return {
      employee, ...summarize(rows), hourly: bounds ? demoHourly(rows, bounds) : [],
      work_shifts: employeeWorkShifts(employeeId, searchParams),
    };
    if (subRoute === 'live-logs' || subRoute === 'activity-logs') return rows.slice(offset, offset + limit)
      .map(row => ({ ...row, device_label: device?.label }));
    if (subRoute === 'messages') return employeeMessages(employeeId);
  }
  const error = new Error('This item is unavailable in the demo.');
  error.status = 404;
  throw error;
}
