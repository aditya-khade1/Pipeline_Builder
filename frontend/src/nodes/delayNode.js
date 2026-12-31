import { BaseNode, NodeLabel, NodeInput, makeHandleId } from './BaseNode';
import { useNodeField } from './useNodeField';

export const DelayNode = ({ id, data }) => {
  const [seconds, setSeconds] = useNodeField(id, data, 'seconds', '2');

  return (
    <BaseNode
      id={id}
      title="Delay"
      subtitle="Pause execution"
      accent="delay"
      handles={[
        { type: 'target', id: makeHandleId(id, 'in'), side: 'left' },
        { type: 'source', id: makeHandleId(id, 'out'), side: 'right' },
      ]}
    >
      <NodeLabel htmlFor={`${id}-seconds`}>
        Seconds
        <NodeInput
          id={`${id}-seconds`}
          type="number"
          value={seconds}
          onChange={setSeconds}
        />
      </NodeLabel>
    </BaseNode>
  );
};
