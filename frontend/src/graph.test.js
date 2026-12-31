import { canConnectWithoutCycle } from './graph';

test('rejects self loops and connections that close a cycle', () => {
  const edges = [{ source: 'a', target: 'b' }, { source: 'b', target: 'c' }];
  expect(canConnectWithoutCycle('c', 'a', edges)).toBe(false);
  expect(canConnectWithoutCycle('a', 'a', edges)).toBe(false);
});

test('allows a forward edge and independent branches', () => {
  const edges = [{ source: 'a', target: 'b' }];
  expect(canConnectWithoutCycle('b', 'c', edges)).toBe(true);
  expect(canConnectWithoutCycle('x', 'y', edges)).toBe(true);
});
