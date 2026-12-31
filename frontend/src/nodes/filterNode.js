import { BaseNode, NodeLabel, NodeSelect, makeHandleId } from './BaseNode';
import { useNodeField } from './useNodeField';

export const FilterNode = ({ id, data }) => {
  const [operation, setOperation] = useNodeField(id, data, 'operation', 'trim');

  return (
    <BaseNode
      id={id}
      title="Filter"
      subtitle="Transform data"
      accent="filter"
      handles={[
        { type: 'target', id: makeHandleId(id, 'in'), side: 'left' },
        { type: 'source', id: makeHandleId(id, 'out'), side: 'right' },
      ]}
    >
      <NodeLabel htmlFor={`${id}-operation`}>
        Operation
        <NodeSelect
          id={`${id}-operation`}
          value={operation}
          onChange={setOperation}
          options={[
            { value: 'trim', label: 'Trim whitespace' },
            { value: 'uppercase', label: 'Uppercase' },
            { value: 'lowercase', label: 'Lowercase' },
            { value: 'json_parse', label: 'Parse JSON' },
            { value: 'length', label: 'Text length' },
          ]}
        />
      </NodeLabel>
    </BaseNode>
  );
};
