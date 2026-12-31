import { useCallback, useEffect, useMemo, useState } from 'react';
import { clearSession, downloadFile, request, signIn, signOut } from './api';
import { Editor } from './Editor';
import { LeadQualificationDashboard, extractLeadQualification } from './LeadQualificationDashboard';
import { EmailDraftCard, extractEmailDraft } from './EmailDraftCard';
import { WebsiteMonitorDashboard, extractWebsiteMonitor } from './WebsiteMonitorDashboard';
import { InvoiceProcessingDashboard, extractInvoiceResult } from './InvoiceProcessingDashboard';

const pages = [
  { id: 'overview', label: 'Overview', icon: '◫' },
  { id: 'workflows', label: 'Workflows', icon: '⌘' },
  { id: 'templates', label: 'Templates', icon: '▦' },
  { id: 'activity', label: 'Execution history', icon: '↗' },
];

function App() {
  const [user, setUser] = useState(null);
  const [authLoading, setAuthLoading] = useState(Boolean(localStorage.getItem('flowpilot.access')));
  const [page, setPage] = useState('overview');
  const [workflows, setWorkflows] = useState([]);
  const [executions, setExecutions] = useState([]);
  const [templates, setTemplates] = useState([]);
  const [stats, setStats] = useState(null);
  const [activeWorkflow, setActiveWorkflow] = useState(null);
  const [search, setSearch] = useState('');
  const [collapsed, setCollapsed] = useState(false);
  const [theme, setTheme] = useState(localStorage.getItem('flowpilot.theme') || 'dark');
  const [toast, setToast] = useState(null);
  const [profileOpen, setProfileOpen] = useState(false);
  const [profileName, setProfileName] = useState('');
  const [loading, setLoading] = useState(false);
  const notify = useCallback((message, tone = 'success') => {
    setToast({ message, tone });
    window.setTimeout(() => setToast(null), 3600);
  }, []);

  const refreshData = useCallback(async () => {
    setLoading(true);
    try {
      const [workflowRows, dashboard, runs, templateRows] = await Promise.all([
        request('/workflows'),
        request('/dashboard/stats'),
        request('/executions?limit=50'),
        request('/templates'),
      ]);
      setWorkflows(workflowRows);
      setStats(dashboard);
      setExecutions(runs);
      setTemplates(templateRows);
    } catch (error) {
      notify(error.message, 'error');
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem('flowpilot.theme', theme);
  }, [theme]);

  useEffect(() => {
    if (!localStorage.getItem('flowpilot.access')) {
      setAuthLoading(false);
      return;
    }
    request('/auth/me')
      .then(setUser)
      .catch(() => {
        clearSession();
        setUser(null);
      })
      .finally(() => setAuthLoading(false));
  }, []);

  useEffect(() => {
    if (user) refreshData();
  }, [refreshData, user]);

  const createWorkflow = async (template) => {
    try {
      const created = await request('/workflows', {
        method: 'POST',
        body: JSON.stringify({
          name: template?.name || 'Untitled workflow',
          description: template?.description || '',
          nodes: template?.nodes || [],
          edges: template?.edges || [],
        }),
      });
      setActiveWorkflow(created);
      notify(template ? 'Template added to your workflows.' : 'Workflow created.');
    } catch (error) {
      notify(error.message, 'error');
    }
  };

  const duplicateWorkflow = async (workflow) => {
    try {
      const duplicate = await request(`/workflows/${workflow.id}/duplicate`, { method: 'POST' });
      setWorkflows((current) => [duplicate, ...current]);
      notify('Workflow duplicated.');
    } catch (error) {
      notify(error.message, 'error');
    }
  };

  const deleteWorkflow = async (workflow) => {
    if (!window.confirm(`Delete "${workflow.name}"? This cannot be undone.`)) return;
    try {
      await request(`/workflows/${workflow.id}`, { method: 'DELETE' });
      setWorkflows((current) => current.filter((item) => item.id !== workflow.id));
      notify('Workflow deleted.');
    } catch (error) {
      notify(error.message, 'error');
    }
  };

  const startRun = async (workflow) => {
    try {
      const leadNode = (workflow.nodes || []).find((node) => node.type === 'llm' && node.data?.task === 'lead_qualification');
      const inputNode = (workflow.nodes || []).find((node) => node.type === 'customInput');
      const payloadInput = leadNode
        ? { lead: inputNode?.data?.sampleValue || '' }
        : { input: 'A sample request from the FlowPilot dashboard.' };
      const saved = await request(`/workflows/${workflow.id}/run`, {
        method: 'POST',
        headers: { 'Idempotency-Key': `dashboard-${workflow.id}-${Date.now()}` },
        body: JSON.stringify({ input: payloadInput }),
      });
      setPage('activity');
      notify(`Execution ${saved.status}.`);
      window.setTimeout(refreshData, 700);
    } catch (error) {
      notify(error.message, 'error');
    }
  };

  const updateSavedWorkflow = useCallback((saved) => {
    setWorkflows((current) => {
      const found = current.some((workflow) => workflow.id === saved.id);
      return found
        ? current.map((workflow) => workflow.id === saved.id ? saved : workflow)
        : [saved, ...current];
    });
  }, []);

  const logout = () => {
    signOut();
    setUser(null);
    setActiveWorkflow(null);
  };

  const submitProfile = async (event) => {
    event.preventDefault();
    try {
      const updated = await request('/auth/me', {
        method: 'PATCH',
        body: JSON.stringify({ name: profileName }),
      });
      setUser(updated);
      setProfileOpen(false);
      notify('Profile updated.');
    } catch (error) {
      notify(error.message, 'error');
    }
  };

  const filteredWorkflows = useMemo(() => workflows.filter((workflow) =>
    `${workflow.name} ${workflow.description}`.toLowerCase().includes(search.toLowerCase())
  ), [search, workflows]);

  if (authLoading) return <div className="app-loading"><div className="brand-mark">F</div><span>Preparing your workspace…</span></div>;
  if (!user) return <AuthScreen onSignedIn={setUser} notify={notify} />;
  if (activeWorkflow) {
    return (
      <>
        <Editor
          workflowId={activeWorkflow.id}
          onBack={() => {
            setActiveWorkflow(null);
            refreshData();
          }}
          onSaved={updateSavedWorkflow}
          notify={notify}
        />
        <Toast toast={toast} />
      </>
    );
  }

  return (
    <div className="app-layout">
      <aside className={`sidebar ${collapsed ? 'sidebar--collapsed' : ''}`}>
        <div className="sidebar__top">
          <button className="brand-lockup" type="button" onClick={() => setPage('overview')} aria-label="FlowPilot home">
            <span className="brand-mark">F</span>
            {!collapsed && <span>FlowPilot</span>}
          </button>
          <button className="icon-button sidebar-toggle" type="button" title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} onClick={() => setCollapsed(!collapsed)}>
            {collapsed ? '›' : '‹'}
          </button>
        </div>
        <button className="workspace-switcher" type="button" onClick={() => { setProfileName(user.name); setProfileOpen(true); }} title="Manage profile">
          <span className="avatar">{user.name?.slice(0, 1).toUpperCase()}</span>
          {!collapsed && <span className="workspace-label"><strong>{user.name}</strong><small>Personal workspace</small></span>}
          {!collapsed && <span className="chevron">⌄</span>}
        </button>
        <nav className="main-nav" aria-label="Main navigation">
          {!collapsed && <span className="nav-caption">WORKSPACE</span>}
          {pages.map((item) => (
            <button
              key={item.id}
              type="button"
              title={collapsed ? item.label : undefined}
              className={`nav-item ${page === item.id ? 'nav-item--active' : ''}`}
              onClick={() => setPage(item.id)}
            >
              <span className="nav-icon">{item.icon}</span>
              {!collapsed && <span>{item.label}</span>}
              {!collapsed && item.id === 'workflows' && <span className="nav-count">{workflows.length}</span>}
            </button>
          ))}
        </nav>
        <div className="sidebar__bottom">
          <button className="nav-item" type="button" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')} title="Toggle theme">
            <span className="nav-icon">{theme === 'dark' ? '☼' : '☾'}</span>
            {!collapsed && <span>{theme === 'dark' ? 'Light theme' : 'Dark theme'}</span>}
          </button>
          <button className="nav-item" type="button" onClick={logout} title="Sign out">
            <span className="nav-icon">↪</span>
            {!collapsed && <span>Sign out</span>}
          </button>
          {!collapsed && <div className="sidebar-version">FlowPilot <span>LOCAL DEMO</span></div>}
        </div>
      </aside>
      <main className="workspace">
        <header className="page-topbar">
          <div className="breadcrumbs"><span>Workspace</span><span className="breadcrumb-slash">/</span><strong>{pages.find((item) => item.id === page)?.label}</strong></div>
          <div className="topbar-actions">
            <span className="api-status"><i /> API connected</span>
            <button type="button" className="icon-button theme-top" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')} aria-label="Toggle theme">{theme === 'dark' ? '☼' : '☾'}</button>
            <button className="avatar avatar--button" type="button" onClick={() => { setProfileName(user.name); setProfileOpen(true); }} aria-label="Edit profile">{user.name?.slice(0, 1).toUpperCase()}</button>
          </div>
        </header>
        <section className="page-content">
          {page === 'overview' && (
            <Overview
              stats={stats}
              workflows={workflows}
              executions={executions}
              loading={loading}
              onCreate={() => createWorkflow()}
              onOpen={setActiveWorkflow}
              onRun={startRun}
              onNavigate={setPage}
            />
          )}
          {page === 'workflows' && (
            <WorkflowList
              workflows={filteredWorkflows}
              search={search}
              setSearch={setSearch}
              loading={loading}
              onCreate={() => createWorkflow()}
              onOpen={setActiveWorkflow}
              onRun={startRun}
              onDuplicate={duplicateWorkflow}
              onDelete={deleteWorkflow}
            />
          )}
          {page === 'templates' && <TemplateList templates={templates} onUse={createWorkflow} />}
          {page === 'activity' && <ActivityList executions={executions} workflows={workflows} loading={loading} onRefresh={refreshData} notify={notify} />}
        </section>
      </main>
      {profileOpen && (
        <div className="modal-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && setProfileOpen(false)}>
          <form className="profile-modal" onSubmit={submitProfile}>
            <div className="modal-heading"><div><span className="eyebrow">ACCOUNT</span><h2>Your profile</h2></div><button className="icon-button" type="button" onClick={() => setProfileOpen(false)} aria-label="Close">×</button></div>
            <label>Display name<input value={profileName} onChange={(event) => setProfileName(event.target.value)} required maxLength={120} /></label>
            <label>Email<input value={user.email} disabled /></label>
            <div className="modal-actions"><button className="button button--quiet" type="button" onClick={() => setProfileOpen(false)}>Cancel</button><button className="button button--primary" type="submit">Save profile</button></div>
          </form>
        </div>
      )}
      <Toast toast={toast} />
    </div>
  );
}

function AuthScreen({ onSignedIn, notify }) {
  const [mode, setMode] = useState('login');
  const [email, setEmail] = useState('');
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const submit = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      const user = await signIn(
        mode === 'login' ? '/auth/login' : '/auth/register',
        mode === 'login' ? { email, password } : { email, name, password }
      );
      onSignedIn(user);
      notify(mode === 'login' ? 'Welcome back.' : 'Your account is ready.');
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <main className="auth-shell">
      <div className="auth-decoration"><div className="auth-orbit auth-orbit--one" /><div className="auth-orbit auth-orbit--two" /><span className="auth-glow" /></div>
      <section className="auth-card">
        <div className="auth-brand"><span className="brand-mark">F</span><span>FlowPilot</span></div>
        <span className="eyebrow">YOUR AUTOMATION WORKSPACE</span>
        <h1>{mode === 'login' ? 'Welcome back' : 'Create your workspace'}</h1>
        <p className="auth-description">{mode === 'login' ? 'Sign in to keep your workflows moving.' : 'Build, test, and run your first workflow.'}</p>
        <form onSubmit={submit}>
          {mode === 'register' && <label>Your name<input autoComplete="name" value={name} onChange={(event) => setName(event.target.value)} required maxLength={120} /></label>}
          <label>Email address<input autoComplete="email" type="email" value={email} onChange={(event) => setEmail(event.target.value)} required /></label>
          <label>Password<input autoComplete={mode === 'login' ? 'current-password' : 'new-password'} type="password" value={password} onChange={(event) => setPassword(event.target.value)} minLength={8} required /></label>
          {error && <div className="form-error" role="alert">{error}</div>}
          <button className="button button--primary auth-submit" type="submit" disabled={busy}>{busy ? 'Please wait…' : mode === 'login' ? 'Sign in' : 'Create account'}<span>→</span></button>
        </form>
        <p className="auth-switch">{mode === 'login' ? 'New to FlowPilot?' : 'Already have an account?'} <button type="button" onClick={() => { setMode(mode === 'login' ? 'register' : 'login'); setError(''); }}>{mode === 'login' ? 'Create an account' : 'Sign in'}</button></p>
        <div className="auth-footnote"><span className="demo-dot" /> Local demo mode · AI responses are simulated</div>
      </section>
    </main>
  );
}

function Overview({ stats, workflows, executions, loading, onCreate, onOpen, onRun, onNavigate }) {
  const latest = executions.slice(0, 5);
  const days = Array.from({ length: 7 }, (_, index) => {
    const day = new Date();
    day.setDate(day.getDate() - (6 - index));
    const key = day.toLocaleDateString();
    return {
      label: day.toLocaleDateString(undefined, { weekday: 'short' }),
      count: executions.filter((run) => new Date(run.created_at).toLocaleDateString() === key).length,
    };
  });
  const peak = Math.max(1, ...days.map((item) => item.count));
  return (
    <>
      <div className="welcome-row">
        <div><span className="eyebrow">YOUR WORKSPACE</span><h1>Good work starts with a flow.</h1><p>Build reliable automations, one clear step at a time.</p></div>
        <button className="button button--primary" type="button" onClick={onCreate}><span>＋</span> New workflow</button>
      </div>
      <div className="stats-grid">
        <StatCard label="Total workflows" value={stats?.workflow_count} detail="In your workspace" icon="⌘" tone="violet" loading={loading} />
        <StatCard label="Successful runs" value={stats?.successful_executions} detail={`${stats?.success_rate || 0}% overall success`} icon="✓" tone="green" loading={loading} />
        <StatCard label="Failed runs" value={stats?.failed_executions} detail="Runs that need attention" icon="!" tone="red" loading={loading} />
        <StatCard label="Average duration" value={stats?.average_duration_ms ? `${stats.average_duration_ms} ms` : '—'} detail="Across successful runs" icon="◷" tone="blue" loading={loading} />
      </div>
      <div className="overview-grid">
        <section className="panel analytics-panel">
          <div className="section-heading"><div><h2>Execution activity</h2><p>Workflow runs over the last seven days</p></div><span className="chart-period">7 days</span></div>
          <div className="bar-chart" role="img" aria-label="Daily workflow execution counts">
            {days.map((day) => (
              <div className="bar-column" key={day.label}>
                <span className="bar-count">{day.count || ''}</span>
                <div className="bar-track"><div className="bar-fill" style={{ height: `${Math.max(day.count ? 9 : 3, (day.count / peak) * 100)}%` }} /></div>
                <span className="bar-label">{day.label}</span>
              </div>
            ))}
          </div>
          <div className="chart-legend"><span className="legend-dot" /> Executions <strong>{stats?.execution_count || 0}</strong></div>
        </section>
        <section className="panel quick-panel">
          <div className="section-heading"><div><h2>Quick start</h2><p>Make your first automation</p></div></div>
          <button type="button" className="quick-action" onClick={onCreate}><span className="quick-icon quick-icon--violet">＋</span><span><strong>Start from scratch</strong><small>Open a blank workflow canvas</small></span><b>→</b></button>
          <button type="button" className="quick-action" onClick={() => onNavigate('templates')}><span className="quick-icon quick-icon--blue">▦</span><span><strong>Browse templates</strong><small>Explore ready-to-run examples</small></span><b>→</b></button>
          <div className="quick-note"><span>✦</span> Every AI node runs in clearly labeled mock mode by default.</div>
        </section>
      </div>
      <section className="panel recent-panel">
        <div className="section-heading"><div><h2>Recent workflows</h2><p>Your latest automation projects</p></div><button type="button" className="text-action" onClick={() => onNavigate('workflows')}>View all <span>→</span></button></div>
        {loading && workflows.length === 0 ? <SkeletonRows /> : workflows.length ? (
          <div className="workflow-table">
            <div className="table-head"><span>WORKFLOW</span><span>LAST UPDATED</span><span>RUNS</span><span>STATUS</span><span /></div>
            {workflows.slice(0, 5).map((workflow) => (
              <div className="table-row" key={workflow.id}>
                <button type="button" className="workflow-name-cell" onClick={() => onOpen(workflow)}><span className="workflow-icon">⌘</span><span><strong>{workflow.name}</strong><small>{workflow.description || 'No description yet'}</small></span></button>
                <span className="muted-cell">{formatDate(workflow.updated_at)}</span>
                <span className="muted-cell">{workflow.execution_count}</span>
                <span className="status-pill status-pill--ready">Ready</span>
                <button type="button" className="icon-button row-open" onClick={() => onRun(workflow)} title="Run workflow">▶</button>
              </div>
            ))}
          </div>
        ) : <EmptyState title="No workflows yet" body="Start from a blank canvas or use a template to build your first flow." action="Create workflow" onAction={onCreate} />}
      </section>
      <section className="panel recent-runs-panel">
        <div className="section-heading"><div><h2>Recent activity</h2><p>Latest workflow execution results</p></div><button type="button" className="text-action" onClick={() => onNavigate('activity')}>All activity <span>→</span></button></div>
        <RunRows executions={latest} emptyText="Your workflow runs will appear here." />
      </section>
    </>
  );
}

function StatCard({ label, value, detail, icon, tone, loading }) {
  return <div className="stat-card"><div className="stat-card__top"><span>{label}</span><span className={`stat-icon stat-icon--${tone}`}>{icon}</span></div><strong className="stat-value">{loading && value == null ? <span className="skeleton skeleton--number" /> : value ?? 0}</strong><span className="stat-detail">{detail}</span></div>;
}

function WorkflowList({ workflows, search, setSearch, loading, onCreate, onOpen, onRun, onDuplicate, onDelete }) {
  return (
    <>
      <div className="page-heading"><div><span className="eyebrow">AUTOMATIONS</span><h1>Workflows</h1><p>Design and manage your automations.</p></div><button className="button button--primary" type="button" onClick={onCreate}>＋ New workflow</button></div>
      <section className="panel list-panel">
        <div className="list-toolbar"><label className="search-box"><span>⌕</span><input placeholder="Search workflows…" value={search} onChange={(event) => setSearch(event.target.value)} /></label><span className="list-count">{workflows.length} workflows</span></div>
        {loading && workflows.length === 0 ? <SkeletonRows /> : workflows.length ? (
          <div className="workflow-list">{workflows.map((workflow) => (
            <article className="workflow-card" key={workflow.id}>
              <button className="workflow-card__main" type="button" onClick={() => onOpen(workflow)}><span className="workflow-icon workflow-icon--large">⌘</span><span className="workflow-card__text"><strong>{workflow.name}</strong><small>{workflow.description || 'No description added'}</small><small className="workflow-card__meta">Updated {formatDate(workflow.updated_at)} · {workflow.execution_count} runs</small></span></button>
              <div className="workflow-card__actions"><button className="button button--quiet" type="button" onClick={() => onRun(workflow)}>▶ Run</button><button className="icon-button" type="button" title="Duplicate" onClick={() => onDuplicate(workflow)}>⧉</button><button className="icon-button" type="button" title="Delete" onClick={() => onDelete(workflow)}>⌫</button></div>
            </article>
          ))}</div>
        ) : <EmptyState title={search ? 'No matching workflows' : 'Your workspace is ready'} body={search ? 'Try a different workflow name or description.' : 'Create a workflow or explore a template to get started.'} action={search ? undefined : 'Create workflow'} onAction={onCreate} />}
      </section>
    </>
  );
}

function TemplateList({ templates, onUse }) {
  const templateModeLabel = (template) => {
    const types = new Set((template.nodes || []).map((n) => n.type));
    if (types.has('websiteMonitor')) return 'Live HTTP monitor';
    if (types.has('invoiceProcessor')) return 'PyMuPDF parser';
    const tasks = new Set((template.nodes || []).filter((n) => n.type === 'llm').map((n) => n.data?.task));
    if (tasks.has('email_draft')) return 'Template-based';
    if (tasks.has('resume_analysis') || tasks.has('lead_qualification')) return 'Rule-based';
    return 'AI assisted';
  };
  return (
    <>
      <div className="page-heading"><div><span className="eyebrow">STARTER FLOWS</span><h1>Workflow templates</h1><p>Ready-to-run examples with sample data and transparent workflows.</p></div></div>
      <div className="template-grid">{templates.map((template, index) => (
        <article className="template-card" key={template.slug}>
          <div className={`template-art template-art--${index % 5}`}><span>{['✦', '◈', '⌁', '✉', '▤'][index % 5]}</span><div className="template-art__nodes"><i /><i /><i /></div></div>
          <div className="template-card__body"><span className="template-tag">{template.nodes.length} steps · {templateModeLabel(template)}</span><h2>{template.name}</h2><p>{template.description}</p><button className="button button--quiet template-use" type="button" onClick={() => onUse(template)}>Use template <span>→</span></button></div>
        </article>
      ))}</div>
    </>
  );
}

function ActivityList({ executions, workflows, loading, onRefresh, notify }) {
  const [expandedId, setExpandedId] = useState(null);
  const hasLeadRuns = executions.some((run) => Boolean(extractLeadQualification(run.output)));

  const exportAllLeads = async () => {
    try {
      await downloadFile('/executions/leads/export.csv', 'flowpilot-lead-qualifications.csv');
      notify?.('Lead qualifications exported to CSV.');
    } catch (error) {
      notify?.(error.message, 'error');
    }
  };

  return (
    <>
      <div className="page-heading">
        <div><span className="eyebrow">OBSERVABILITY</span><h1>Execution history</h1><p>Inspect recent runs, rule-based lead qualifications, and node outputs.</p></div>
        <div className="activity-header-actions">
          {hasLeadRuns && (
            <button className="button button--primary" type="button" onClick={exportAllLeads}>Export leads CSV</button>
          )}
          <button className="button button--quiet" type="button" onClick={onRefresh}>↻ Refresh</button>
        </div>
      </div>
      <section className="panel activity-panel">
        {loading && executions.length === 0 ? <SkeletonRows /> : executions.length ? executions.map((run) => {
          const leadResult = extractLeadQualification(run.output);
          const emailDraft = extractEmailDraft(run.output, run.nodes);
          const monitorReport = extractWebsiteMonitor(run.output, run.nodes);
          const invoiceResult = extractInvoiceResult(run.output, run.nodes);
          const isExpanded = expandedId === run.id;
          const badgeTone = leadResult?.classification?.toLowerCase();
          const hasOutput = Boolean(run.output && Object.keys(run.output).length > 0);
          const canExpand = Boolean(leadResult || emailDraft || monitorReport || invoiceResult || hasOutput || (run.nodes || []).length > 0);
          return (
            <div className="activity-item" key={run.id}>
              <article className="activity-row">
                <span className={`activity-icon activity-icon--${run.status}`}>{run.status === 'succeeded' ? '✓' : run.status === 'failed' ? '!' : '◷'}</span>
                <div className="activity-main">
                  <strong>{run.workflow_name || workflows.find((item) => item.id === run.workflow_id)?.name || 'Workflow'}</strong>
                  <span>
                    Run #{run.id} · {formatDate(run.created_at)}
                    {leadResult && ` · ${leadResult.customer?.customer_name || 'Unnamed lead'}${leadResult.customer?.company_name ? ` (${leadResult.customer.company_name})` : ''} · Rule-based`}
                    {emailDraft && !monitorReport && ` · ${emailDraft.category_label || 'Email preview'}${emailDraft.tone ? ` · ${emailDraft.tone}` : ''}${emailDraft.template_generated ? ' · Template-generated' : ''}`}
                    {monitorReport && ` · ${monitorReport.url} · ${monitorReport.uptime_percentage}% uptime`}
                    {invoiceResult && ` · ${invoiceResult.invoice_number || invoiceResult.filename}${invoiceResult.vendor ? ` (${invoiceResult.vendor})` : ''}`}
                  </span>
                  {run.error && <small className="error-text">{run.error}</small>}
                </div>
                {leadResult && (
                  <span className={`lead-badge lead-badge--${badgeTone}`}>
                    {leadResult.classification} · {leadResult.lead_score}/100
                  </span>
                )}
                {monitorReport && (
                  <span className={`monitor-status-badge ${monitorReport.is_up ? 'monitor-status-badge--up' : 'monitor-status-badge--down'}`}>
                    {monitorReport.is_up ? 'UP' : 'DOWN'} · {monitorReport.response_time_ms} ms
                  </span>
                )}
                {invoiceResult && (
                  <span className={`invoice-badge ${invoiceResult.calculation_valid ? 'invoice-badge--valid' : 'invoice-badge--invalid'}`}>
                    {invoiceResult.is_duplicate ? 'Duplicate' : invoiceResult.calculation_valid ? 'Valid' : 'Mismatch'}
                  </span>
                )}
                {emailDraft && !monitorReport && (
                  <span className={`provider-label ${emailDraft.template_generated ? 'provider-label--template_engine' : 'provider-label--mock'}`}>
                    {emailDraft.template_name || 'Email preview'}
                  </span>
                )}
                <span className={`status-pill status-pill--${run.status}`}>{run.status}</span>
                <span className="activity-duration">{run.duration_ms == null ? '—' : `${run.duration_ms} ms`}</span>
                {canExpand && (
                  <button
                    className="button button--quiet"
                    type="button"
                    onClick={() => setExpandedId(isExpanded ? null : run.id)}
                  >
                    {isExpanded ? 'Hide details' : (monitorReport ? 'View monitor' : invoiceResult ? 'View invoice' : emailDraft ? 'View draft' : leadResult ? 'View report' : 'View details')}
                  </button>
                )}
              </article>
              {isExpanded && (
                <div className="activity-expanded">
                  {(run.nodes || []).length > 0 && (
                    <div className="execution-nodes activity-nodes">
                      {run.nodes.map((node) => (
                        <div className={`execution-node execution-node--${node.status}`} key={node.node_id} title={node.error || ''}>
                          <strong>{node.node_id}</strong>
                          <span className={`status-pill status-pill--${node.status}`}>{node.status}</span>
                          {node.duration_ms != null && <span>{node.duration_ms} ms</span>}
                          {node.attempts > 1 && <span className="attempt-tag">{node.attempts} attempts</span>}
                          {node.output?.provider === 'rule_based' && <span className="node-mode-tag node-mode-tag--local">Rule-based</span>}
                          {node.output?.provider === 'template_engine' && <span className="node-mode-tag node-mode-tag--template">Template</span>}
                          {node.output?.provider === 'http_monitor' && <span className="node-mode-tag node-mode-tag--local">Live HTTP</span>}
                          {node.output?.provider === 'pymupdf' && <span className="node-mode-tag node-mode-tag--template">PyMuPDF</span>}
                          {node.output?.simulated && <span className="simulated-tag">Simulated</span>}
                        </div>
                      ))}
                    </div>
                  )}
                  {leadResult && (
                    <LeadQualificationDashboard
                      result={leadResult}
                      executionId={run.id}
                      workflowName={run.workflow_name}
                      createdAt={run.created_at}
                      notify={notify}
                    />
                  )}
                  {monitorReport && (
                    <WebsiteMonitorDashboard
                      report={monitorReport}
                      workflowId={run.workflow_id}
                      notify={notify}
                    />
                  )}
                  {invoiceResult && (
                    <InvoiceProcessingDashboard
                      invoice={invoiceResult}
                      notify={notify}
                    />
                  )}
                  {emailDraft && !monitorReport && (
                    <EmailDraftCard draft={emailDraft} notify={notify} />
                  )}
                  {hasOutput && (
                    <details className="raw-json-section">
                      <summary>View Raw JSON</summary>
                      <pre className="execution-raw-json">{JSON.stringify(run.output, null, 2)}</pre>
                    </details>
                  )}
                </div>
              )}
            </div>
          );
        }) : <EmptyState title="Nothing has run yet" body="Run a workflow to see its status and node-level execution history." />}
      </section>
    </>
  );
}

function RunRows({ executions, emptyText }) {
  if (!executions.length) return <div className="inline-empty">{emptyText}</div>;
  return <div className="run-list">{executions.map((run) => (
    <div className="run-row" key={run.id}><span className={`run-mark run-mark--${run.status}`}>{run.status === 'succeeded' ? '✓' : run.status === 'failed' ? '!' : '◷'}</span><span className="run-title"><strong>{run.workflow_name}</strong><small>Run #{run.id}</small></span><span className={`status-pill status-pill--${run.status}`}>{run.status}</span><span className="run-time">{formatDate(run.created_at)}</span></div>
  ))}</div>;
}

function EmptyState({ title, body, action, onAction }) {
  return <div className="empty-state"><span className="empty-state__icon">⌘</span><h3>{title}</h3><p>{body}</p>{action && <button className="button button--primary" type="button" onClick={onAction}>{action}</button>}</div>;
}

function SkeletonRows() {
  return <div className="skeleton-rows">{[0, 1, 2].map((row) => <div className="skeleton-row" key={row}><i /><span /><span /></div>)}</div>;
}

function Toast({ toast }) {
  if (!toast) return null;
  return <div className={`toast toast--${toast.tone}`} role={toast.tone === 'error' ? 'alert' : 'status'}><span>{toast.tone === 'error' ? '!' : '✓'}</span>{toast.message}</div>;
}

function formatDate(value) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
}

export default App;
