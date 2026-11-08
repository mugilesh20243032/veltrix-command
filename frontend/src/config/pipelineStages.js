/** The six stages a voice/text request passes through (stageNum matches useVoice's pipelineStage). */
export const PIPELINE_STAGES = [
  { stageNum: 1, name: 'Audio In', detail: '16 kHz streaming capture', activeDesc: 'Capturing your voice…' },
  { stageNum: 2, name: 'Speech to Text', detail: 'Faster-Distil-Whisper, local', activeDesc: 'Transcribing locally…' },
  { stageNum: 3, name: 'Reasoning', detail: 'Orchestrator + LLM', activeDesc: 'Working out intent and routing…' },
  { stageNum: 4, name: 'Specialist Router', detail: 'Direct dispatch', activeDesc: 'Handing over to a specialist…' },
  { stageNum: 5, name: 'Tool Execution', detail: 'Web, memory, hardware, documents', activeDesc: 'Running tools…' },
  { stageNum: 6, name: 'Neural Voice', detail: 'Kokoro-82M, per-agent voice', activeDesc: 'Speaking…' },
];

/** Human label for the voice state shown next to the agent. */
export function voiceStateLabel(voiceState, isAutoListenActive = false) {
  switch (voiceState) {
    case 'speech_detected': return 'HEARING YOU';
    case 'listening': return isAutoListenActive ? 'AUTO LISTEN' : 'LISTENING';
    case 'reasoning': return 'THINKING';
    case 'executing': return 'WORKING';
    case 'speaking': return isAutoListenActive ? 'SPEAKING · BARGE-IN' : 'SPEAKING';
    default: return isAutoListenActive ? 'AUTO LISTEN' : 'READY';
  }
}
