import React from 'react';
import { Eye, Lock, ShieldAlert, ArrowLeftRight, X } from 'lucide-react';
import { useAppContext } from '../lib/authContext';

export const PreviewBanner: React.FC = () => {
  const { preview, setPreviewMode, switchPreviewPortal, exitPreview, toast } = useAppContext();
  if (!preview) return null;

  const isAuthorized = preview.mode === 'authorized_action';

  const handleToggleMode = () => {
    if (!isAuthorized) {
      if (
        !window.confirm(
          `Enable Authorized Owner Actions inside "${preview.tenantName}"?\n\nMutations will execute under your Owner identity and be recorded in the immutable Audit Log.`
        )
      ) {
        return;
      }
      setPreviewMode('authorized_action');
      toast(`Authorized Owner Actions enabled for ${preview.tenantName}`, 'info');
    } else {
      setPreviewMode('read_only');
      toast('Returned to Read-Only Inspection mode', 'info');
    }
  };

  return (
    <div className="preview-banner" role="region" aria-label="Institutional Preview Mode">
      <div className="preview-banner-left">
        <span className="preview-pill">
          <Eye size={13} />
          <span>Impersonation-Free Preview</span>
        </span>
        <div>
          <strong>{preview.tenantName}</strong>{' '}
          <span style={{ opacity: 0.78, fontFamily: 'var(--font-mono)', fontSize: '12px' }}>
            ({preview.tenantSlug})
          </span>
          <span style={{ marginLeft: 10, opacity: 0.85, fontSize: '12px' }}>
            • {preview.portalType === 'admin' ? 'Campus Admin Console' : 'Student Portal'} •{' '}
            {isAuthorized ? 'Authorized Owner Actions Active' : 'Read-Only Inspection'}
          </span>
        </div>
      </div>

      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        {preview.portalType === 'admin' && (
          <button
            type="button"
            className={`preview-mode-toggle ${isAuthorized ? 'authorized' : ''}`}
            onClick={handleToggleMode}
            title="Toggle between Read-Only inspection and audited Owner administrative actions"
          >
            {isAuthorized ? <ShieldAlert size={13} /> : <Lock size={13} />}
            <span>{isAuthorized ? 'Authorized Mode (Switch to Read-Only)' : 'Read-Only (Unlock Actions)'}</span>
          </button>
        )}

        <button
          type="button"
          className="preview-mode-toggle"
          onClick={() => switchPreviewPortal(preview.portalType === 'admin' ? 'student' : 'admin')}
        >
          <ArrowLeftRight size={13} />
          <span>{preview.portalType === 'admin' ? 'Student View' : 'Admin View'}</span>
        </button>

        <button type="button" className="preview-exit-btn" onClick={exitPreview}>
          <X size={14} />
          <span>Exit Preview</span>
        </button>
      </div>
    </div>
  );
};
