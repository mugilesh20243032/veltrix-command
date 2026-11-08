import React from 'react';
import { Modal } from '../common';

const KIND_NOTE = {
  destructive: 'This changes or clears something and cannot be undone.',
  write: 'This runs code or writes data on this machine.',
  read: '',
};

/**
 * Asks before a tool that executes code or resets state is allowed to run. Shows exactly what each tool will
 * do (from the backend's own description), and nothing runs unless the user approves.
 */
export function ApprovalModal({ pending, onResolve }) {
  if (!pending) return null;
  const { approvals } = pending;
  return (
    <Modal isOpen onClose={() => onResolve(false)} title="Approval needed" maxWidth="520px">
      <div className="approval" role="alertdialog" aria-label="Approval needed">
        <p className="approval-lead">
          {approvals.length === 1 ? 'An agent wants to run a tool that needs your approval.' : `An agent wants to run ${approvals.length} tools that need your approval.`}
          {' '}It has <b>not</b> run yet.
        </p>
        <ul className="approval-list">
          {approvals.map((a) => (
            <li key={a.tool} className={`approval-item kind-${a.kind}`} data-testid={`approval-${a.tool}`}>
              <div className="approval-head">
                <b>{a.label}</b>
                <span className={`tool-kind kind-${a.kind}`}>{String(a.kind).toUpperCase()}</span>
              </div>
              <p>{a.prompt}</p>
              {a.preview && <code className="approval-preview">{a.preview}</code>}
              {KIND_NOTE[a.kind] && <em className="approval-warn">{KIND_NOTE[a.kind]}</em>}
            </li>
          ))}
        </ul>
        <div className="approval-actions">
          <button type="button" className="btn-secondary" onClick={() => onResolve(false)}>Deny</button>
          <button type="button" className="btn-primary" onClick={() => onResolve(true)} autoFocus>
            {approvals.length === 1 ? 'Approve and run' : 'Approve all and run'}
          </button>
        </div>
      </div>
    </Modal>
  );
}
