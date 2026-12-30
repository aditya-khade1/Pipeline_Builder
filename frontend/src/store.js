import { create } from 'zustand';
import {
  addEdge,
  applyNodeChanges,
  applyEdgeChanges,
  MarkerType,
} from 'reactflow';

const remember = (state, updates) => ({
  ...updates,
  past: [...state.past, { nodes: state.nodes, edges: state.edges }].slice(-50),
  future: [],
});

export const useStore = create((set, get) => ({
  nodes: [],
  edges: [],
  nodeIDs: {},
  past: [],
  future: [],
  getNodeID: (type) => {
    const newIDs = { ...get().nodeIDs };
    if (newIDs[type] === undefined) {
      newIDs[type] = 0;
    }
    newIDs[type] += 1;
    set({ nodeIDs: newIDs });
    return `${type}-${newIDs[type]}`;
  },
  addNode: (node) => {
    const state = get();
    set(remember(state, { nodes: [...state.nodes, node] }));
  },
  addGraph: (nodes, edges) => {
    const state = get();
    const nodeIDs = { ...state.nodeIDs };
    nodes.forEach((node) => {
      const prefix = `${node.type}-`;
      const number = node.id.startsWith(prefix) ? Number(node.id.slice(prefix.length)) : 0;
      if (Number.isInteger(number) && number > (nodeIDs[node.type] || 0)) nodeIDs[node.type] = number;
    });
    set(remember(state, {
      nodes: [...state.nodes, ...nodes],
      edges: [...state.edges, ...edges],
      nodeIDs,
    }));
  },
  onNodesChange: (changes) => {
    const state = get();
    set(remember(state, { nodes: applyNodeChanges(changes, state.nodes) }));
  },
  onEdgesChange: (changes) => {
    const state = get();
    set(remember(state, { edges: applyEdgeChanges(changes, state.edges) }));
  },
  onConnect: (connection) => {
    const state = get();
    set(remember(state, {
      edges: addEdge(
        {
          ...connection,
          type: 'smoothstep',
          animated: true,
          markerEnd: { type: MarkerType.Arrow, height: 20, width: 20 },
        },
        state.edges
      ),
    }));
  },
  updateNodeField: (nodeId, fieldName, fieldValue) => {
    const state = get();
    set(remember(state, {
      nodes: state.nodes.map((node) => {
        if (node.id !== nodeId) return node;
        return {
          ...node,
          data: { ...node.data, [fieldName]: fieldValue },
        };
      }),
    }));
  },
  setGraph: (nodes, edges) => {
    const nodeIDs = {};
    nodes.forEach((node) => {
      const prefix = `${node.type}-`;
      const number = node.id.startsWith(prefix) ? Number(node.id.slice(prefix.length)) : 0;
      if (Number.isInteger(number) && number > (nodeIDs[node.type] || 0)) nodeIDs[node.type] = number;
    });
    set({ nodes, edges, nodeIDs, past: [], future: [] });
  },
  undo: () => {
    const state = get();
    if (!state.past.length) return;
    const previous = state.past[state.past.length - 1];
    set({
      ...previous,
      past: state.past.slice(0, -1),
      future: [...state.future, { nodes: state.nodes, edges: state.edges }],
    });
  },
  redo: () => {
    const state = get();
    if (!state.future.length) return;
    const next = state.future[state.future.length - 1];
    set({
      ...next,
      past: [...state.past, { nodes: state.nodes, edges: state.edges }].slice(-50),
      future: state.future.slice(0, -1),
    });
  },
}));
