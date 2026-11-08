import React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { ConversationThread, cleanMessageText } from './ConversationThread';
import { Composer } from './Composer';
import { AgentRail } from './AgentRail';
import { CommandCenter } from './CommandCenter';
import { voiceStateLabel } from '../../config/pipelineStages';

const luna = { id: 'uuid-1', agent_key: 'luna', name: 'Luna', role: 'Scientific Research Specialist', department: 'World Intelligence' };

describe('ConversationThread', () => {
  it('shows a welcome with starting points and never invents demo messages', () => {
    const onPrompt = vi.fn();
    const { container } = render(<ConversationThread messages={[]} greeting="Good evening, I'm Maya." agentName="Maya" onPrompt={onPrompt} />);
    expect(screen.getByText("Good evening, I'm Maya.")).toBeInTheDocument();
    expect(container.querySelectorAll('.msg').length).toBe(0);                 // no fake "Analyze my GPU usage…" turns
    fireEvent.click(screen.getByText('Check GPU status').closest('button'));
    expect(onPrompt).toHaveBeenCalledWith('Check GPU status');
  });

  it('hides the welcome once there is a conversation', () => {
    const { container } = render(<ConversationThread messages={[{ role: 'user', text: 'hello' }]} agentName="Maya" />);
    expect(container.querySelector('.thread-empty')).toBeNull();
    expect(screen.getByText('hello')).toBeInTheDocument();
  });

  it('strips the internal [emotion: …] tag from replies', () => {
    expect(cleanMessageText('[emotion: cheerful] Hello there')).toBe('Hello there');
    render(<ConversationThread messages={[{ role: 'assistant', agent: 'luna', text: '[emotion: calm] Done.' }]} agents={[luna]} agentName="Luna" />);
    expect(screen.getByText('Done.')).toBeInTheDocument();
    expect(screen.queryByText(/emotion/i)).toBeNull();
  });

  it('names the speaking agent from the registry and draws its portrait', () => {
    const { container } = render(<ConversationThread messages={[{ role: 'assistant', agent: 'luna', text: 'Hi' }]} agents={[luna]} agentName="Luna" />);
    expect(screen.getByText('LUNA')).toBeInTheDocument();
    expect(container.querySelector('svg.agent-avatar[data-agent="luna"]')).toBeInTheDocument();
  });

  it('renders handoff notices as dividers, not chat bubbles', () => {
    const { container } = render(<ConversationThread messages={[{ role: 'system', text: 'Handoff: Connected to Agent LUNA' }]} agentName="Maya" />);
    expect(container.querySelector('.msg-system')).toHaveTextContent('HANDOFF: CONNECTED TO AGENT LUNA');
    expect(container.querySelector('.msg-bubble')).toBeNull();
  });

  it('ignores the live caption unless the microphone is open', () => {
    const { container } = render(<ConversationThread messages={[]} liveCaption="Some spoken reply text" voiceState="speaking" agentName="Maya" />);
    expect(container.querySelector('.msg-ghost')).toBeNull();
    expect(container.querySelector('.thread-empty')).toBeInTheDocument();      // welcome stays
  });

  it('shows what you are saying while listening, but not the idle placeholder', () => {
    const live = render(<ConversationThread messages={[]} liveCaption="check the gpu temp" voiceState="listening" agentName="Maya" />);
    expect(live.container.querySelector('.msg-ghost')).toHaveTextContent('check the gpu temp');
    live.unmount();
    const idle = render(<ConversationThread messages={[]} liveCaption="VELTRIX Command Console ready for voice instructions." voiceState="listening" agentName="Maya" />);
    expect(idle.container.querySelector('.msg-ghost')).not.toHaveTextContent('VELTRIX');
    expect(idle.container.querySelector('.typing-dots')).toBeInTheDocument();
  });

  it('shows a typing indicator with the current stage while the agent works', () => {
    const { container } = render(<ConversationThread messages={[{ role: 'user', text: 'x' }]} voiceState="reasoning" agentName="Maya" stageText="Working out intent and routing…" />);
    expect(container.querySelector('.msg-agent.msg-ghost .typing-dots')).toBeInTheDocument();
    expect(screen.getByText(/working out intent/i)).toBeInTheDocument();
  });

  it('offers suggested specialists and connects on click', () => {
    const onSelect = vi.fn();
    render(<ConversationThread messages={[{ role: 'user', text: 'x' }]} agents={[luna]} agentName="Maya" recommended={[{ agent_key: 'luna' }]} onSelectSpecialist={onSelect} />);
    fireEvent.click(screen.getByText('CONNECT ▸').closest('button'));
    expect(onSelect).toHaveBeenCalledWith({ agent_key: 'luna' });
  });
});

describe('Composer', () => {
  it('sends trimmed text and clears the field', () => {
    const onSubmit = vi.fn();
    render(<Composer onSubmitText={onSubmit} agentName="Maya" />);
    const input = screen.getByLabelText('Message Maya');
    fireEvent.change(input, { target: { value: '  check gpu  ' } });
    fireEvent.submit(input.closest('form'));
    expect(onSubmit).toHaveBeenCalledWith('check gpu');
    expect(input).toHaveValue('');
  });

  it('does not send empty text, or anything while the agent is busy', () => {
    const onSubmit = vi.fn();
    const { rerender } = render(<Composer onSubmitText={onSubmit} />);
    fireEvent.submit(screen.getByRole('textbox').closest('form'));
    expect(onSubmit).not.toHaveBeenCalled();
    rerender(<Composer onSubmitText={onSubmit} voiceState="reasoning" />);
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'hi' } });
    expect(screen.getByRole('button', { name: /send message/i })).toBeDisabled();
  });

  it('toggles the microphone and reflects the listening state', () => {
    const onToggle = vi.fn();
    const { rerender } = render(<Composer onToggleListening={onToggle} agentName="Maya" />);
    fireEvent.click(screen.getByRole('button', { name: /speak to maya/i }));
    expect(onToggle).toHaveBeenCalledTimes(1);
    rerender(<Composer onToggleListening={onToggle} voiceState="listening" agentName="Maya" />);
    expect(screen.getByRole('button', { name: /stop listening/i })).toHaveAttribute('aria-pressed', 'true');
  });

  it('offers Stop only while the agent is speaking', () => {
    const onStop = vi.fn();
    const { rerender } = render(<Composer onStopSpeaking={onStop} voiceState="idle" />);
    expect(screen.queryByText(/stop/i)).toBeNull();
    rerender(<Composer onStopSpeaking={onStop} voiceState="speaking" />);
    fireEvent.click(screen.getByText(/stop/i));
    expect(onStop).toHaveBeenCalled();
  });
});

describe('AgentRail', () => {
  it('shows the connected agent and a way to browse the others', () => {
    const onOpen = vi.fn();
    render(<AgentRail agent={luna} agentName="Luna" agentCount={38} onOpenAgents={onOpen} />);
    expect(screen.getByText('Luna')).toBeInTheDocument();
    expect(screen.getByText('World Intelligence')).toBeInTheDocument();
    fireEvent.click(screen.getByText(/browse 38 specialists/i));
    expect(onOpen).toHaveBeenCalled();
  });

  it('highlights the current pipeline stage only while something is happening', () => {
    const idle = render(<AgentRail agentName="Maya" pipelineStage={3} voiceState="idle" />);
    expect(idle.container.querySelector('.step.active')).toBeNull();
    idle.unmount();
    const busy = render(<AgentRail agentName="Maya" pipelineStage={3} voiceState="reasoning" />);
    expect(busy.container.querySelector('.step.active .step-name')).toHaveTextContent('Reasoning');
    expect(busy.container.querySelectorAll('.step.done').length).toBe(2);
  });
});

describe('CommandCenter', () => {
  it('greets with the connected agent name from the registry and wires its actions', () => {
    const onReset = vi.fn(); const onStt = vi.fn();
    render(<CommandCenter connectedAgent="luna" agents={[luna]} handleResetSession={onReset} onOpenSttModal={onStt} />);
    expect(screen.getAllByText(/I'm Luna\./i).length).toBeGreaterThan(0);
    fireEvent.click(screen.getByText('NEW SESSION'));
    fireEvent.click(screen.getByText('STT TRACE'));
    expect(onReset).toHaveBeenCalled();
    expect(onStt).toHaveBeenCalled();
  });
});

describe('voiceStateLabel', () => {
  it('maps every voice state to plain language', () => {
    expect(voiceStateLabel('idle')).toBe('READY');
    expect(voiceStateLabel('listening')).toBe('LISTENING');
    expect(voiceStateLabel('reasoning')).toBe('THINKING');
    expect(voiceStateLabel('speaking')).toBe('SPEAKING');
    expect(voiceStateLabel('idle', true)).toBe('AUTO LISTEN');
  });
});
