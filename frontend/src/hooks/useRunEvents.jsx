import React, { createContext, useContext, useEffect, useMemo, useReducer, useState } from 'react';
import { createRunSocket } from '../services/runSocket';
import { activeRunOf, initialRunState, latestRunOf, runReducer } from '../utils/runReducer';

const EMPTY = { runs: {}, order: [], activeRun: null, latestRun: null, connected: false };
const RunEventsContext = createContext(EMPTY);

/** Subscribes once to the live run stream and shares the folded state with the whole app. */
export function RunEventsProvider({ children, socketFactory = createRunSocket }) {
  const [state, dispatch] = useReducer(runReducer, initialRunState);
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    const socket = socketFactory({
      onEvent: (event) => dispatch({ type: 'event', event }),
      onOpen: () => setConnected(true),
      onClose: () => setConnected(false),
    });
    return () => socket.close();
  }, [socketFactory]);

  const value = useMemo(() => ({
    runs: state.runs,
    order: state.order,
    activeRun: activeRunOf(state),
    latestRun: latestRunOf(state),
    connected,
  }), [state, connected]);

  return <RunEventsContext.Provider value={value}>{children}</RunEventsContext.Provider>;
}

export const useRunEvents = () => useContext(RunEventsContext);
