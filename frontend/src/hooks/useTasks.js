import { useState, useEffect, useCallback, useMemo } from 'react';
import { api } from '../services/api';

export function useTasks() {
  const [tasks, setTasks] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [filterStatus, setFilterStatus] = useState('ALL');

  const refreshTasks = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const data = await api.getTasks();
      if (Array.isArray(data)) {
        setTasks(data);
      }
    } catch (err) {
      console.error('[useTasks] Error fetching tasks:', err);
      setError(err.message || 'Failed to load tasks');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshTasks();
  }, [refreshTasks]);

  const createTask = useCallback(async (title, assignedTo = 'maya') => {
    try {
      await api.createTask(title, assignedTo);
      await refreshTasks();
      return true;
    } catch (err) {
      console.error('[useTasks] Create task error:', err);
      throw err;
    }
  }, [refreshTasks]);

  const deleteTask = useCallback(async (taskId) => {
    try {
      await api.deleteTask(taskId);
      await refreshTasks();
    } catch (err) {
      console.error('[useTasks] Delete task error:', err);
      throw err;
    }
  }, [refreshTasks]);

  const clearAllTasks = useCallback(async () => {
    try {
      await api.clearTasks();
      await refreshTasks();
    } catch (err) {
      console.error('[useTasks] Clear tasks error:', err);
      throw err;
    }
  }, [refreshTasks]);

  const filteredTasks = useMemo(() => {
    return tasks.filter(t => {
      if (filterStatus === 'ALL') return true;
      return t.status && t.status.toLowerCase() === filterStatus.toLowerCase();
    });
  }, [tasks, filterStatus]);

  return {
    tasks,
    filteredTasks,
    loading,
    error,
    filterStatus,
    setFilterStatus,
    createTask,
    deleteTask,
    clearAllTasks,
    refreshTasks
  };
}
