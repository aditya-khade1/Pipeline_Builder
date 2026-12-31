import { BaseNode, NodeLabel, NodeInput, NodeSelect, makeHandleId } from './BaseNode';
import { useNodeField } from './useNodeField';

export const ApiNode = ({ id, data }) => {
  const [url, setUrl] = useNodeField(id, data, 'url', 'https://api.example.com');
  const [method, setMethod] = useNodeField(id, data, 'method', 'GET');

  return (
    <BaseNode
      id={id}
      title="API"
      subtitle="HTTP request"
      accent="api"
      handles={[
        { type: 'target', id: makeHandleId(id, 'body'), side: 'left', style: { top: '40%' } },
        { type: 'target', id: makeHandleId(id, 'headers'), side: 'left', style: { top: '70%' } },
        { type: 'source', id: makeHandleId(id, 'response'), side: 'right' },
      ]}
    >
      <NodeLabel htmlFor={`${id}-method`}>
        Method
        <NodeSelect
          id={`${id}-method`}
          value={method}
          onChange={setMethod}
          options={[
            { value: 'GET', label: 'GET' },
            { value: 'POST', label: 'POST' },
            { value: 'PUT', label: 'PUT' },
          ]}
        />
      </NodeLabel>
      <NodeLabel htmlFor={`${id}-url`}>
        URL
        <NodeInput id={`${id}-url`} value={url} onChange={setUrl} />
      </NodeLabel>
    </BaseNode>
  );
};
