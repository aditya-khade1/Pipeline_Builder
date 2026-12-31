import { useState } from 'react';
import { downloadFile } from './api';

const CUSTOMER_FIELDS = [
  ['customer_name', 'Customer name'],
  ['company_name', 'Company name'],
  ['location', 'Location'],
  ['designation', 'Designation'],
  ['company_size', 'Company size'],
  ['budget', 'Budget'],
  ['purchase_timeline', 'Purchase timeline'],
  ['decision_making_authority', 'Decision-making authority'],
  ['business_requirements', 'Business requirements'],
  ['interest_level', 'Interest level'],
];

const BANT_ORDER = ['budget', 'authority', 'need', 'timeline'];

export function LeadQualificationDashboard({
  result,
  executionId,
  workflowName,
  createdAt,
  notify,
}) {
  const [copied, setCopied] = useState(false);
  const [showJson, setShowJson] = useState(false);

  if (!result) return null;

  const customer = result.customer || {};
  const breakdown = result.scoring_breakdown || {};
  const missingFields = result.missing_fields || [];
  const actions = result.recommended_actions || [];
  const email = result.follow_up_email || {};
  const completeness = result.data_completeness || { extracted: 0, total: 10, percentage: 0 };
  const budgetDetails = result.budget_details || null;
  const thresholds = result.scoring_config?.classification_thresholds || { hot_min: 80, warm_min: 50 };
  const classification = result.classification || 'Cold';
  const badgeTone = classification.toLowerCase();
  const leadScore = Number(result.lead_score ?? 0);
  const maxScore = Number(result.max_score ?? 100);
  const scorePct = Math.max(0, Math.min(100, Math.round((leadScore / maxScore) * 100)));

  const handleExportCsv = async () => {
    if (executionId) {
      try {
        await downloadFile(`/executions/${executionId}/export.csv`, `flowpilot-lead-${executionId}.csv`);
        notify?.('CSV exported.');
        return;
      } catch (error) {
        notify?.(error.message || 'Backend CSV export unavailable; using local export.', 'error');
      }
    }
    downloadLocalLeadCsv(result, executionId, workflowName, createdAt);
    notify?.('CSV exported.');
  };

  const handleDownloadJson = () => {
    const blob = new Blob([JSON.stringify(result, null, 2)], { type: 'application/json;charset=utf-8' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = `flowpilot-lead-${executionId || 'result'}.json`;
    link.click();
    URL.revokeObjectURL(link.href);
  };

  const handleCopyEmail = async () => {
    const fullText = `Subject: ${email.subject || ''}\n\n${email.body || ''}`;
    try {
      await navigator.clipboard.writeText(fullText);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      notify?.('Could not copy to clipboard.', 'error');
    }
  };

  const subtitleParts = [customer.company_name, customer.designation, customer.location].filter(Boolean);

  return (
    <div className="lead-dashboard">
      <div className="lead-dashboard__heading">
        <div>
          <div className="lead-dashboard__tags">
            <span className="provider-label provider-label--rule_based">Rule-based · BANT · local</span>
            <span className="lead-meta-pill">Not AI-generated</span>
            <span className="lead-meta-pill">
              Data completeness: {completeness.extracted}/{completeness.total} ({completeness.percentage}%)
            </span>
          </div>
          <h2>{customer.customer_name || 'Lead qualification report'}</h2>
          {subtitleParts.length > 0 && (
            <span className="lead-dashboard__subtitle">{subtitleParts.join(' · ')}</span>
          )}
        </div>
        <div className="lead-dashboard__actions">
          <button className="button button--quiet" type="button" onClick={() => setShowJson((v) => !v)}>
            {showJson ? 'Hide JSON' : 'View JSON'}
          </button>
          <button className="button button--quiet" type="button" onClick={handleDownloadJson}>
            Download JSON
          </button>
          <button className="button button--primary" type="button" onClick={handleExportCsv}>
            Export CSV
          </button>
        </div>
      </div>

      <section className={`lead-score-banner lead-score-banner--${badgeTone}`}>
        <div className="lead-score-banner__score">
          <span className="lead-score-banner__number">{leadScore}</span>
          <span className="lead-score-banner__max">/ {maxScore}</span>
        </div>
        <div className="lead-score-banner__details">
          <div className="lead-score-banner__row">
            <span className={`lead-badge lead-badge--${badgeTone}`}>{classification} lead</span>
            <span className="lead-score-banner__thresholds">
              Hot ≥ {thresholds.hot_min} · Warm {thresholds.warm_min}–{thresholds.hot_min - 1} · Cold 0–{thresholds.warm_min - 1}
            </span>
          </div>
          <div className="lead-progress lead-progress--lg" role="progressbar" aria-valuenow={leadScore} aria-valuemin={0} aria-valuemax={maxScore}>
            <div className={`lead-progress__fill lead-progress__fill--${badgeTone}`} style={{ width: `${scorePct}%` }} />
            <span className="lead-progress__marker" style={{ left: `${thresholds.warm_min}%` }} title={`Warm threshold: ${thresholds.warm_min}`} />
            <span className="lead-progress__marker" style={{ left: `${thresholds.hot_min}%` }} title={`Hot threshold: ${thresholds.hot_min}`} />
          </div>
          <p className="lead-score-banner__reason">{result.classification_reason}</p>
        </div>
      </section>

      <div className="lead-bant-grid">
        {BANT_ORDER.map((key) => {
          const item = breakdown[key] || { label: key, score: 0, max_score: 25, percentage: 0, status: 'missing', reason: 'Not evaluated.' };
          const barTone = item.status === 'strong'
            ? 'strong'
            : item.status === 'moderate'
              ? 'moderate'
              : item.status === 'weak'
                ? 'weak'
                : 'missing';
          return (
            <article className="lead-card lead-bant-card" key={key}>
              <div className="lead-bant-card__top">
                <h3>{item.label}</h3>
                <span className={`lead-status-chip lead-status-chip--${barTone}`}>{item.status}</span>
              </div>
              <div className="lead-bant-card__score">
                <strong>{item.score}</strong>
                <span>/ {item.max_score} pts</span>
                <span className="lead-bant-card__pct">{item.percentage}%</span>
              </div>
              <div className="lead-progress" role="progressbar" aria-valuenow={item.score} aria-valuemin={0} aria-valuemax={item.max_score}>
                <div className={`lead-progress__fill lead-progress__fill--${barTone}`} style={{ width: `${item.percentage}%` }} />
              </div>
              {item.evidence
                ? <blockquote className="lead-evidence">{item.evidence}</blockquote>
                : <span className="lead-missing-pill">Not specified</span>}
              <p className="lead-card__reason">{item.reason}</p>
            </article>
          );
        })}
      </div>

      <div className="lead-dashboard__grid">
        <section className="lead-card">
          <h3>Extracted customer details</h3>
          <dl className="lead-fields-grid">
            {CUSTOMER_FIELDS.map(([key, label]) => {
              const value = customer[key];
              return (
                <div className="lead-field-item" key={key}>
                  <dt>{label}</dt>
                  <dd>
                    {value ? (
                      <>
                        {key === 'interest_level' ? (
                          <span className={`lead-interest-chip lead-interest-chip--${String(value).toLowerCase()}`}>
                            {value}
                          </span>
                        ) : (
                          <span>{value}</span>
                        )}
                        {key === 'budget' && budgetDetails?.approval_status && budgetDetails.approval_status !== 'unspecified' && (
                          <span className="lead-inline-tag">{budgetDetails.approval_status}</span>
                        )}
                        {key === 'budget' && budgetDetails?.currency && budgetDetails.currency !== 'INR' && budgetDetails.normalized_inr != null && (
                          <small className="lead-fx-note">
                            ≈ {formatInrCompact(budgetDetails.normalized_inr)} INR
                          </small>
                        )}
                      </>
                    ) : (
                      <span className="lead-missing-pill">Not specified</span>
                    )}
                  </dd>
                </div>
              );
            })}
          </dl>
        </section>

        <section className="lead-card">
          <h3>Missing information ({missingFields.length})</h3>
          {missingFields.length > 0 ? (
            <ul className="lead-missing-list">
              {missingFields.map((item) => (
                <li key={item.field}>
                  <div className="lead-missing-list__row">
                    <strong>{item.label}</strong>
                    <span className={`lead-priority lead-priority--${item.impact}`}>{item.impact} impact</span>
                  </div>
                  <small>{item.reason}</small>
                </li>
              ))}
            </ul>
          ) : (
            <p className="lead-complete-note">✓ All 10 structured customer fields were captured from the lead input.</p>
          )}
        </section>

        <section className="lead-card">
          <h3>Recommended follow-up actions</h3>
          <ul className="lead-actions-list">
            {actions.map((item, index) => (
              <li key={`${item.action}-${index}`}>
                <div className="lead-actions-list__top">
                  <span className={`lead-priority lead-priority--${item.priority}`}>{item.priority}</span>
                  <span className="lead-action-meta">{item.owner} · {item.timeframe}</span>
                </div>
                <strong>{item.action}</strong>
                <small>{item.reason}</small>
              </li>
            ))}
          </ul>
        </section>

        <section className="lead-card lead-email-card">
          <div className="lead-email-card__top">
            <div>
              <h3>Personalized follow-up email draft</h3>
              <span className="lead-draft-tag">Draft only · Not sent · Rule-based template</span>
            </div>
            <button className="button button--quiet" type="button" onClick={handleCopyEmail}>
              {copied ? 'Copied!' : 'Copy email'}
            </button>
          </div>
          <div className="lead-email-subject">
            <span>Subject:</span> {email.subject}
          </div>
          <pre className="lead-email-body">{email.body}</pre>
        </section>
      </div>

      {showJson && (
        <pre className="lead-raw-json">{JSON.stringify(result, null, 2)}</pre>
      )}

      <p className="lead-dashboard__notice">{result.notice}</p>
    </div>
  );
}

export function extractLeadQualification(output) {
  if (!output || typeof output !== 'object') return null;
  for (const value of Object.values(output)) {
    if (value && typeof value === 'object' && value.type === 'lead_qualification') {
      return value;
    }
  }
  return null;
}

function formatInrCompact(amount) {
  if (amount >= 10_000_000) return `₹${(amount / 10_000_000).toFixed(2).replace(/\.?0+$/, '')} Cr`;
  if (amount >= 100_000) return `₹${(amount / 100_000).toFixed(2).replace(/\.?0+$/, '')} lakh`;
  return `₹${Math.round(amount).toLocaleString('en-IN')}`;
}

function csvSafeCell(value) {
  const text = value == null ? '' : String(value);
  const safe = /^[=+\-@\t\r]/.test(text) ? `'${text}` : text;
  if (/[",\n\r]/.test(safe)) {
    return `"${safe.replace(/"/g, '""')}"`;
  }
  return safe;
}

function downloadLocalLeadCsv(result, executionId, workflowName, createdAt) {
  const customer = result.customer || {};
  const breakdown = result.scoring_breakdown || {};
  const budgetDetails = result.budget_details || {};
  const headers = [
    'Execution ID', 'Workflow', 'Run Date', 'Lead Score', 'Max Score', 'Classification',
    'Budget Score', 'Authority Score', 'Need Score', 'Timeline Score',
    'Customer Name', 'Company Name', 'Location', 'Designation', 'Company Size',
    'Budget', 'Normalized Budget (INR)', 'Purchase Timeline',
    'Decision-Making Authority', 'Business Requirements', 'Interest Level',
    'Missing Fields', 'Data Completeness (%)', 'Recommended Actions',
    'Follow-up Email Subject', 'Engine',
  ];
  const row = [
    executionId || '',
    workflowName || 'Sales Lead Qualification',
    createdAt || new Date().toISOString(),
    result.lead_score ?? '',
    result.max_score ?? 100,
    result.classification || '',
    breakdown.budget?.score ?? '',
    breakdown.authority?.score ?? '',
    breakdown.need?.score ?? '',
    breakdown.timeline?.score ?? '',
    customer.customer_name || 'Not specified',
    customer.company_name || 'Not specified',
    customer.location || 'Not specified',
    customer.designation || 'Not specified',
    customer.company_size || 'Not specified',
    customer.budget || 'Not specified',
    budgetDetails.normalized_inr ?? '',
    customer.purchase_timeline || 'Not specified',
    customer.decision_making_authority || 'Not specified',
    customer.business_requirements || 'Not specified',
    customer.interest_level || 'Not specified',
    (result.missing_fields || []).map((item) => item.label || item.field).join('; '),
    result.data_completeness?.percentage ?? '',
    (result.recommended_actions || []).map((item) => item.action).join(' | '),
    result.follow_up_email?.subject || '',
    'Rule-based BANT',
  ];
  const csv = [headers, row].map((r) => r.map(csvSafeCell).join(',')).join('\r\n');
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = `flowpilot-lead-${executionId || 'result'}.csv`;
  link.click();
  URL.revokeObjectURL(link.href);
}
