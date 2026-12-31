import { useCallback, useEffect, useState } from 'react';
import { downloadFile, request } from './api';

export function InvoiceProcessingDashboard({ invoice, notify }) {
  const [records, setRecords] = useState([]);
  const [reviewStatus, setReviewStatus] = useState(invoice?.review_status || 'pending_review');
  const [reviewNotes, setReviewNotes] = useState('');
  const [busy, setBusy] = useState(false);

  const loadInvoices = useCallback(async () => {
    try {
      const rows = await request('/invoices');
      setRecords(rows);
    } catch {
      // ignore if offline
    }
  }, []);

  useEffect(() => {
    setReviewStatus(invoice?.review_status || 'pending_review');
    loadInvoices();
  }, [invoice, loadInvoices]);

  if (!invoice) return null;

  const submitReview = async (status, targetId = invoice.invoice_id) => {
    if (!targetId) return;
    setBusy(true);
    try {
      const updated = await request(`/invoices/${targetId}/review`, {
        method: 'POST',
        body: JSON.stringify({ status, notes: reviewNotes }),
      });
      if (targetId === invoice.invoice_id) {
        setReviewStatus(updated.review_status);
      }
      await loadInvoices();
      notify?.(`Invoice #${targetId} marked as ${status.replace('_', ' ')}.`);
    } catch (error) {
      notify?.(error.message, 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleExport = async (format) => {
    try {
      await downloadFile(`/invoices/export.${format}`, `flowpilot-invoices.${format}`);
      notify?.(`Invoices exported as ${format.toUpperCase()}.`);
    } catch (error) {
      notify?.(error.message, 'error');
    }
  };

  const fmtMoney = (val) => {
    if (val === null || val === undefined) return null;
    const prefix = invoice.currency === 'USD' ? '$' : invoice.currency === 'EUR' ? '€' : '₹';
    return `${prefix}${Number(val).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  };

  return (
    <div className="invoice-dashboard">
      <div className="lead-dashboard__heading">
        <div>
          <div className="lead-dashboard__tags">
            <span className="provider-label provider-label--rule_based">PyMuPDF (fitz) · local</span>
            <span className={`invoice-badge ${invoice.calculation_valid ? 'invoice-badge--valid' : 'invoice-badge--invalid'}`}>
              {invoice.calculation_valid ? '✓ Calculation valid' : '✕ Calculation mismatch'}
            </span>
            {invoice.is_duplicate && (
              <span className="invoice-badge invoice-badge--duplicate">
                ⚠ Duplicate of #{invoice.duplicate_of_id}
              </span>
            )}
            <span className={`invoice-badge invoice-badge--${reviewStatus}`}>
              {reviewStatus.replace('_', ' ')}
            </span>
          </div>
          <h2>{invoice.invoice_number || invoice.filename || 'Processed Invoice'}</h2>
          {invoice.vendor && <span className="lead-dashboard__subtitle">{invoice.vendor}</span>}
        </div>

        <div className="lead-dashboard__actions">
          <button className="button button--quiet" type="button" onClick={() => handleExport('csv')}>
            Export CSV
          </button>
          <button className="button button--primary" type="button" onClick={() => handleExport('xlsx')}>
            Export Excel (.xlsx)
          </button>
        </div>
      </div>

      {invoice.is_duplicate && (
        <div className="invoice-alert invoice-alert--duplicate">
          <strong>Duplicate invoice detected:</strong> Matches existing record <strong>Invoice #{invoice.duplicate_of_id}</strong> for the same vendor and invoice number. Please review carefully before approving.
        </div>
      )}

      {!invoice.calculation_valid && (
        <div className="invoice-alert invoice-alert--error">
          <strong>Arithmetic mismatch detected:</strong>{' '}
          {invoice.validation_notes?.[0] || 'Subtotal + tax does not match the stated total amount.'}
        </div>
      )}

      <div className="lead-dashboard__grid">
        <section className="lead-card">
          <h3>Extracted invoice fields</h3>
          <dl className="lead-fields-grid">
            {[
              ['Invoice number', invoice.invoice_number],
              ['Vendor', invoice.vendor],
              ['Invoice date', invoice.invoice_date],
              ['GSTIN', invoice.gstin],
              ['Subtotal', fmtMoney(invoice.subtotal)],
              ['Tax amount', fmtMoney(invoice.tax_amount) ? `${fmtMoney(invoice.tax_amount)}${invoice.tax_rate != null ? ` (${invoice.tax_rate}%)` : ''}` : null],
              ['Total amount', fmtMoney(invoice.total_amount)],
              ['Calculated total', fmtMoney(invoice.calculated_total)],
            ].map(([label, val]) => (
              <div className="lead-field-item" key={label}>
                <dt>{label}</dt>
                <dd>{val ? <span>{val}</span> : <span className="lead-missing-pill">Not found</span>}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section className="lead-card">
          <h3>Validation &amp; manual review</h3>
          <ul className="invoice-notes-list">
            {(invoice.validation_notes || []).map((note, idx) => (
              <li key={idx}>{note}</li>
            ))}
          </ul>
          {invoice.invoice_id && (
            <div className="invoice-review-box">
              <textarea
                rows={2}
                placeholder="Optional review notes (e.g., confirmed variance with vendor)"
                value={reviewNotes}
                onChange={(event) => setReviewNotes(event.target.value)}
              />
              <div className="invoice-review-actions">
                <button
                  className="button button--primary"
                  type="button"
                  disabled={busy}
                  onClick={() => submitReview('approved')}
                >
                  ✓ Approve invoice
                </button>
                <button
                  className="button button--quiet"
                  type="button"
                  disabled={busy}
                  onClick={() => submitReview('rejected')}
                >
                  ✕ Reject invoice
                </button>
              </div>
            </div>
          )}
        </section>
      </div>

      {invoice.extracted_text_preview && (
        <details className="raw-json-section">
          <summary>View Extracted PDF Text (PyMuPDF)</summary>
          <pre className="execution-raw-json">{invoice.extracted_text_preview}</pre>
        </details>
      )}

      {records.length > 0 && (
        <section className="lead-card">
          <h3>Stored invoice records ({records.length})</h3>
          <div className="monitor-table-wrap">
            <table className="monitor-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Invoice #</th>
                  <th>Vendor</th>
                  <th>Total</th>
                  <th>Math</th>
                  <th>Dup</th>
                  <th>Review</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {records.slice(0, 15).map((rec) => (
                  <tr key={rec.id}>
                    <td>#{rec.id}</td>
                    <td>{rec.invoice_number || '—'}</td>
                    <td>{rec.vendor || '—'}</td>
                    <td>{rec.total_amount != null ? `₹${Number(rec.total_amount).toLocaleString('en-IN')}` : '—'}</td>
                    <td>{rec.calculation_valid ? '✓ Valid' : '✕ Mismatch'}</td>
                    <td>{rec.is_duplicate ? `Yes (#${rec.duplicate_of_id})` : 'No'}</td>
                    <td>
                      <span className={`invoice-badge invoice-badge--${rec.review_status}`}>
                        {rec.review_status.replace('_', ' ')}
                      </span>
                    </td>
                    <td>
                      <div className="invoice-row-actions">
                        <button type="button" className="text-action" onClick={() => submitReview('approved', rec.id)}>Approve</button>
                        <button type="button" className="text-action" onClick={() => submitReview('rejected', rec.id)}>Reject</button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}

export function extractInvoiceResult(output, nodes = []) {
  if (output && typeof output === 'object') {
    for (const val of Object.values(output)) {
      if (val && typeof val === 'object' && val.type === 'invoice_processing') return val;
    }
  }
  if (Array.isArray(nodes)) {
    for (const node of nodes) {
      const v = node?.output?.value;
      if (v && typeof v === 'object' && v.type === 'invoice_processing') return v;
    }
  }
  return null;
}
