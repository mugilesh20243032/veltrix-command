import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { api } from '../services/api';
import { setCatalog } from '../services/catalogStore';
import { FALLBACK_PROFILE, normalizeProfile } from '../config/agentProfiles';
import { fallbackDepartmentColor } from '../config/departments';

const fallbackValue = {
  loaded: false, error: null, agents: [], departments: [], tools: [],
  profileFor: () => FALLBACK_PROFILE,
  departmentColor: (_name, index = 0) => fallbackDepartmentColor(index),
  toolLabel: (name) => name,
};

const CatalogContext = createContext(fallbackValue);

/**
 * Loads agents, departments and tools once from the backend (the single source of truth) and shares them.
 * `initial` lets tests supply a catalog without a network call.
 */
export function CatalogProvider({ children, initial = null, fetcher = () => api.getCatalog() }) {
  const [catalog, setLocal] = useState(initial);
  const [error, setError] = useState(null);

  useEffect(() => { setCatalog(initial); }, [initial]);

  useEffect(() => {
    if (initial) return undefined;
    let cancelled = false;
    let timer = null;
    let attempt = 0;
    const load = async () => {
      try {
        const data = await fetcher();
        if (cancelled) return;
        setCatalog(data);
        setLocal(data);
        setError(null);
      } catch (err) {
        if (cancelled) return;
        setError(err);
        attempt += 1;
        if (attempt < 5) timer = setTimeout(load, 2000 * attempt);
      }
    };
    load();
    return () => { cancelled = true; if (timer) clearTimeout(timer); };
  }, [initial, fetcher]);

  const byKey = useMemo(() => {
    const map = {};
    (catalog?.agents || []).forEach((a) => { map[a.key] = a; });
    return map;
  }, [catalog]);
  const toolByName = useMemo(() => {
    const map = {};
    (catalog?.tools || []).forEach((t) => { map[t.name] = t; });
    return map;
  }, [catalog]);

  const profileFor = useCallback(
    (key) => normalizeProfile(byKey[String(key || '').toLowerCase()]?.presentation?.avatar),
    [byKey],
  );
  const departmentColor = useCallback((name, index = 0) => {
    const found = (catalog?.departments || []).find((d) => d.name === name);
    return found ? found.color : fallbackDepartmentColor(index);
  }, [catalog]);
  const toolLabel = useCallback((name) => toolByName[name]?.label || name, [toolByName]);

  const value = useMemo(() => ({
    loaded: Boolean(catalog), error,
    agents: catalog?.agents || [], departments: catalog?.departments || [], tools: catalog?.tools || [],
    profileFor, departmentColor, toolLabel,
  }), [catalog, error, profileFor, departmentColor, toolLabel]);

  return <CatalogContext.Provider value={value}>{children}</CatalogContext.Provider>;
}

export const useCatalog = () => useContext(CatalogContext);
