import { describe, expect, it, vi } from 'vitest';
import { act, renderHook } from '@testing-library/react';

vi.mock('../../services/api', () => ({
  api: { converse: vi.fn(), setConnectedAgent: vi.fn(), resetSession: vi.fn(), synthesizeSpeech: vi.fn() },
  API_BASE: '',
}));

describe('who a reply is attributed to', () => {
  it('labels a recommendation as Maya and stays with Maya until the user accepts the specialist', async () => {
    const { api } = await import('../../services/api');
    const { useVoice } = await import('../../hooks/useVoice');
    // Maya answers, but routed_to names the specialist she is only recommending.
    api.converse.mockResolvedValueOnce({
      message: 'Byte is the specialist for GPU, VRAM and CUDA diagnostics. Would you like me to connect you?',
      speaker: 'Maya', speaker_key: 'maya', routed_to: 'byte', tools_ran: [], approvals_required: [], run_id: 'r1',
      recommended_agents: [{ agent_key: 'byte', name: 'Byte' }],
    });
    const { result } = renderHook(() => useVoice({}));
    await act(async () => { await result.current.handleProcessInput('Check GPU status'); });

    const reply = result.current.messages.find((m) => m.role === 'assistant');
    expect(reply.agent).toBe('maya');                                  // not "byte": Byte did not write this
    expect(result.current.connectedAgent).toBe('maya');                // and nobody was connected without saying yes
    expect(result.current.recommendedAgents.map((a) => a.agent_key)).toEqual(['byte']);
  });

  it('attributes a specialist\'s own reply to that specialist', async () => {
    const { api } = await import('../../services/api');
    const { useVoice } = await import('../../hooks/useVoice');
    api.converse.mockReset();
    api.converse.mockResolvedValueOnce({ message: 'VRAM is 97% used.', speaker: 'Byte', speaker_key: 'byte', routed_to: 'byte', tools_ran: [], approvals_required: [], run_id: 'r2' });
    const { result } = renderHook(() => useVoice({}));
    await act(async () => { await result.current.handleProcessInput('How much VRAM is used?'); });
    expect(result.current.messages.find((m) => m.role === 'assistant').agent).toBe('byte');
    expect(result.current.connectedAgent).toBe('byte');
  });
});
