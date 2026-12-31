import '@testing-library/jest-dom';
import { fireEvent, render, screen } from '@testing-library/react';
import { EmailDraftCard, extractEmailDraft } from './EmailDraftCard';

const sampleTemplateDraft = {
  type: 'email_draft',
  template_generated: true,
  sent: false,
  auto_sent: false,
  category_label: 'Job application',
  tone: 'professional',
  template_name: 'Direct Role Fit',
  template_index: 0,
  available_templates: [
    { index: 0, id: 'job_application.direct_fit', name: 'Direct Role Fit', description: 'Direct fit' },
    { index: 1, id: 'job_application.impact_led', name: 'Achievement & Skills Led', description: 'Impact led' },
  ],
  email: {
    to: 'hiring@example.test',
    subject: 'Application for Backend Engineer',
    body: 'Dear Hiring Team,\n\nI am writing to apply.\n\nBest regards,\nAlex',
  },
  extracted: { role_title: 'Backend Engineer' },
  missing_fields: [],
  notice: 'Template-generated. Not AI-generated. Not sent automatically.',
};

test('renders formatted To, Subject, Body preview with preserved line breaks and action buttons', () => {
  render(<EmailDraftCard draft={sampleTemplateDraft} />);

  expect(screen.getByText('hiring@example.test')).toBeInTheDocument();
  expect(screen.getByText('Application for Backend Engineer')).toBeInTheDocument();

  const bodyEl = screen.getByTestId('email-preview-body');
  expect(bodyEl.textContent).toBe(sampleTemplateDraft.email.body);

  expect(screen.getByRole('button', { name: 'Copy Email' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Edit Draft' })).toBeInTheDocument();
  const gmailLink = screen.getByRole('link', { name: /Open in Gmail/i });
  expect(gmailLink).toHaveAttribute('target', '_blank');
  expect(gmailLink).toHaveAttribute('rel', 'noopener noreferrer');
  expect(gmailLink.getAttribute('href')).toContain('https://mail.google.com/mail/?view=cm&fs=1');
  expect(gmailLink.getAttribute('href')).toContain(encodeURIComponent('hiring@example.test'));
  expect(screen.getByText('Draft only · Not sent')).toBeInTheDocument();
});

test('Edit Draft toggles editable inputs, updates preview and Gmail link, and supports Reset', () => {
  render(<EmailDraftCard draft={sampleTemplateDraft} />);

  // Initially read-only preview (no body textarea)
  expect(screen.queryByRole('textbox', { name: 'Email body' })).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: 'Edit Draft' }));
  const subjectInput = screen.getByRole('textbox', { name: 'Email subject' });
  const bodyInput = screen.getByRole('textbox', { name: 'Email body' });

  fireEvent.change(subjectInput, { target: { value: 'Updated Subject Line' } });
  fireEvent.change(bodyInput, { target: { value: 'Hello,\n\nUpdated paragraph.\n\nThanks!' } });
  fireEvent.click(screen.getByRole('button', { name: 'Done Editing' }));

  expect(screen.getByText('Updated Subject Line')).toBeInTheDocument();
  expect(screen.getByTestId('email-preview-body').textContent).toBe('Hello,\n\nUpdated paragraph.\n\nThanks!');
  expect(screen.getByText('Edited')).toBeInTheDocument();
  expect(screen.getByRole('link', { name: /Open in Gmail/i }).getAttribute('href')).toContain(
    encodeURIComponent('Updated Subject Line')
  );

  fireEvent.click(screen.getByRole('button', { name: 'Reset to generated' }));
  expect(screen.getByText('Application for Backend Engineer')).toBeInTheDocument();
});

test('Copy Email writes To, Subject, and Body to clipboard', async () => {
  const writeText = jest.fn().mockResolvedValue(undefined);
  Object.assign(navigator, { clipboard: { writeText } });
  const notify = jest.fn();

  render(<EmailDraftCard draft={sampleTemplateDraft} notify={notify} />);
  fireEvent.click(screen.getByRole('button', { name: 'Copy Email' }));

  expect(writeText).toHaveBeenCalledWith(
    `To: hiring@example.test\nSubject: Application for Backend Engineer\n\n${sampleTemplateDraft.email.body}`
  );
});

test('extractEmailDraft normalizes both email_draft and plain email node objects', () => {
  const fromDraft = extractEmailDraft({ draft: sampleTemplateDraft });
  expect(fromDraft.email.subject).toBe('Application for Backend Engineer');

  const fromPlain = extractEmailDraft({
    result: { to: 'client@example.test', subject: 'Hello', body: 'Line 1\n\nLine 2' },
  });
  expect(fromPlain.email.to).toBe('client@example.test');
  expect(fromPlain.email.subject).toBe('Hello');
  expect(fromPlain.email.body).toBe('Line 1\n\nLine 2');
  expect(fromPlain.sent).toBe(false);

  const fromJsonString = extractEmailDraft({
    result: JSON.stringify({ to: 'a@b.test', subject: 'Parsed', body: 'Content' }),
  });
  expect(fromJsonString.email.subject).toBe('Parsed');

  expect(extractEmailDraft({ result: { category: 'sales' } })).toBeNull();
});
