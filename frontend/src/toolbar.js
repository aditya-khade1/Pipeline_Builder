import { DraggableNode } from './draggableNode';

const items = [
  { type: 'customInput', label: 'Manual trigger', tone: 'input' },
  { type: 'text', label: 'Text input', tone: 'text' },
  { type: 'llm', label: 'AI agent', tone: 'llm' },
  { type: 'api', label: 'HTTP request', tone: 'api' },
  { type: 'websiteMonitor', label: 'Web monitor', tone: 'api' },
  { type: 'invoiceProcessor', label: 'Invoice PDF', tone: 'filter' },
  { type: 'condition', label: 'If / else', tone: 'condition' },
  { type: 'filter', label: 'Transform', tone: 'filter' },
  { type: 'delay', label: 'Delay', tone: 'delay' },
  { type: 'approval', label: 'Approval', tone: 'approval' },
  { type: 'email', label: 'Email draft', tone: 'email' },
  { type: 'customOutput', label: 'Output', tone: 'output' },
];

export const PipelineToolbar = () => {
  return (
    <header className="toolbar">
      <div className="toolbar__brand">
        <span className="toolbar__logo">F</span>
        <div>
          <h1 className="toolbar__title">FlowPilot</h1>
          <p className="toolbar__subtitle">Drag steps onto the canvas</p>
        </div>
      </div>

      <div className="toolbar__nodes">
        {items.map((item) => (
          <DraggableNode key={item.type} type={item.type} label={item.label} tone={item.tone} />
        ))}
      </div>
    </header>
  );
};
