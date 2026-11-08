import { useState, useEffect, useCallback, useMemo } from 'react';
import { api } from '../services/api';
import { agentKey } from '../utils/agentKey';

export function useAgents() {
  const [agents, setAgents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [selectedDept, setSelectedDept] = useState('ALL');
  const [searchQuery, setSearchQuery] = useState('');
  const [inspectedAgent, setInspectedAgent] = useState(null);

  const refreshAgents = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const data = await api.getAgents();
      if (Array.isArray(data)) {
        setAgents(data);
      }
    } catch (err) {
      console.error('[useAgents] Failed to load agents:', err);
      setError(err.message || 'Failed to load agents');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshAgents();
  }, [refreshAgents]);

  const filteredAgents = useMemo(() => {
    return agents.filter(a => {
      const matchesDept = selectedDept === 'ALL' || (a.department && a.department.toLowerCase().includes(selectedDept.toLowerCase()));
      const matchesQuery = !searchQuery || 
        (a.name && a.name.toLowerCase().includes(searchQuery.toLowerCase())) ||
        (agentKey(a).includes(searchQuery.toLowerCase())) ||
        (a.role && a.role.toLowerCase().includes(searchQuery.toLowerCase())) ||
        (a.capabilities && a.capabilities.some(c => c.toLowerCase().includes(searchQuery.toLowerCase())));
      return matchesDept && matchesQuery;
    });
  }, [agents, selectedDept, searchQuery]);

  return {
    agents,
    filteredAgents,
    loading,
    error,
    selectedDept,
    setSelectedDept,
    searchQuery,
    setSearchQuery,
    inspectedAgent,
    setInspectedAgent,
    refreshAgents
  };
}
