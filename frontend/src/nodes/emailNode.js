import { BaseNode, NodeLabel, NodeInput, makeHandleId } from './BaseNode';
import { useNodeField } from './useNodeField';

export const EmailNode = ({ id, data }) => {
  const [to, setTo] = useNodeField(id, data, 'to', 'sample@example.test');
  const [subject, setSubject] = useNodeField(id, data, 'subject', 'FlowPilot email draft');
  return (
    <BaseNode
      id={id}
      title="Email draft"
      subtitle="Simulated action"
      accent="email"
      handles={[
        { type: 'target', id: makeHandleId(id, 'body'), side: 'left' },
        { type: 'source', id: makeHandleId(id, 'draft'), side: 'right' },
      ]}
    >
      <NodeLabel htmlFor={`${id}-to`}>
        Recipient
        <NodeInput id={`${id}-to`} value={to} onChange={setTo} />
      </NodeLabel>
      <NodeLabel htmlFor={`${id}-subject`}>
        Subject
        <NodeInput id={`${id}-subject`} value={subject} onChange={setSubject} />
      </NodeLabel>
      <p className="vs-node__hint">Creates a draft only. It never sends email.</p>
    </BaseNode>
  );
};
