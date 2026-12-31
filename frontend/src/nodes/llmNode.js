import { BaseNode, makeHandleId, NodeLabel, NodeSelect, NodeTextarea } from './BaseNode';
import { useNodeField } from './useNodeField';

export const LLMNode = ({ id, data }) => {
  const [task, setTask] = useNodeField(id, data, 'task', 'generate');
  const [prompt, setPrompt] = useNodeField(id, data, 'prompt', '{{input}}');
  return (
    <BaseNode
      id={id}
      title="LLM"
      subtitle="Language model step"
      accent="llm"
      handles={[
        { type: 'target', id: makeHandleId(id, 'system'), side: 'left', style: { top: '35%' } },
        { type: 'target', id: makeHandleId(id, 'prompt'), side: 'left', style: { top: '65%' } },
        { type: 'source', id: makeHandleId(id, 'response'), side: 'right' },
      ]}
    >
      <NodeLabel htmlFor={`${id}-task`}>
        AI task
        <NodeSelect
          id={`${id}-task`}
          value={task}
          onChange={setTask}
          options={[
            { value: 'generate', label: 'Text generation' },
            { value: 'classify_email', label: 'Email classification' },
            { value: 'support_reply', label: 'Customer support reply' },
            { value: 'resume_analysis', label: 'Resume analysis (rule-based)' },
            { value: 'lead_qualification', label: 'Lead qualification (rule-based)' },
            { value: 'email_draft', label: 'Email drafting (template-based)' },
            { value: 'sentiment', label: 'Sentiment analysis' },
            { value: 'summarize', label: 'Summarization' },
            { value: 'extract', label: 'Information extraction' },
          ]}
        />
      </NodeLabel>
      <NodeLabel htmlFor={`${id}-prompt`}>
        Prompt
        <NodeTextarea id={`${id}-prompt`} value={prompt} onChange={setPrompt} rows={3} />
      </NodeLabel>
      <p className="vs-node__hint">
        {task === 'resume_analysis'
          ? 'Runs locally with explicit skill evidence; no AI provider is called.'
          : task === 'lead_qualification'
            ? 'Runs locally using rule-based BANT scoring; no AI provider is called.'
            : task === 'email_draft'
              ? 'Runs locally with Jinja2 templates; no AI provider is called and no email is sent.'
              : 'Responses show the configured provider and whether they are simulated.'}
      </p>
    </BaseNode>
  );
};
