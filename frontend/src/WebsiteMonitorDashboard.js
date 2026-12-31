import { useCallback, useEffect, useState } from 'react';
import { request } from './api';
import { EmailDraftCard } from './EmailDraftCard';

const INTERVAL_OPTIONS = [
  { value: 30, label: 'Every 30 seconds' },
  { value: 60, label: 'Every 1 minute' },
  { value: 300, label: 'Every 5 minutes' },
  { value: 900, label: 'Every 15 minutes' },
  { value: 3600, label: 'Every 1 hour' },
];

export function WebsiteMonitorDashboard({ report, workflowId, notify }) {
  const [schedules, setSchedules] = useState([]);
  const [intervalSeconds, setIntervalSeconds] = useState(300);
  const [busy, setBusy] = useState(false);

  const loadSchedules = useCallback(async () => {
    if (!workflowId) return;
    try {
      const rows = await request('/monitors/schedules');
      setSchedules(rows.filter((item) => item.workflow_id === Number(workflowId)));
    } catch {
      // ignore if offline
    }
  }, [workflowId]);

  useEffect(() => {
    loadSchedules();
  }, [loadSchedules, report?.checked_at]);

  if (!report) return null;

  const isUp = Boolean(report.is_up);
  const uptime = Number(report.uptime_percentage ?? 0);
  const history = report.history || [];
  const incidents = report.incidents || [];
  const activeSchedule = schedules.find((s) => s.url === report.url) || schedules[0];

  const saveSchedule = async () => {
    if (!workflowId || !report.url) return;
    setBusy(true);
    try {
      await request('/monitors/schedules', {
        method: 'POST',
        body: JSON.stringify({
          workflow_id: Number(workflowId),
          url: report.url,
          interval_seconds: Number(intervalSeconds),
          max_retries: Number(report.max_retries ?? 3),
          enabled: true,
        }),
      });
      await loadSchedules();
      notify?.(`Scheduled check enabled (${intervalSeconds}s interval).`);
    } catch (error) {
      notify?.(error.message, 'error');
    } finally {
      setBusy(false);
    }
  };

  const toggleSchedule = async (schedule) => {
    setBusy(true);
    try {
      await request(`/monitors/schedules/${schedule.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ enabled: !schedule.enabled }),
      });
      await loadSchedules();
      notify?.(schedule.enabled ? 'Schedule paused.' : 'Schedule resumed.');
    } catch (error) {
      notify?.(error.message, 'error');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="monitor-dashboard">
      <div className="monitor-dashboard__header">
        <div>
          <div className="lead-dashboard__tags">
            <span className="provider-label provider-label--rule_based">Real HTTP check · public URL</span>
            <span className={`monitor-status-badge ${isUp ? 'monitor-status-badge--up' : 'monitor-status-badge--down'}`}>
              {isUp ? '● UP' : '▲ DOWN'}
            </span>
            {report.status_code != null && (
              <span className="lead-meta-pill">HTTP {report.status_code}</span>
            )}
            <span className="lead-meta-pill">{report.attempts} {report.attempts === 1 ? 'attempt' : 'attempts'}</span>
          </div>
          <h2>{report.url}</h2>
          {report.error && <p className="error-text monitor-error">{report.error}</p>}
        </div>

        <div className="monitor-schedule-controls">
          <select
            aria-label="Monitoring interval"
            value={intervalSeconds}
            onChange={(event) => setIntervalSeconds(Number(event.target.value))}
          >
            {INTERVAL_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>{opt.label}</option>
            ))}
          </select>
          <button className="button button--primary" type="button" onClick={saveSchedule} disabled={busy || !workflowId}>
            {activeSchedule ? 'Update schedule' : 'Enable schedule'}
          </button>
          {activeSchedule && (
            <button className="button button--quiet" type="button" onClick={() => toggleSchedule(activeSchedule)} disabled={busy}>
              {activeSchedule.enabled ? 'Pause' : 'Resume'}
            </button>
          )}
        </div>
      </div>

      {activeSchedule && (
        <div className="monitor-schedule-meta">
          <span>
            Schedule: <strong>{activeSchedule.enabled ? 'Active' : 'Paused'}</strong> · every {activeSchedule.interval_seconds}s
          </span>
          {activeSchedule.last_checked_at && (
            <span>Last check: {formatShortTime(activeSchedule.last_checked_at)}</span>
          )}
          {activeSchedule.next_check_at && activeSchedule.enabled && (
            <span>Next check: {formatShortTime(activeSchedule.next_check_at)}</span>
          )}
        </div>
      )}

      <div className="monitor-metrics-grid">
        <article className="lead-card">
          <h3>Uptime percentage</h3>
          <div className="monitor-big-stat">
            <strong>{uptime.toFixed(2)}%</strong>
            <span>{report.successful_checks}/{report.total_checks} passed</span>
          </div>
          <div className="lead-progress">
            <div
              className={`lead-progress__fill ${uptime >= 99 ? 'lead-progress__fill--strong' : uptime >= 90 ? 'lead-progress__fill--moderate' : 'lead-progress__fill--hot'}`}
              style={{ width: `${Math.max(0, Math.min(100, uptime))}%` }}
            />
          </div>
        </article>
        <article className="lead-card">
          <h3>Latest response time</h3>
          <div className="monitor-big-stat">
            <strong>{report.response_time_ms} ms</strong>
            <span>avg {report.avg_response_time_ms} ms</span>
          </div>
          <small className="monitor-subtext">
            min {report.min_response_time_ms} ms · max {report.max_response_time_ms} ms
          </small>
        </article>
        <article className="lead-card">
          <h3>Failed checks</h3>
          <div className="monitor-big-stat">
            <strong>{report.failed_checks}</strong>
            <span>{report.open_incidents_count} open incidents</span>
          </div>
          <small className="monitor-subtext">
            Last checked: {formatShortTime(report.checked_at)}
          </small>
        </article>
      </div>

      <section className="lead-card">
        <div className="monitor-chart-header">
          <h3>Response time history (ms)</h3>
          <span>{history.length} recent checks</span>
        </div>
        <ResponseTimeChart points={history} />
      </section>

      {report.alert_draft && (
        <section>
          <EmailDraftCard draft={report.alert_draft} notify={notify} />
        </section>
      )}

      <section className="lead-card">
        <h3>Incident history ({incidents.length})</h3>
        {incidents.length === 0 ? (
          <p className="lead-complete-note">No downtime incidents recorded for this URL.</p>
        ) : (
          <div className="monitor-table-wrap">
            <table className="monitor-table">
              <thead>
                <tr>
                  <th>Status</th>
                  <th>Started</th>
                  <th>Resolved</th>
                  <th>Failures</th>
                  <th>Last Error / Code</th>
                </tr>
              </thead>
              <tbody>
                {incidents.map((inc) => (
                  <tr key={inc.id}>
                    <td>
                      <span className={`monitor-status-badge ${inc.status === 'open' ? 'monitor-status-badge--down' : 'monitor-status-badge--up'}`}>
                        {inc.status}
                      </span>
                    </td>
                    <td>{formatShortTime(inc.started_at)}</td>
                    <td>{inc.resolved_at ? formatShortTime(inc.resolved_at) : 'Ongoing'}</td>
                    <td>{inc.failure_count}</td>
                    <td>{inc.last_status_code ? `HTTP ${inc.last_status_code} · ` : ''}{inc.last_error || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

function ResponseTimeChart({ points }) {
  if (!points.length) {
    return <p className="monitor-subtext">Run checks to populate the response time graph.</p>;
  }
  const width = 640;
  const height = 150;
  const padX = 36;
  const padY = 18;
  const values = points.map((p) => Number(p.response_time_ms || 0));
  const maxVal = Math.max(50, ...values);

  const coords = points.map((p, idx) => {
    const x = points.length === 1
      ? width / 2
      : padX + (idx / (points.length - 1)) * (width - padX * 2);
    const y = height - padY - ((Number(p.response_time_ms || 0) / maxVal) * (height - padY * 2));
    return { x, y, ...p };
  });

  const polyline = coords.map((pt) => `${pt.x.toFixed(1)},${pt.y.toFixed(1)}`).join(' ');
  const areaPath = `M ${coords[0].x.toFixed(1)},${height - padY} L ${coords.map((pt) => `${pt.x.toFixed(1)},${pt.y.toFixed(1)}`).join(' L ')} L ${coords[coords.length - 1].x.toFixed(1)},${height - padY} Z`;

  return (
    <div className="monitor-chart-wrap">
      <svg viewBox={`0 0 ${width} ${height}`} className="monitor-chart" role="img" aria-label="Website response time graph">
        <line x1={padX} y1={padY} x2={width - padX} y2={padY} className="monitor-chart__grid" />
        <line x1={padX} y1={height / 2} x2={width - padX} y2={height / 2} className="monitor-chart__grid" />
        <line x1={padX} y1={height - padY} x2={width - padX} y2={height - padY} className="monitor-chart__grid" />
        <text x={padX - 6} y={padY + 4} textAnchor="end" className="monitor-chart__axis">{Math.round(maxVal)}</text>
        <text x={padX - 6} y={height / 2 + 4} textAnchor="end" className="monitor-chart__axis">{Math.round(maxVal / 2)}</text>
        <text x={padX - 6} y={height - padY + 4} textAnchor="end" className="monitor-chart__axis">0</text>
        {coords.length > 1 && <path d={areaPath} className="monitor-chart__area" />}
        {coords.length > 1 && <polyline points={polyline} className="monitor-chart__line" />}
        {coords.map((pt, idx) => (
          <circle
            key={pt.id || idx}
            cx={pt.x}
            cy={pt.y}
            r={4}
            className={pt.is_up ? 'monitor-chart__dot-up' : 'monitor-chart__dot-down'}
          >
            <title>
              {`${formatShortTime(pt.checked_at)} — ${pt.response_time_ms} ms — ${pt.is_up ? `HTTP ${pt.status_code}` : (pt.error || `HTTP ${pt.status_code}`)}`}
            </title>
          </circle>
        ))}
      </svg>
    </div>
  );
}

export function extractWebsiteMonitor(output, nodes = []) {
  if (output && typeof output === 'object') {
    for (const val of Object.values(output)) {
      if (val && typeof val === 'object' && val.type === 'website_monitor') return val;
    }
  }
  if (Array.isArray(nodes)) {
    for (const node of nodes) {
      const v = node?.output?.value;
      if (v && typeof v === 'object' && v.type === 'website_monitor') return v;
    }
  }
  return null;
}

function formatShortTime(value) {
  if (!value) return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value);
  return d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit' });
}
