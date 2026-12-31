import { BaseNode, makeHandleId, NodeInput, NodeLabel } from './BaseNode';
import { useNodeField } from './useNodeField';

export const InvoiceProcessorNode = ({ id, data }) => {
  const [tolerance, setTolerance] = useNodeField(id, data, 'tolerance', 1.0);
  const [checkDuplicates, setCheckDuplicates] = useNodeField(id, data, 'checkDuplicates', true);

  return (
    <BaseNode
      id={id}
      title="Invoice Processor"
      subtitle="PyMuPDF extraction & GST check"
      accent="filter"
      handles={[
        { type: 'target', id: makeHandleId(id, 'invoice_pdf'), side: 'left', style: { top: '50%' } },
        { type: 'source', id: makeHandleId(id, 'value'), side: 'right', style: { top: '50%' } },
      ]}
    >
      <NodeLabel htmlFor={`${id}-tolerance`}>
        Math rounding tolerance (₹)
        <NodeInput
          id={`${id}-tolerance`}
          type="number"
          value={tolerance}
          onChange={(val) => setTolerance(Number(val) >= 0 ? Number(val) : 1)}
        />
      </NodeLabel>
      <label className="vs-node__checkbox" htmlFor={`${id}-dups`}>
        <input
          id={`${id}-dups`}
          type="checkbox"
          checked={Boolean(checkDuplicates)}
          onChange={(event) => setCheckDuplicates(event.target.checked)}
        />
        <span>Detect duplicate vendor + invoice #</span>
      </label>
      <p className="vs-node__hint">
        Extracts real PDF text locally with PyMuPDF, validates totals, and saves records to the database.
      </p>
    </BaseNode>
  );
};
