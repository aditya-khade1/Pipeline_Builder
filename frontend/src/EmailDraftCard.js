import { useEffect, useState } from 'react';

export const EMAIL_CATEGORY_OPTIONS = [
  { value: 'auto', label: 'Auto-detect category' },
  { value: 'job_application', label: 'Job applications' },
  { value: 'follow_up', label: 'Follow-up emails' },
  { value: 'sales_outreach', label: 'Sales outreach' },
  { value: 'customer_support', label: 'Customer support' },
  { value: 'meeting_request', label: 'Meeting requests' },
  { value: 'business_proposal', label: 'Business proposals' },
  { value: 'internship_application', label: 'Internship applications' },
  { value: 'thank_you', label: 'Thank-you emails' },
];

export const EMAIL_TONE_OPTIONS = [
  { value: 'professional', label: 'Professional' },
  { value: 'formal', label: 'Formal' },
  { value: 'friendly', label: 'Friendly' },
  { value: 'concise', label: 'Concise' },
];

export function EmailDraftCard({
  draft,
  onRegenerate,
  onSelectTemplate,
  regenerating = false,
  notify,
}) {
  const originalTo = draft?.email?.to || '';
  const originalSubject = draft?.email?.subject || '';
  const originalBody = draft?.email?.body || '';

  const [to, setTo] = useState(originalTo);
  const [subject, setSubject] = useState(originalSubject);
  const [body, setBody] = useState(originalBody);
  const [draftBeforeEdit, setDraftBeforeEdit] = useState(null);
  const [isEditing, setIsEditing] = useState(false);
  const [copied, setCopied] = useState(false);
  const [showDetails, setShowDetails] = useState(false);

  useEffect(() => {
    setTo(draft?.email?.to || '');
    setSubject(draft?.email?.subject || '');
    setBody(draft?.email?.body || '');
    setIsEditing(false);
    setDraftBeforeEdit(null);
  }, [draft]);

  if (!draft) return null;

  const isEdited =
    to !== originalTo
    || subject !== originalSubject
    || body !== originalBody;

  const isTemplateDraft = Boolean(draft.template_generated);
  const availableTemplates = draft.available_templates || [];
  const missingFields = draft.missing_fields || [];
  const extractedEntries = Object.entries(draft.extracted || {}).filter(([, val]) => {
    if (Array.isArray(val)) return val.length > 0;
    return val !== null && val !== undefined && String(val).trim() !== '';
  });

  const gmailUrl = buildGmailComposeUrl(to, subject, body);

  const handleCopy = async () => {
    const parts = [];
    if (to.trim()) parts.push(`To: ${to.trim()}`);
    parts.push(`Subject: ${subject}`);
    parts.push('', body);
    try {
      await navigator.clipboard.writeText(parts.join('\n'));
      setCopied(true);
      notify?.('Email copied to clipboard.');
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      notify?.('Could not copy email.', 'error');
    }
  };

  const handleStartEdit = () => {
    setDraftBeforeEdit({ to, subject, body });
    setIsEditing(true);
  };

  const handleDoneEdit = () => {
    setIsEditing(false);
    setDraftBeforeEdit(null);
  };

  const handleCancelEdit = () => {
    if (draftBeforeEdit) {
      setTo(draftBeforeEdit.to);
      setSubject(draftBeforeEdit.subject);
      setBody(draftBeforeEdit.body);
    }
    setIsEditing(false);
    setDraftBeforeEdit(null);
  };

  const handleReset = () => {
    setTo(originalTo);
    setSubject(originalSubject);
    setBody(originalBody);
  };

  const handleDownload = () => {
    const lines = [];
    if (to.trim()) lines.push(`To: ${to.trim()}`);
    lines.push(`Subject: ${subject}`, '', body);
    const blob = new Blob([lines.join('\n')], { type: 'text/plain;charset=utf-8' });
    const slug = (subject || 'email-draft')
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-|-$/g, '')
      .slice(0, 48) || 'email-draft';
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = `${slug}.txt`;
    link.click();
    URL.revokeObjectURL(link.href);
    notify?.('Email draft downloaded.');
  };

  return (
    <div className="email-draft-card">
      <div className="email-draft-card__header">
        <div>
          <div className="email-draft-card__badges">
            {isTemplateDraft ? (
              <>
                <span className="provider-label provider-label--template_engine">Template-generated · Jinja2</span>
                <span className="email-meta-pill">Not AI-generated</span>
              </>
            ) : (
              <span className="provider-label provider-label--mock">Email preview</span>
            )}
            {draft.category_label && (
              <span className="email-meta-pill email-meta-pill--accent">{draft.category_label}</span>
            )}
            {draft.tone && (
              <span className="email-meta-pill">{draft.tone}</span>
            )}
            <span className="email-meta-pill email-meta-pill--safe">Draft only · Not sent</span>
            {isEdited && <span className="email-meta-pill email-meta-pill--edited">Edited</span>}
          </div>
          <h2>{draft.template_name || 'Formatted email preview'}</h2>
        </div>

        <div className="email-draft-card__actions">
          <button className="button button--quiet" type="button" onClick={handleCopy}>
            {copied ? 'Copied!' : 'Copy Email'}
          </button>
          {isEditing ? (
            <>
              <button className="button button--primary" type="button" onClick={handleDoneEdit}>
                Done Editing
              </button>
              <button className="button button--quiet" type="button" onClick={handleCancelEdit}>
                Cancel
              </button>
            </>
          ) : (
            <button className="button button--quiet" type="button" onClick={handleStartEdit}>
              Edit Draft
            </button>
          )}
          {onRegenerate && (
            <button
              className="button button--quiet"
              type="button"
              onClick={onRegenerate}
              disabled={regenerating}
            >
              {regenerating ? 'Regenerating…' : '↻ Regenerate'}
            </button>
          )}
          <button className="button button--quiet" type="button" onClick={handleDownload}>
            Download
          </button>
          <a
            className="button button--gmail"
            href={gmailUrl}
            target="_blank"
            rel="noopener noreferrer"
          >
            Open in Gmail ↗
          </a>
        </div>
      </div>

      {availableTemplates.length > 1 && (
        <div className="email-template-switcher" role="tablist" aria-label="Email templates">
          <span className="email-template-switcher__label">Template:</span>
          {availableTemplates.map((tpl) => {
            const active = tpl.index === draft.template_index;
            return (
              <button
                key={tpl.id}
                type="button"
                role="tab"
                aria-selected={active}
                className={`email-template-chip ${active ? 'email-template-chip--active' : ''}`}
                onClick={() => onSelectTemplate?.(tpl.index)}
                disabled={!onSelectTemplate || regenerating || active}
                title={tpl.description}
              >
                {tpl.name}
              </button>
            );
          })}
        </div>
      )}

      <div className={`email-preview-shell ${isEditing ? 'email-preview-shell--editing' : ''}`}>
        <div className="email-preview-row">
          <label htmlFor="email-draft-to">To</label>
          {isEditing ? (
            <input
              id="email-draft-to"
              type="email"
              aria-label="Email recipient"
              placeholder="recipient@example.com (optional)"
              value={to}
              onChange={(event) => setTo(event.target.value)}
            />
          ) : (
            <div className={`email-preview-value ${to.trim() ? '' : 'email-preview-value--empty'}`}>
              {to.trim() || 'Not specified'}
            </div>
          )}
        </div>

        <div className="email-preview-row email-preview-row--subject">
          <label htmlFor="email-draft-subject">Subject</label>
          {isEditing ? (
            <input
              id="email-draft-subject"
              type="text"
              aria-label="Email subject"
              value={subject}
              onChange={(event) => setSubject(event.target.value)}
            />
          ) : (
            <div className={`email-preview-value email-preview-value--subject ${subject.trim() ? '' : 'email-preview-value--empty'}`}>
              {subject.trim() || 'No subject'}
            </div>
          )}
        </div>

        <div className="email-preview-body">
          <div className="email-preview-body__bar">
            <span>Body {isEditing ? '· Editing mode' : '· Formatted preview'}</span>
            {isEdited && (
              <button type="button" className="text-action" onClick={handleReset}>
                Reset to generated
              </button>
            )}
          </div>
          {isEditing ? (
            <textarea
              aria-label="Email body"
              value={body}
              onChange={(event) => setBody(event.target.value)}
              rows={11}
            />
          ) : (
            <div className="email-preview-body__text" data-testid="email-preview-body">
              {body}
            </div>
          )}
        </div>
      </div>

      {missingFields.length > 0 && (
        <div className="email-missing-box">
          <strong>Optional details not provided</strong>
          <p>
            No fake details were inserted. Add{' '}
            {missingFields.map((item) => item.label).join(', ')}{' '}
            to personalize further.
          </p>
        </div>
      )}

      <div className="email-draft-card__footer">
        <p className="email-draft-card__notice">
          {draft.notice || 'Preview only — emails are never sent automatically. Use Open in Gmail to review and send yourself.'}
        </p>
        {extractedEntries.length > 0 && (
          <div className="email-draft-card__footer-links">
            <button type="button" className="text-action" onClick={() => setShowDetails((v) => !v)}>
              {showDetails ? 'Hide extracted fields' : `Extracted fields (${extractedEntries.length})`}
            </button>
          </div>
        )}
      </div>

      {showDetails && extractedEntries.length > 0 && (
        <dl className="email-extracted-grid">
          {extractedEntries.map(([key, val]) => (
            <div key={key}>
              <dt>{key.replace(/_/g, ' ')}</dt>
              <dd>{Array.isArray(val) ? val.join(', ') : String(val)}</dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}

export function extractEmailDraft(output, nodes = []) {
  // 1. Check workflow output dictionary first (handles email_draft, email objects, or JSON strings)
  if (output && typeof output === 'object') {
    for (const value of Object.values(output)) {
      const normalized = normalizeEmailCandidate(value);
      if (normalized) return normalized;
    }
  }
  // 2. Fallback: inspect individual node outputs (e.g. an `email` node in the graph)
  if (Array.isArray(nodes)) {
    for (const node of nodes) {
      const normalized = normalizeEmailCandidate(node?.output?.value);
      if (normalized) return normalized;
    }
  }
  return null;
}

function normalizeEmailCandidate(value) {
  let candidate = value;
  if (typeof candidate === 'string') {
    const trimmed = candidate.trim();
    if (!trimmed.startsWith('{')) return null;
    try {
      candidate = JSON.parse(trimmed);
    } catch {
      return null;
    }
  }
  if (!candidate || typeof candidate !== 'object') return null;

  // Full Jinja2 email_draft payload
  if (candidate.type === 'email_draft' && candidate.email) {
    return candidate;
  }

  // Generic email object ({ to?, subject, body }) e.g. from an Email node
  const hasSubject = typeof candidate.subject === 'string';
  const hasBody = typeof candidate.body === 'string';
  if (hasSubject && hasBody) {
    return {
      type: 'email_draft',
      template_generated: false,
      sent: false,
      auto_sent: false,
      template_name: 'Email preview',
      email: {
        to: typeof candidate.to === 'string' ? candidate.to : '',
        to_name: typeof candidate.to_name === 'string' ? candidate.to_name : '',
        subject: candidate.subject,
        body: candidate.body,
      },
      extracted: {},
      missing_fields: [],
      available_templates: [],
      notice: 'Preview only — this email has NOT been sent automatically. Use Open in Gmail to review and send yourself.',
    };
  }
  return null;
}

function buildGmailComposeUrl(to, subject, body) {
  const safeBody = body.length <= 1400 ? body : `${body.slice(0, 1390).trimEnd()}…`;
  const params = ['view=cm', 'fs=1'];
  if (to.trim()) params.push(`to=${encodeURIComponent(to.trim())}`);
  if (subject.trim()) params.push(`su=${encodeURIComponent(subject.trim())}`);
  if (safeBody.trim()) params.push(`body=${encodeURIComponent(safeBody)}`);
  return `https://mail.google.com/mail/?${params.join('&')}`;
}
