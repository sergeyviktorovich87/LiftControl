import {useEffect, useRef} from 'react';
import {createBackNavigation} from './backNavigation';
import {record} from './api';

export const backNavigation = createBackNavigation(window, (action, result) => record('navigation', action, result));

export default function useBackLayer(onBack, canLeave, options) {
  const id = useRef(crypto.randomUUID()), latest = useRef({onBack, canLeave});
  latest.current = {onBack, canLeave};
  useEffect(() => backNavigation.register(id.current, () => latest.current.onBack(), () => latest.current.canLeave?.(), options), []);
  return {back: () => backNavigation.back(), isTop: () => backNavigation.isTop(id.current)};
}
