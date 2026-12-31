import { BaseNode, NodeLabel, NodeInput, NodeSelect, makeHandleId } from './BaseNode';
import { useNodeField } from './useNodeField';

export const InputNode = ({ id, data }) => {
  const [name, setName] = useNodeField(id, data, 'inputName', id.replace('customInput-', 'input_'));
  const [inputType, setInputType] = useNodeField(id, data, 'inputType', 'Text');

  return (
    <BaseNode
      id={id}
      title="Input"
      subtitle="Start of pipeline"
      accent="input"
      handles={[{ type: 'source', id: makeHandleId(id, 'value'), side: 'right' }]}
    >
      <NodeLabel htmlFor={`${id}-name`}>
        Name
        <NodeInput id={`${id}-name`} value={name} onChange={setName} />
      </NodeLabel>
      <NodeLabel htmlFor={`${id}-type`}>
        Type
        <NodeSelect
          id={`${id}-type`}
          value={inputType}
          onChange={setInputType}
          options={[
            { value: 'Text', label: 'Text' },
            { value: 'File', label: 'File' },
          ]}
        />
      </NodeLabel>
    </BaseNode>
  );
};
