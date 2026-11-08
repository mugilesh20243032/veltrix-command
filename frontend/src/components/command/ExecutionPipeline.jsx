import React, { useState } from 'react';

const PIPELINE_STAGES = [
  { 
    idx: '01', 
    name: 'Audio In', 
    detail: '16kHz Streaming Capture', 
    stageNum: 1,
    activeDesc: 'Capturing user acoustic stream...',
    readyDesc: 'Acoustic Buffer Standby'
  },
  { 
    idx: '02', 
    name: 'Whisper STT', 
    detail: 'Faster-Distil-Whisper Medium / Local', 
    stageNum: 2,
    activeDesc: 'Transcribing local acoustic tokens...',
    readyDesc: 'Acoustic Model Ready'
  },
  { 
    idx: '03', 
    name: 'Reasoning', 
    detail: 'Orchestration Engine / LLM', 
    stageNum: 3,
    activeDesc: 'Evaluating intent & routing graph...',
    readyDesc: 'Orchestrator Idle'
  },
  { 
    idx: '04', 
    name: 'Specialist Router', 
    detail: 'Direct Neural Dispatch', 
    stageNum: 4,
    activeDesc: 'Dispatching specialist agent...',
    readyDesc: 'Router Standby'
  },
  { 
    idx: '05', 
    name: 'Tool Execution', 
    detail: 'VRAM, Web, Terminal, Vector DB', 
    stageNum: 5,
    activeDesc: 'Invoking local system tools...',
    readyDesc: 'Hardware Guards Active'
  },
  { 
    idx: '06', 
    name: 'Neural Voice', 
    detail: 'Kokoro-82M · per-agent voice', 
    stageNum: 6,
    activeDesc: 'Streaming synchronized speech...',
    readyDesc: 'TTS Engine Ready'
  }
];

export function ExecutionPipeline({ pipelineStage = 1, voiceState = 'idle' }) {
  const [isCollapsed, setIsCollapsed] = useState(false);

  const getStageStatus = (stageNum) => {
    if (pipelineStage === stageNum) return 'active';
    if (pipelineStage > stageNum) return 'completed';
    return 'pending';
  };

  return (
    <div className="vertical-pipeline-card">
      {/* Header matching reference image */}
      <div 
        className="vertical-pipeline-header"
        onClick={() => setIsCollapsed(!isCollapsed)}
        style={{ cursor: 'pointer' }}
      >
        <div className="pipeline-title-group">
          <div className="pipeline-header-title-row">
            <span className="pipeline-header-title">Execution Pipeline</span>
            <span className="live-pipeline-flowing-pill">
              <span className="flowing-dot" />
              FLOWING
            </span>
          </div>
          <span className="pipeline-header-sub">Live processing pipeline</span>
        </div>

        <button 
          type="button"
          className="pipeline-collapse-toggle"
          title={isCollapsed ? 'Expand pipeline' : 'Collapse pipeline'}
        >
          <svg 
            width="14" 
            height="14" 
            viewBox="0 0 24 24" 
            fill="none" 
            stroke="currentColor" 
            strokeWidth="2.5" 
            strokeLinecap="round" 
            strokeLinejoin="round"
            style={{ transform: isCollapsed ? 'rotate(180deg)' : 'rotate(0deg)', transition: 'transform 0.2s ease' }}
          >
            <polyline points="18 15 12 9 6 15" />
          </svg>
        </button>
      </div>

      {/* 6 Sequential Stages */}
      {!isCollapsed && (
        <div className="vertical-timeline-container">
          {PIPELINE_STAGES.map((stage, i) => {
            const status = getStageStatus(stage.stageNum);
            const isLast = i === PIPELINE_STAGES.length - 1;
            const isCurrentActive = status === 'active';
            const isConnectingActive = pipelineStage >= stage.stageNum;

            return (
              <div key={stage.idx} className={`timeline-step-row ${status}`}>
                <div className="timeline-node-column">
                  <div className={`timeline-node-circle ${status}`}>
                    {status === 'completed' ? '✓' : stage.idx}
                  </div>
                  {!isLast && (
                    <div className={`timeline-connector-track ${isConnectingActive ? 'active-flow' : ''}`}>
                      {isCurrentActive && <div className="data-flow-particle" />}
                    </div>
                  )}
                </div>

                <div className="timeline-content-card">
                  <div className="timeline-step-top">
                    <span className="timeline-step-name">{stage.name}</span>
                    
                    {/* Active Waveform Graphic if currently active */}
                    {isCurrentActive && (
                      <div className="stage-mini-waveform">
                        <span className="smw-bar s1" />
                        <span className="smw-bar s2" />
                        <span className="smw-bar s3" />
                        <span className="smw-bar s4" />
                        <span className="smw-bar s5" />
                      </div>
                    )}

                    <span className={`timeline-step-badge ${status}`}>
                      {status.toUpperCase()}
                    </span>
                  </div>
                  
                  <div className="timeline-step-detail">
                    {isCurrentActive ? stage.activeDesc : stage.detail}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
