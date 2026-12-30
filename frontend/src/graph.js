export const canConnectWithoutCycle = (source, target, edges) => {
  if (!source || !target || source === target) return false;
  const outgoing = new Map();
  edges.forEach((edge) => {
    if (!outgoing.has(edge.source)) outgoing.set(edge.source, []);
    outgoing.get(edge.source).push(edge.target);
  });
  const visited = new Set();
  const stack = [target];
  while (stack.length) {
    const current = stack.pop();
    if (current === source) return false;
    if (visited.has(current)) continue;
    visited.add(current);
    stack.push(...(outgoing.get(current) || []));
  }
  return true;
};
