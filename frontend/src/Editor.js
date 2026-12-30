import { useCallback, useEffect, useRef, useState } from 'react';
import { shallow } from 'zustand/shallow';
import { request } from './api';
import { useStore } from './store';
import { PipelineToolbar } from './toolbar';
import { PipelineUI } from './ui';

const selector = (state) => ({
  nodes: state.nodes,
  edges: state.edges,
  setGraph: state.setGraph,
  undo: state.undo,
  redo: state.redo,
  getNodeID: state.getNodeID,
  addGraph: state.addGraph,
});

export const Editor = ({ workflowId, onBack, onSaved, notify }) => {
  const { nodes, edges, setGraph, undo, redo, getNodeID, addGraph } = useStore(selector, shallow);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [loaded, setLoaded] = useState(false);
  const [saveState, setSaveState] = useState('Loading workflow');
  const [testInput, setTestInput] = useState('A sample customer message to classify.');
  const [execution, setExecution] = useState(null);
  const [versions, setVersions] = useState([]);
  const saveTimer = useRef(null);
  const clipboard = useRef(null);
  const runSequence = useRef(0);

  useEffect(() => {
    let active = true;
    Promise.all([request(`/workflows/${workflowId}`), request(`/workflows/${workflowId}/versions`)])
      .then(([workflow, history]) => {
        if (!active) return;
        setName(workflow.name);
        setDescription(workflow.description || '');
        setGraph(workflow.nodes, workflow.edges);
        setVersions(history);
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

  const run = async () => {
    if (!nodes.length || execution?.status === 'running') return;
    try {
      await save();
      setExecution({ status: 'queued', nodes: [] });
      const created = await request(`/workflows/${workflowId}/run`, {
        method: 'POST',
        headers: { 'Idempotency-Key': `run-${Date.now()}-${++runSequence.current}` },
        body: JSON.stringify({ input: { input: testInput } }),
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
    <div className="editor-page">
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
          <button className="button button--run" type="button" onClick={run} disabled={!loaded || !nodes.length || execution?.status === 'running'}>
            {execution?.status === 'running' ? 'Running…' : '▶ Run workflow'}
          </button>
        </div>
      </div>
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
      <PipelineToolbar />
      <main className="editor-canvas">
        {loaded ? <PipelineUI /> : <div className="canvas-loading">Loading workflow…</div>}
      </main>
      {execution && (
        <section className="execution-panel" aria-live="polite">
          <div className="execution-panel__heading">
            <div>
              <strong>Latest run</strong>
              <span className={`status-pill status-pill--${execution.status}`}>{execution.status}</span>
            </div>
            {execution.duration_ms != null && <span>{execution.duration_ms} ms</span>}
          </div>
          {execution.error && <p className="error-text">{execution.error}</p>}
          <div className="execution-nodes">
            {(execution.nodes || []).map((node) => (
              <div className="execution-node" key={node.node_id}>
                <span>{node.node_id}</span>
                <span className={`status-pill status-pill--${node.status}`}>{node.status}</span>
                {node.duration_ms != null && <span>{node.duration_ms} ms</span>}
                {node.output?.simulated && <span className="simulated-tag">Simulated</span>}
              </div>
            ))}
          </div>
          {execution.output && Object.keys(execution.output).length > 0 && (
            <pre className="execution-output">{JSON.stringify(execution.output, null, 2)}</pre>
          )}
        </section>
      )}
    </div>
  );
};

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
