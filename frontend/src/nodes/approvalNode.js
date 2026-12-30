import { BaseNode, NodeLabel, NodeInput, makeHandleId } from './BaseNode';
import { useNodeField } from './useNodeField';

export const ApprovalNode = ({ id, data }) => {
  const [message, setMessage] = useNodeField(id, data, 'message', 'Review this action before proceeding');
  return (
    <BaseNode
      id={id}
      title="Human approval"
      subtitle="Manual gate"
      accent="approval"
      handles={[
        { type: 'target', id: makeHandleId(id, 'in'), side: 'left' },
        { type: 'source', id: makeHandleId(id, 'out'), side: 'right' },
      ]}
    >
      <NodeLabel htmlFor={`${id}-message`}>
        Review note
        <NodeInput id={`${id}-message`} value={message} onChange={setMessage} />
      </NodeLabel>
      <p className="vs-node__hint">Demo mode records a simulated approval. No external action is taken.</p>
    </BaseNode>
  );
};
