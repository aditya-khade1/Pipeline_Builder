import { useStore } from './store';

export const DraggableNode = ({ type, label, tone = 'default' }) => {
  const addNode = useStore((state) => state.addNode);
  const getNodeID = useStore((state) => state.getNodeID);

  const addFromKeyboardOrClick = () => {
    const id = getNodeID(type);
    const count = useStore.getState().nodes.length;
    addNode({
      id,
      type,
      position: { x: 80 + (count % 3) * 270, y: 80 + Math.floor(count / 3) * 180 },
      data: { id, nodeType: type },
    });
  };

  const onDragStart = (event) => {
    event.dataTransfer.setData('application/reactflow', JSON.stringify({ nodeType: type }));
    event.dataTransfer.effectAllowed = 'move';
    event.currentTarget.classList.add('dragging');
  };

  const onDragEnd = (event) => {
    event.currentTarget.classList.remove('dragging');
  };

  return (
    <button
      type="button"
      className={`palette-node palette-node--${tone}`}
      aria-label={`Add ${label} node; drag to position it`}
      onClick={addFromKeyboardOrClick}
      onDragStart={onDragStart}
      onDragEnd={onDragEnd}
      draggable="true"
    >
      {label}
    </button>
  );
};
