import { useCallback, useEffect, useRef, useState } from 'react';
import { shallow } from 'zustand/shallow';
import { request } from './api';
import { useStore } from './store';
import { PipelineToolbar } from './toolbar';
import { PipelineUI } from './ui';
import { LeadQualificationDashboard, extractLeadQualification } from './LeadQualificationDashboard';
import {
  EMAIL_CATEGORY_OPTIONS,
  EMAIL_TONE_OPTIONS,
  EmailDraftCard,
  extractEmailDraft,
} from './EmailDraftCard';
import { WebsiteMonitorDashboard, extractWebsiteMonitor } from './WebsiteMonitorDashboard';
import { InvoiceProcessingDashboard, extractInvoiceResult } from './InvoiceProcessingDashboard';

const DEFAULT_LEAD_CONFIG = {
  weights: { budget: 25, authority: 25, need: 25, timeline: 25 },
  classification_thresholds: { hot_min: 80, warm_min: 50 },
  budget_thresholds_inr: { high: 2000000, medium: 500000, low: 100000, minimal: 1 },
};

const selector = (state) => ({
  nodes: state.nodes,
  edges: state.edges,
  setGraph: state.setGraph,
  undo: state.undo,
  redo: state.redo,
  getNodeID: state.getNodeID,
  addGraph: state.addGraph,
  updateNodeField: state.updateNodeField,
});

export const Editor = ({ workflowId, onBack, onSaved, notify }) => {
  const { nodes, edges, setGraph, undo, redo, getNodeID, addGraph, updateNodeField } = useStore(selector, shallow);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [loaded, setLoaded] = useState(false);
  const [saveState, setSaveState] = useState('Loading workflow');
  const [testInput, setTestInput] = useState('A sample customer message to classify.');
  const [leadInput, setLeadInput] = useState('');
  const [showScoringConfig, setShowScoringConfig] = useState(false);
  const [emailPrompt, setEmailPrompt] = useState('');
  const [emailCategory, setEmailCategory] = useState('auto');
  const [emailTone, setEmailTone] = useState('professional');
  const [emailTemplateIndex, setEmailTemplateIndex] = useState(0);
  const [monitorUrl, setMonitorUrl] = useState('https://example.com');
  const [monitorApprovedDomains, setMonitorApprovedDomains] = useState('');
  const [monitorRetries, setMonitorRetries] = useState(3);
  const [monitorAlertEmail, setMonitorAlertEmail] = useState('');
  const [invoiceFile, setInvoiceFile] = useState(null);
  const [selectedSampleInvoice, setSelectedSampleInvoice] = useState(null);
  const [sampleInvoices, setSampleInvoices] = useState([]);
  const invoiceFileInput = useRef(null);
  const [resumeText, setResumeText] = useState('');
  const [jobDescription, setJobDescription] = useState('');
  const [resumeFile, setResumeFile] = useState(null);
  const resumeFileInput = useRef(null);
  const [execution, setExecution] = useState(null);
  const [versions, setVersions] = useState([]);
  const [panelHeight, setPanelHeight] = useState(() => {
    const saved = Number(localStorage.getItem('flowpilot.executionPanelHeight'));
    if (Number.isFinite(saved) && saved >= 100) return saved;
    return Math.min(360, Math.max(180, Math.round(window.innerHeight * 0.42)));
  });
  const [isResizing, setIsResizing] = useState(false);
  const saveTimer = useRef(null);
  const clipboard = useRef(null);
  const runSequence = useRef(0);
  const panelRef = useRef(null);
  const resizeStartRef = useRef(null);

  const clampPanelHeight = useCallback((height) => {
    const maxHeight = Math.max(100, Math.floor(window.innerHeight * 0.8));
    return Math.min(maxHeight, Math.max(100, Math.round(height)));
  }, []);

  useEffect(() => {
    const onWindowResize = () => {
      setPanelHeight((current) => clampPanelHeight(current));
    };
    window.addEventListener('resize', onWindowResize);
    return () => window.removeEventListener('resize', onWindowResize);
  }, [clampPanelHeight]);

  useEffect(() => {
    if (!isResizing) return undefined;
    const onPointerMove = (event) => {
      if (!resizeStartRef.current) return;
      event.preventDefault();
      const deltaY = resizeStartRef.current.startY - event.clientY;
      setPanelHeight(clampPanelHeight(resizeStartRef.current.startHeight + deltaY));
    };
    const onPointerEnd = () => {
      setIsResizing(false);
      resizeStartRef.current = null;
    };
    window.addEventListener('pointermove', onPointerMove, { passive: false });
    window.addEventListener('pointerup', onPointerEnd);
    window.addEventListener('pointercancel', onPointerEnd);
    return () => {
      window.removeEventListener('pointermove', onPointerMove);
      window.removeEventListener('pointerup', onPointerEnd);
      window.removeEventListener('pointercancel', onPointerEnd);
    };
  }, [clampPanelHeight, isResizing]);

  useEffect(() => {
    if (!isResizing) {
      localStorage.setItem('flowpilot.executionPanelHeight', String(clampPanelHeight(panelHeight)));
    }
  }, [clampPanelHeight, isResizing, panelHeight]);

  const startResize = (event) => {
    if (event.button !== undefined && event.button !== 0) return;
    event.preventDefault();
    event.stopPropagation();
    const measuredHeight = panelRef.current?.getBoundingClientRect().height ?? panelHeight;
    resizeStartRef.current = { startY: event.clientY, startHeight: measuredHeight };
    event.currentTarget.setPointerCapture?.(event.pointerId);
    setIsResizing(true);
  };

  const handleResizeMove = (event) => {
    if (!resizeStartRef.current) return;
    event.preventDefault();
    event.stopPropagation();
    const deltaY = resizeStartRef.current.startY - event.clientY;
    setPanelHeight(clampPanelHeight(resizeStartRef.current.startHeight + deltaY));
  };

  const endResize = (event) => {
    if (!resizeStartRef.current) return;
    event.stopPropagation();
    if (event.currentTarget.hasPointerCapture?.(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
    setIsResizing(false);
    resizeStartRef.current = null;
  };

  const togglePanelExpand = (event) => {
    event.preventDefault();
    event.stopPropagation();
    const maxHeight = clampPanelHeight(window.innerHeight * 0.8);
    const expandedTarget = clampPanelHeight(window.innerHeight * 0.65);
    const current = panelRef.current?.getBoundingClientRect().height ?? panelHeight;
    if (current < window.innerHeight * 0.45) {
      setPanelHeight(Math.min(maxHeight, expandedTarget));
    } else {
      setPanelHeight(100);
    }
  };

  const handleResizeKeyDown = (event) => {
    if (event.key === 'ArrowUp') {
      event.preventDefault();
      setPanelHeight((current) => clampPanelHeight(current + 32));
    } else if (event.key === 'ArrowDown') {
      event.preventDefault();
      setPanelHeight((current) => clampPanelHeight(current - 32));
    }
  };

  useEffect(() => {
    let active = true;
    Promise.all([request(`/workflows/${workflowId}`), request(`/workflows/${workflowId}/versions`)])
      .then(([workflow, history]) => {
        if (!active) return;
        setName(workflow.name);
        setDescription(workflow.description || '');
        setGraph(workflow.nodes, workflow.edges);
        setVersions(history);
        const leadNode = workflow.nodes.find((node) => node.type === 'llm' && node.data?.task === 'lead_qualification');
        if (leadNode) {
          const sampleLead = workflow.nodes.find((node) => node.type === 'customInput')?.data?.sampleValue || '';
          setLeadInput((current) => current || sampleLead);
        }
        const emailNode = workflow.nodes.find((node) => node.type === 'llm' && node.data?.task === 'email_draft');
        if (emailNode) {
          setEmailCategory(emailNode.data?.category || 'auto');
          setEmailTone(emailNode.data?.tone || 'professional');
          setEmailTemplateIndex(Number(emailNode.data?.templateIndex || 0));
        }
        const monitorNode = workflow.nodes.find((node) => node.type === 'websiteMonitor');
        if (monitorNode) {
          setMonitorUrl(monitorNode.data?.url || 'https://example.com');
          setMonitorApprovedDomains(monitorNode.data?.approvedDomains || '');
          setMonitorRetries(Number(monitorNode.data?.maxRetries ?? 3));
          setMonitorAlertEmail(monitorNode.data?.alertEmail || '');
        }
        if (workflow.nodes.some((node) => node.type === 'invoiceProcessor')) {
          request('/invoices/samples').then(setSampleInvoices).catch(() => {});
        }
        setLoaded(true);
        setSaveState('Saved');
      })
      .catch((error) => {
        if (active) {
          setSaveState('Could not load workflow');
          notify(error.message, 'error');
        }
      });
    return () => {
      active = false;
      window.clearTimeout(saveTimer.current);
    };
  }, [workflowId, setGraph, notify]);

  const save = useCallback(async () => {
    if (!loaded) return null;
    window.clearTimeout(saveTimer.current);
    setSaveState('Saving');
    try {
      const saved = await request(`/workflows/${workflowId}`, {
        method: 'PUT',
        body: JSON.stringify({ name, description, nodes: persistedNodes(nodes), edges: persistedEdges(edges) }),
      });
      setSaveState('Saved');
      onSaved(saved);
      const history = await request(`/workflows/${workflowId}/versions`);
      setVersions(history);
      return saved;
    } catch (error) {
      setSaveState('Save failed');
      notify(error.message, 'error');
      throw error;
    }
  }, [description, edges, loaded, name, nodes, notify, onSaved, workflowId]);

  useEffect(() => {
    if (!loaded) return undefined;
    setSaveState('Unsaved changes');
    window.clearTimeout(saveTimer.current);
    saveTimer.current = window.setTimeout(() => {
      save().catch(() => {});
    }, 900);
    return () => window.clearTimeout(saveTimer.current);
  }, [loaded, name, description, nodes, edges, save]);

  useEffect(() => {
    const onKeyDown = (event) => {
      if (!(event.ctrlKey || event.metaKey) || event.target.matches('input, textarea, select')) return;
      if (event.key.toLowerCase() === 'c') {
        const selectedNodes = nodes.filter((node) => node.selected);
        if (!selectedNodes.length) return;
        event.preventDefault();
        const selectedIds = new Set(selectedNodes.map((node) => node.id));
        clipboard.current = {
          nodes: selectedNodes.map((node) => ({ ...node, data: { ...node.data }, selected: false })),
          edges: edges.filter((edge) => selectedIds.has(edge.source) && selectedIds.has(edge.target)),
        };
      } else if (event.key.toLowerCase() === 'v' && clipboard.current) {
        event.preventDefault();
        const idMap = new Map();
        const copies = clipboard.current.nodes.map((node) => {
          const id = getNodeID(node.type);
          idMap.set(node.id, id);
          return {
            ...node,
            id,
            position: { x: node.position.x + 40, y: node.position.y + 40 },
            data: { ...node.data, id },
            selected: true,
          };
        });
        const remapHandle = (handle, oldId, newId) =>
          handle?.startsWith(`${oldId}-`) ? `${newId}${handle.slice(oldId.length)}` : handle;
        const copiedEdges = clipboard.current.edges.map((edge, index) => ({
          ...edge,
          id: `${idMap.get(edge.source)}-${idMap.get(edge.target)}-${Date.now()}-${index}`,
          source: idMap.get(edge.source),
          target: idMap.get(edge.target),
          sourceHandle: remapHandle(edge.sourceHandle, edge.source, idMap.get(edge.source)),
          targetHandle: remapHandle(edge.targetHandle, edge.target, idMap.get(edge.target)),
        }));
        addGraph(copies, copiedEdges);
      } else if (event.key.toLowerCase() === 'z' && event.shiftKey) {
        event.preventDefault();
        redo();
      } else if (event.key.toLowerCase() === 'z') {
        event.preventDefault();
        undo();
      } else if (event.key.toLowerCase() === 'y') {
        event.preventDefault();
        redo();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [addGraph, edges, getNodeID, nodes, redo, undo]);

  const run = async (overrides = {}) => {
    if (!nodes.length || execution?.status === 'running') return;
    try {
      const nextTemplateIndex = overrides.templateIndex ?? emailTemplateIndex;
      let invoicePayload = null;
      if (isInvoiceProcessor) {
        if (invoiceFile) {
          invoicePayload = await encodePdfFile(invoiceFile);
        } else if (selectedSampleInvoice) {
          invoicePayload = await request(`/invoices/samples/${selectedSampleInvoice}/base64`);
        } else {
          throw new Error('Please upload a PDF invoice or pick a sample invoice to run.');
        }
      }
      const input = isResumeAnalysis
        ? {
          resume: resumeFile ? await encodeResumeFile(resumeFile) : resumeText,
          job_description: jobDescription,
        }
        : isLeadQualification
          ? { lead: leadInput }
          : isEmailDraft
            ? {
              input: emailPrompt,
              category: overrides.category ?? emailCategory,
              tone: overrides.tone ?? emailTone,
              template_index: nextTemplateIndex,
            }
            : isWebsiteMonitor
              ? {
                url: monitorUrl,
                approved_domains: monitorApprovedDomains,
                max_retries: Number(monitorRetries),
                alert_email: monitorAlertEmail,
              }
              : isInvoiceProcessor
                ? { invoice_pdf: invoicePayload }
                : { input: testInput };
      if (overrides.templateIndex != null) {
        setEmailTemplateIndex(overrides.templateIndex);
      }
      await save();
      setExecution({ status: 'queued', nodes: [] });
      const created = await request(`/workflows/${workflowId}/run`, {
        method: 'POST',
        headers: { 'Idempotency-Key': `run-${Date.now()}-${++runSequence.current}` },
        body: JSON.stringify({ input }),
      });
      let current = created;
      for (let attempt = 0; attempt < 40 && ['queued', 'running'].includes(current.status); attempt += 1) {
        setExecution(current);
        await new Promise((resolve) => window.setTimeout(resolve, 400));
        current = await request(`/executions/${created.id}`);
      }
      setExecution(current);
      notify(current.status === 'succeeded' ? 'Workflow completed.' : `Workflow ${current.status}: ${current.error || 'execution timed out'}`, current.status === 'succeeded' ? 'success' : 'error');
    } catch (error) {
      setExecution({ status: 'failed', error: error.message, nodes: [] });
      notify(error.message, 'error');
    }
  };
  const classification = getClassification(execution?.output);
  const resumeAnalysis = Object.values(execution?.output || {}).find((value) => value?.type === 'resume_analysis');
  const leadQualification = extractLeadQualification(execution?.output);
  const emailDraft = extractEmailDraft(execution?.output, execution?.nodes);
  const monitorReport = extractWebsiteMonitor(execution?.output, execution?.nodes);
  const invoiceResult = extractInvoiceResult(execution?.output, execution?.nodes);
  const isResumeAnalysis = nodes.some((node) => node.type === 'llm' && node.data?.task === 'resume_analysis');
  const leadNode = nodes.find((node) => node.type === 'llm' && node.data?.task === 'lead_qualification');
  const isLeadQualification = Boolean(leadNode);
  const emailDraftNode = nodes.find((node) => node.type === 'llm' && node.data?.task === 'email_draft');
  const isEmailDraft = Boolean(emailDraftNode);
  const monitorNode = nodes.find((node) => node.type === 'websiteMonitor');
  const isWebsiteMonitor = Boolean(monitorNode);
  const isInvoiceProcessor = nodes.some((node) => node.type === 'invoiceProcessor');
  const scoringConfig = leadNode?.data?.scoringConfig || DEFAULT_LEAD_CONFIG;
  const aiResults = (execution?.nodes || []).filter((node) => (
    node.output?.provider
    && node.output?.task
    && node.output.task !== 'resume_analysis'
    && node.output.task !== 'lead_qualification'
    && node.output.task !== 'email_draft'
  ));
  const classificationNode = aiResults.find((node) => node.output.task === 'classify_email');

  const updateLeadScoring = (section, key, rawValue) => {
    if (!leadNode) return;
    const numeric = Number(rawValue);
    if (!Number.isFinite(numeric)) return;
    const current = leadNode.data?.scoringConfig || DEFAULT_LEAD_CONFIG;
    updateNodeField(leadNode.id, 'scoringConfig', {
      ...current,
      [section]: {
        ...current[section],
        [key]: numeric,
      },
    });
  };
  const weightSum = Object.values(scoringConfig.weights || {}).reduce((acc, v) => acc + Number(v || 0), 0);

  const exportWorkflow = () => {
    const blob = new Blob([JSON.stringify({ name, description, nodes: persistedNodes(nodes), edges: persistedEdges(edges) }, null, 2)], { type: 'application/json' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = `${name.toLowerCase().replace(/[^a-z0-9]+/g, '-') || 'workflow'}.json`;
    link.click();
    URL.revokeObjectURL(link.href);
  };

  const importWorkflow = async (event) => {
    const file = event.target.files?.[0];
    if (!file) return;
    try {
      const imported = JSON.parse(await file.text());
      if (!Array.isArray(imported.nodes) || !Array.isArray(imported.edges)) {
        throw new Error('Import file must contain nodes and edges arrays.');
      }
      setGraph(imported.nodes, imported.edges);
      if (typeof imported.name === 'string') setName(imported.name);
      if (typeof imported.description === 'string') setDescription(imported.description);
      notify('Workflow imported. Saving changes…', 'success');
    } catch (error) {
      notify(error.message || 'Invalid workflow JSON.', 'error');
    } finally {
      event.target.value = '';
    }
  };

  return (
    <div className={`editor-page ${isResizing ? 'editor-page--resizing' : ''}`}>
      <div className="editor-topbar">
        <button className="button button--quiet" type="button" onClick={onBack}>← Workflows</button>
        <div className="editor-title">
          <input aria-label="Workflow name" value={name} onChange={(event) => setName(event.target.value)} />
          <span className={`save-indicator ${saveState === 'Save failed' ? 'is-error' : ''}`}>{saveState}</span>
        </div>
        <div className="editor-actions">
          <button className="button button--quiet" type="button" onClick={undo} title="Undo (Ctrl+Z)">Undo</button>
          <button className="button button--quiet" type="button" onClick={redo} title="Redo (Ctrl+Y)">Redo</button>
          <label className="button button--quiet import-button">
            Import
            <input aria-label="Import workflow JSON" type="file" accept="application/json,.json" onChange={importWorkflow} />
          </label>
          <button className="button button--quiet" type="button" onClick={exportWorkflow}>Export</button>
          <button className="button button--primary" type="button" onClick={() => save().catch(() => {})}>Save</button>
          <button className="button button--run" type="button" onClick={() => run()} disabled={!loaded || !nodes.length || execution?.status === 'running'}>
            {execution?.status === 'running' ? 'Running…' : '▶ Run workflow'}
          </button>
        </div>
      </div>
      {isResumeAnalysis ? (
        <div className="editor-meta editor-meta--resume">
          <label>
            Resume text or file
            <textarea
              aria-label="Resume text"
              placeholder="Paste resume text, or upload a PDF, DOCX, or TXT file (up to 10 MB)."
              value={resumeText}
              onChange={(event) => {
                setResumeText(event.target.value);
                setResumeFile(null);
                if (resumeFileInput.current) resumeFileInput.current.value = '';
              }}
              rows={3}
            />
            <input
              aria-label="Upload resume file"
              ref={resumeFileInput}
              type="file"
              accept=".pdf,.docx,.txt,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain"
              onChange={(event) => {
                setResumeFile(event.target.files?.[0] || null);
                if (event.target.files?.[0]) setResumeText('');
              }}
            />
            {resumeFile && <span className="resume-dashboard__filename">{resumeFile.name}</span>}
          </label>
          <label>
            Job description
            <textarea
              aria-label="Job description"
              placeholder="Paste the job description to compare its stated skills."
              value={jobDescription}
              onChange={(event) => setJobDescription(event.target.value)}
              rows={3}
            />
          </label>
          <span className="version-count">{versions.length} {versions.length === 1 ? 'version' : 'versions'}</span>
        </div>
      ) : isLeadQualification ? (
        <div className="editor-meta editor-meta--lead">
          <div className="lead-input-row">
            <label>
              <span>Lead inquiry / email / CRM notes <small className="lead-input-hint">· Rule-based BANT engine (not AI-generated)</small></span>
              <textarea
                aria-label="Lead details"
                placeholder="Paste a sales inquiry email, CRM note, or key-value fields (Name, Company, Location, Designation, Company Size, Budget e.g. ₹15 lakh / ₹1.2 Cr, Timeline, Authority, Requirements, Interest)."
                value={leadInput}
                onChange={(event) => setLeadInput(event.target.value)}
                rows={4}
              />
            </label>
            <div className="lead-input-side">
              <button
                className="button button--quiet"
                type="button"
                onClick={() => setShowScoringConfig((v) => !v)}
              >
                {showScoringConfig ? 'Hide scoring config' : 'Configure scoring'}
              </button>
              <span className="version-count">{versions.length} {versions.length === 1 ? 'version' : 'versions'}</span>
            </div>
          </div>
          {showScoringConfig && (
            <div className="lead-config-bar">
              <div className="lead-config-group">
                <strong>BANT weights (sum = <span className={Math.abs(weightSum - 100) < 0.01 ? 'is-ok' : 'is-error'}>{weightSum}</span>/100)</strong>
                <div className="lead-config-fields">
                  {['budget', 'authority', 'need', 'timeline'].map((dim) => (
                    <label key={dim}>
                      {dim}
                      <input
                        type="number"
                        min={0}
                        max={100}
                        value={scoringConfig.weights?.[dim] ?? 25}
                        onChange={(e) => updateLeadScoring('weights', dim, e.target.value)}
                      />
                    </label>
                  ))}
                </div>
              </div>
              <div className="lead-config-group">
                <strong>Classification cutoffs</strong>
                <div className="lead-config-fields">
                  <label>
                    Hot ≥
                    <input
                      type="number"
                      min={1}
                      max={100}
                      value={scoringConfig.classification_thresholds?.hot_min ?? 80}
                      onChange={(e) => updateLeadScoring('classification_thresholds', 'hot_min', e.target.value)}
                    />
                  </label>
                  <label>
                    Warm ≥
                    <input
                      type="number"
                      min={0}
                      max={99}
                      value={scoringConfig.classification_thresholds?.warm_min ?? 50}
                      onChange={(e) => updateLeadScoring('classification_thresholds', 'warm_min', e.target.value)}
                    />
                  </label>
                </div>
              </div>
              <div className="lead-config-group">
                <strong>Budget tiers (₹ INR)</strong>
                <div className="lead-config-fields">
                  <label>
                    High ≥
                    <input
                      type="number"
                      min={1}
                      step={100000}
                      value={scoringConfig.budget_thresholds_inr?.high ?? 2000000}
                      onChange={(e) => updateLeadScoring('budget_thresholds_inr', 'high', e.target.value)}
                    />
                  </label>
                  <label>
                    Mid ≥
                    <input
                      type="number"
                      min={1}
                      step={50000}
                      value={scoringConfig.budget_thresholds_inr?.medium ?? 500000}
                      onChange={(e) => updateLeadScoring('budget_thresholds_inr', 'medium', e.target.value)}
                    />
                  </label>
                  <label>
                    Low ≥
                    <input
                      type="number"
                      min={1}
                      step={25000}
                      value={scoringConfig.budget_thresholds_inr?.low ?? 100000}
                      onChange={(e) => updateLeadScoring('budget_thresholds_inr', 'low', e.target.value)}
                    />
                  </label>
                </div>
              </div>
            </div>
          )}
        </div>
      ) : isEmailDraft ? (
        <div className="editor-meta editor-meta--email">
          <div className="email-input-grid">
            <label className="email-input-prompt">
              <span>Email context &amp; details <small className="email-input-hint">· Jinja2 template engine (no AI API, never auto-sends)</small></span>
              <textarea
                aria-label="Email drafting prompt"
                placeholder="Describe the email you want to draft (e.g., Recipient, Company, Role/Topic, Skills/Points, Timeline, Budget, Links). Leave category on Auto-detect or choose one on the right."
                value={emailPrompt}
                onChange={(event) => setEmailPrompt(event.target.value)}
                rows={4}
              />
            </label>
            <div className="email-input-controls">
              <label>
                Category
                <select
                  aria-label="Email category"
                  value={emailCategory}
                  onChange={(event) => {
                    const next = event.target.value;
                    setEmailCategory(next);
                    setEmailTemplateIndex(0);
                    if (emailDraftNode) updateNodeField(emailDraftNode.id, 'category', next);
                  }}
                >
                  {EMAIL_CATEGORY_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>{opt.label}</option>
                  ))}
                </select>
              </label>
              <label>
                Tone
                <select
                  aria-label="Email tone"
                  value={emailTone}
                  onChange={(event) => {
                    const next = event.target.value;
                    setEmailTone(next);
                    if (emailDraftNode) updateNodeField(emailDraftNode.id, 'tone', next);
                  }}
                >
                  {EMAIL_TONE_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>{opt.label}</option>
                  ))}
                </select>
              </label>
              <span className="version-count">{versions.length} {versions.length === 1 ? 'version' : 'versions'}</span>
            </div>
          </div>
        </div>
      ) : isWebsiteMonitor ? (
        <div className="editor-meta editor-meta--monitor">
          <div className="monitor-input-row">
            <label className="monitor-input-url">
              Public Website URL
              <input
                aria-label="Website URL to monitor"
                placeholder="https://example.com"
                value={monitorUrl}
                onChange={(event) => {
                  setMonitorUrl(event.target.value);
                  if (monitorNode) updateNodeField(monitorNode.id, 'url', event.target.value);
                }}
              />
            </label>
            <label>
              Approved domains (optional)
              <input
                aria-label="Approved domains"
                placeholder="example.com"
                value={monitorApprovedDomains}
                onChange={(event) => {
                  setMonitorApprovedDomains(event.target.value);
                  if (monitorNode) updateNodeField(monitorNode.id, 'approvedDomains', event.target.value);
                }}
              />
            </label>
            <label>
              Retries
              <select
                aria-label="Retry attempts"
                value={String(monitorRetries)}
                onChange={(event) => {
                  const val = Number(event.target.value);
                  setMonitorRetries(val);
                  if (monitorNode) updateNodeField(monitorNode.id, 'maxRetries', val);
                }}
              >
                <option value="0">0 retries</option>
                <option value="1">1 retry</option>
                <option value="2">2 retries</option>
                <option value="3">3 retries</option>
              </select>
            </label>
            <label>
              Alert recipient (draft)
              <input
                aria-label="Alert recipient email"
                type="email"
                placeholder="ops@company.com"
                value={monitorAlertEmail}
                onChange={(event) => {
                  setMonitorAlertEmail(event.target.value);
                  if (monitorNode) updateNodeField(monitorNode.id, 'alertEmail', event.target.value);
                }}
              />
            </label>
          </div>
        </div>
      ) : isInvoiceProcessor ? (
        <div className="editor-meta editor-meta--invoice">
          <div className="invoice-input-row">
            <label className="invoice-upload-label">
              Upload PDF Invoice (max 10 MB)
              <input
                ref={invoiceFileInput}
                aria-label="Upload PDF invoice"
                type="file"
                accept=".pdf,application/pdf"
                onChange={(event) => {
                  const picked = event.target.files?.[0] || null;
                  setInvoiceFile(picked);
                  if (picked) setSelectedSampleInvoice(null);
                }}
              />
            </label>
            <div className="invoice-samples-bar">
              <span>Or test with sample PDF:</span>
              {sampleInvoices.map((sample) => (
                <button
                  key={sample.id}
                  type="button"
                  className={`email-template-chip ${selectedSampleInvoice === sample.id ? 'email-template-chip--active' : ''}`}
                  title={sample.description}
                  onClick={() => {
                    setSelectedSampleInvoice(sample.id);
                    setInvoiceFile(null);
                    if (invoiceFileInput.current) invoiceFileInput.current.value = '';
                  }}
                >
                  {sample.title.replace(/^Sample \d+:\s*/, '')}
                </button>
              ))}
              {selectedSampleInvoice && (
                <a
                  className="text-action"
                  href={`${process.env.REACT_APP_API_URL || 'http://localhost:8000'}/invoices/samples/${selectedSampleInvoice}.pdf`}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  Download PDF
                </a>
              )}
            </div>
          </div>
        </div>
      ) : (
        <div className="editor-meta">
          <input
            aria-label="Workflow description"
            placeholder="Add a short workflow description"
            value={description}
            onChange={(event) => setDescription(event.target.value)}
          />
          <label className="test-input">
            Test input
            <input value={testInput} onChange={(event) => setTestInput(event.target.value)} />
          </label>
          <span className="version-count">{versions.length} {versions.length === 1 ? 'version' : 'versions'}</span>
        </div>
      )}
      <PipelineToolbar />
      <main className={`editor-canvas ${isResizing ? 'editor-canvas--resizing' : ''}`}>
        {loaded ? <PipelineUI /> : <div className="canvas-loading">Loading workflow…</div>}
      </main>
      {execution && (
        <section
          ref={panelRef}
          className={`execution-panel ${isResizing ? 'execution-panel--resizing' : ''}`}
          style={{ height: `${clampPanelHeight(panelHeight)}px` }}
          data-testid="execution-results-panel"
          aria-live="polite"
        >
          <div
            className="execution-panel__resizer"
            role="separator"
            aria-orientation="horizontal"
            aria-label="Resize execution results panel"
            aria-valuemin={100}
            aria-valuemax={Math.floor(window.innerHeight * 0.8)}
            aria-valuenow={clampPanelHeight(panelHeight)}
            tabIndex={0}
            title="Drag up or down to resize (double-click to expand/collapse)"
            onPointerDown={startResize}
            onPointerMove={handleResizeMove}
            onPointerUp={endResize}
            onPointerCancel={endResize}
            onDoubleClick={togglePanelExpand}
            onKeyDown={handleResizeKeyDown}
          >
            <span className="execution-panel__grip" />
          </div>
          <div className="execution-panel__meta">
            <div className="execution-panel__heading">
              <div>
                <strong>Execution results</strong>
                <span className={`status-pill status-pill--${execution.status}`}>{execution.status}</span>
                {execution.id != null && <span className="execution-id-tag">Run #{execution.id}</span>}
              </div>
              <div className="execution-panel__timing">
                {execution.duration_ms != null && (
                  <span className="execution-duration-chip">◷ {execution.duration_ms} ms</span>
                )}
                <span>{(execution.nodes || []).length} {(execution.nodes || []).length === 1 ? 'node' : 'nodes'}</span>
              </div>
            </div>
            {(execution.nodes || []).length > 0 && (
              <div className="execution-nodes" aria-label="Individual node statuses">
                {(execution.nodes || []).map((node) => (
                  <div
                    className={`execution-node execution-node--${node.status}`}
                    key={node.node_id}
                    title={node.error || `${node.node_id}: ${node.status}`}
                  >
                    <strong>{node.node_id}</strong>
                    <span className={`status-pill status-pill--${node.status}`}>{node.status}</span>
                    {node.duration_ms != null && <span>{node.duration_ms} ms</span>}
                    {node.attempts > 1 && <span className="attempt-tag">{node.attempts} attempts</span>}
                    {node.output?.provider === 'rule_based' && <span className="node-mode-tag node-mode-tag--local">Rule-based</span>}
                    {node.output?.provider === 'template_engine' && <span className="node-mode-tag node-mode-tag--template">Template</span>}
                    {node.output?.simulated && <span className="simulated-tag">Simulated</span>}
                  </div>
                ))}
              </div>
            )}
          </div>
          <div className="execution-panel__body">
            {execution.error && <p className="error-text">{execution.error}</p>}
            {classification && (
              <div className="classification-result">
                <div>
                  <span className="classification-result__label">Email classification</span>
                  <strong>{classification.replace(/_/g, ' ')}</strong>
                </div>
                {classificationNode && <AIResultMetadata node={classificationNode} />}
              </div>
            )}
            {resumeAnalysis && <ResumeAnalysisDashboard analysis={resumeAnalysis} />}
            {leadQualification && (
              <LeadQualificationDashboard
                result={leadQualification}
                executionId={execution.id}
                workflowName={name}
                createdAt={execution.created_at}
                notify={notify}
              />
            )}
            {emailDraft && !monitorReport && (
              <EmailDraftCard
                draft={emailDraft}
                regenerating={['queued', 'running'].includes(execution.status)}
                onRegenerate={isEmailDraft ? () => {
                  const count = emailDraft.available_templates?.length || 1;
                  const next = ((emailDraft.template_index ?? 0) + 1) % count;
                  run({ templateIndex: next });
                } : undefined}
                onSelectTemplate={isEmailDraft ? (index) => run({ templateIndex: index }) : undefined}
                notify={notify}
              />
            )}
            {monitorReport && (
              <WebsiteMonitorDashboard
                report={monitorReport}
                workflowId={workflowId}
                notify={notify}
              />
            )}
            {invoiceResult && (
              <InvoiceProcessingDashboard
                invoice={invoiceResult}
                notify={notify}
              />
            )}
            {aiResults.filter((node) => node.output.task !== 'classify_email').map((node) => (
              <article className="ai-output-card" key={node.node_id}>
                <div className="ai-output-card__heading">
                  <strong>{taskLabel(node.output.task)}</strong>
                  <span className={`provider-label provider-label--${node.output.provider}`}>
                    {providerLabel(node.output.provider)}
                  </span>
                </div>
                <p className="ai-output-card__body">{formatAiOutput(node.output.value)}</p>
                <AIResultMetadata node={node} />
              </article>
            ))}
            {execution.output && Object.keys(execution.output).length > 0 && (
              <details className="raw-json-section">
                <summary>View Raw JSON</summary>
                <pre className="execution-raw-json">{JSON.stringify(execution.output, null, 2)}</pre>
              </details>
            )}
          </div>
        </section>
      )}
    </div>
  );
};

function ResumeAnalysisDashboard({ analysis }) {
  return (
    <div className="resume-dashboard">
      <div className="resume-dashboard__heading">
        <div>
          <span className="provider-label provider-label--rule_based">Rule-based · local</span>
          <h2>Resume analysis</h2>
          {analysis.resume_filename && <span className="resume-dashboard__filename">{analysis.resume_filename}</span>}
        </div>
        <button
          className="button button--quiet"
          type="button"
          onClick={() => downloadResumeReport(analysis)}
        >
          Download report
        </button>
      </div>
      <p className="resume-dashboard__notice">{analysis.notice}</p>
      <div className="resume-dashboard__grid">
        <section className="resume-dashboard__card">
          <h3>Job skills detected</h3>
          {analysis.required_skills?.length
            ? <p className="resume-dashboard__skills">{analysis.required_skills.join(' · ')}</p>
            : <p className="resume-dashboard__empty">No catalogued technical skill requirements were detected.</p>}
        </section>
        <section className="resume-dashboard__card">
          <h3>Matched skills and resume evidence</h3>
          {analysis.matched_skills?.length ? (
            <ul className="resume-dashboard__matches">
              {analysis.matched_skills.map((match) => (
                <li key={match.skill}>
                  <strong>{match.skill}</strong>
                  <blockquote>{match.evidence}</blockquote>
                </li>
              ))}
            </ul>
          ) : <p className="resume-dashboard__empty">No job-required skills had explicit resume evidence.</p>}
        </section>
        <section className="resume-dashboard__card">
          <h3>Requirements without resume evidence</h3>
          {analysis.requirements_without_evidence?.length ? (
            <ul>{analysis.requirements_without_evidence.map((skill) => <li key={skill}>{skill}</li>)}</ul>
          ) : <p className="resume-dashboard__empty">Every detected skill requirement had evidence in the resume text.</p>}
        </section>
        <section className="resume-dashboard__card">
          <h3>Technical skills found</h3>
          {analysis.resume_skills?.length
            ? <p className="resume-dashboard__skills">{analysis.resume_skills.join(' · ')}</p>
            : <p className="resume-dashboard__empty">No catalogued technical skills were found.</p>}
        </section>
        {[
          ['Education', analysis.education],
          ['Experience', analysis.experience],
          ['Projects', analysis.projects],
        ].map(([title, items]) => (
          <section className="resume-dashboard__card" key={title}>
            <h3>{title}</h3>
            {items?.length
              ? <ul>{items.map((item, index) => <li key={`${title}-${index}`}>{item}</li>)}</ul>
              : <p className="resume-dashboard__empty">No explicit {title.toLowerCase()} section or details found.</p>}
          </section>
        ))}
        <section className="resume-dashboard__card">
          <h3>Interview preparation for skill gaps</h3>
          {analysis.interview_questions?.length ? (
            <ul>
              {analysis.interview_questions.map(({ skill, question }) => (
                <li key={skill}><strong>{skill}:</strong> {question}</li>
              ))}
            </ul>
          ) : <p className="resume-dashboard__empty">No questions generated because no listed requirements lacked evidence.</p>}
        </section>
      </div>
    </div>
  );
}

function getClassification(output) {
  if (!output) return null;
  const categories = new Set(['billing', 'refund', 'technical_support', 'complaint', 'sales', 'general']);
  for (const value of Object.values(output)) {
    let result = value;
    if (typeof value === 'string') {
      try {
        result = JSON.parse(value);
      } catch {
        continue;
      }
    }
    if (result && categories.has(result.category)) return result.category;
  }
  return null;
}

function AIResultMetadata({ node }) {
  const { output } = node;
  const usage = output.token_usage;
  return (
    <div className="ai-output-card__metadata">
      <span>{providerLabel(output.provider)}</span>
      {output.model && <span>{output.model}</span>}
      {usage && <span>{usage.prompt} input · {usage.completion} output · {usage.total} total tokens</span>}
      {(output.duration_ms ?? node.duration_ms) != null && <span>AI step · {output.duration_ms ?? node.duration_ms} ms</span>}
      {output.simulated && <span className="simulated-tag">Simulated</span>}
    </div>
  );
}

function taskLabel(task) {
  if (task === 'support_reply') return 'Customer support reply';
  return task.replace(/_/g, ' ');
}

function providerLabel(provider) {
  if (provider === 'rule_based') return 'Rule-based';
  if (provider === 'template_engine') return 'Template-generated';
  return provider === 'gemini' ? 'Gemini' : 'Mock mode';
}

function formatAiOutput(value) {
  return typeof value === 'string' ? value : JSON.stringify(value, null, 2);
}

function encodePdfFile(file) {
  if (!file.name.toLowerCase().endsWith('.pdf')) {
    return Promise.reject(new Error('Only PDF invoice files (.pdf) are supported.'));
  }
  return encodeResumeFile(file);
}

function encodeResumeFile(file) {
  const maxFileSize = 10 * 1024 * 1024;
  if (file.size > maxFileSize) {
    return Promise.reject(new Error('Resume files must be 10 MB or smaller.'));
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error('Could not read the selected resume file.'));
    reader.onload = () => {
      if (typeof reader.result !== 'string') {
        reject(new Error('Could not read the selected resume file.'));
        return;
      }
      const separator = reader.result.indexOf(',');
      if (separator < 0) {
        reject(new Error('Could not encode the selected resume file.'));
        return;
      }
      resolve({
        filename: file.name,
        content_base64: reader.result.slice(separator + 1),
      });
    };
    reader.readAsDataURL(file);
  });
}

function downloadResumeReport(analysis) {
  const sections = [
    'FlowPilot Resume Analysis',
    `Method: ${analysis.method}`,
    analysis.resume_filename ? `Resume: ${analysis.resume_filename}` : '',
    '',
    'Matched skills and evidence:',
    ...(analysis.matched_skills || []).map(({ skill, evidence }) => `- ${skill}: ${evidence}`),
    '',
    'Job skills detected:',
    ...(analysis.required_skills || []).map((skill) => `- ${skill}`),
    '',
    'Requirements without resume evidence:',
    ...(analysis.requirements_without_evidence || []).map((skill) => `- ${skill}`),
    '',
    'Technical skills found:',
    ...(analysis.resume_skills || []).map((skill) => `- ${skill}`),
    '',
    ...['Education', 'Experience', 'Projects'].flatMap((title) => [
      `${title}:`,
      ...(analysis[title.toLowerCase()] || []).map((item) => `- ${item}`),
      '',
    ]),
    'Interview preparation questions:',
    ...(analysis.interview_questions || []).map(({ skill, question }) => `- ${skill}: ${question}`),
    '',
    analysis.notice,
  ];
  const blob = new Blob([sections.join('\n')], { type: 'text/plain;charset=utf-8' });
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = 'flowpilot-resume-analysis.txt';
  link.click();
  URL.revokeObjectURL(link.href);
}

function persistedNodes(nodes) {
  return nodes.map(({ id, type, position, data }) => ({ id, type, position, data }));
}

function persistedEdges(edges) {
  return edges.map(({ id, source, target, sourceHandle, targetHandle, type, animated }) => ({
    id,
    source,
    target,
    sourceHandle,
    targetHandle,
    type: type || 'smoothstep',
    animated: animated !== false,
  }));
}
