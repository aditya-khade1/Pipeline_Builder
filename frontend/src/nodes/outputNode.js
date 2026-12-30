import { BaseNode, NodeLabel, NodeInput, NodeSelect, makeHandleId } from './BaseNode';
import { useNodeField } from './useNodeField';

export const OutputNode = ({ id, data }) => {
  const [name, setName] = useNodeField(id, data, 'outputName', id.replace('customOutput-', 'output_'));
  const [outputType, setOutputType] = useNodeField(id, data, 'outputType', 'Text');

  return (
    <BaseNode
      id={id}
      title="Output"
      subtitle="End of pipeline"
      accent="output"
      handles={[{ type: 'target', id: makeHandleId(id, 'value'), side: 'left' }]}
    >
      <NodeLabel htmlFor={`${id}-name`}>
        Name
        <NodeInput id={`${id}-name`} value={name} onChange={setName} />
      </NodeLabel>
      <NodeLabel htmlFor={`${id}-type`}>
        Type
        <NodeSelect
          id={`${id}-type`}
          value={outputType}
          onChange={setOutputType}
          options={[
            { value: 'Text', label: 'Text' },
            { value: 'Image', label: 'Image' },
          ]}
        />
      </NodeLabel>
    </BaseNode>
  );
};
