import { useCallback } from 'react';
import { useStore } from '../store';

export const useNodeField = (id, data, field, defaultValue) => {
  const updateNodeField = useStore((state) => state.updateNodeField);
  const value = data?.[field] ?? defaultValue;
  const onChange = useCallback(
    (eventOrValue) => {
      const nextValue = eventOrValue?.target ? eventOrValue.target.value : eventOrValue;
      updateNodeField(id, field, nextValue);
    },
    [field, id, updateNodeField]
  );
  return [value, onChange];
};
