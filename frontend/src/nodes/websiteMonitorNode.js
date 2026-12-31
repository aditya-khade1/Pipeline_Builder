import { BaseNode, makeHandleId, NodeInput, NodeLabel, NodeSelect } from './BaseNode';
import { useNodeField } from './useNodeField';

export const WebsiteMonitorNode = ({ id, data }) => {
  const [url, setUrl] = useNodeField(id, data, 'url', 'https://example.com');
  const [approvedDomains, setApprovedDomains] = useNodeField(id, data, 'approvedDomains', '');
  const [maxRetries, setMaxRetries] = useNodeField(id, data, 'maxRetries', 3);
  const [timeoutSeconds, setTimeoutSeconds] = useNodeField(id, data, 'timeoutSeconds', 8);

  return (
    <BaseNode
      id={id}
      title="Website Monitor"
      subtitle="Real HTTP uptime & latency"
      accent="api"
      handles={[
        { type: 'target', id: makeHandleId(id, 'url'), side: 'left', style: { top: '50%' } },
        { type: 'source', id: makeHandleId(id, 'value'), side: 'right', style: { top: '35%' } },
        { type: 'source', id: makeHandleId(id, 'is_up'), side: 'right', style: { top: '68%' } },
      ]}
    >
      <NodeLabel htmlFor={`${id}-url`}>
        Website URL
        <NodeInput id={`${id}-url`} value={url} onChange={setUrl} placeholder="https://example.com" />
      </NodeLabel>
      <NodeLabel htmlFor={`${id}-domains`}>
        Approved domains (optional)
        <NodeInput id={`${id}-domains`} value={approvedDomains} onChange={setApprovedDomains} placeholder="example.com, status.io" />
      </NodeLabel>
      <NodeLabel htmlFor={`${id}-retries`}>
        Max retries
        <NodeSelect
          id={`${id}-retries`}
          value={String(maxRetries)}
          onChange={(val) => setMaxRetries(Number(val))}
          options={[
            { value: '0', label: '0 retries' },
            { value: '1', label: '1 retry' },
            { value: '2', label: '2 retries' },
            { value: '3', label: '3 retries' },
          ]}
        />
      </NodeLabel>
      <NodeLabel htmlFor={`${id}-timeout`}>
        Timeout (seconds)
        <NodeInput id={`${id}-timeout`} type="number" value={timeoutSeconds} onChange={(val) => setTimeoutSeconds(Number(val) || 8)} />
      </NodeLabel>
      <p className="vs-node__hint">
        Checks public HTTP/HTTPS targets only (blocks private/local IPs) and logs uptime &amp; incidents.
      </p>
    </BaseNode>
  );
};
