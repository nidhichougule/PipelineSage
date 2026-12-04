import React from 'react';

export default function StatusNotice({ variant = 'info', title, message, actionLabel, onAction }) {
  return (
    <div className={`notice-banner ${variant}`} role="status">
      <div>
        {title && (
          <div style={{ fontWeight: 600, color: 'var(--text-primary)', marginBottom: '4px' }}>
            {title}
          </div>
        )}
        <div style={{ color: 'var(--text-secondary)' }}>{message}</div>
      </div>
      {actionLabel && onAction && (
        <button className="btn-action" onClick={onAction} style={{ flexShrink: 0 }}>
          {actionLabel}
        </button>
      )}
    </div>
  );
}
