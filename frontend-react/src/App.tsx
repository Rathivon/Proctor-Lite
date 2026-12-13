import React, { Suspense, lazy } from 'react';
import { PreviewBanner } from './components/PreviewBanner';
import { AppProvider, useAppContext } from './lib/authContext';

const OwnerConsole = lazy(() => import('./pages/OwnerConsole').then(m => ({ default: m.OwnerConsole })));
const AdminConsole = lazy(() => import('./pages/AdminConsole').then(m => ({ default: m.AdminConsole })));
const StudentPortal = lazy(() => import('./pages/StudentPortal').then(m => ({ default: m.StudentPortal })));
const StudentDashboard = lazy(() => import('./pages/StudentDashboard').then(m => ({ default: m.StudentDashboard })));
const ExamRoom = lazy(() => import('./pages/ExamRoom').then(m => ({ default: m.ExamRoom })));

const LoadingScreen: React.FC = () => (
  <div style={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center', background: 'var(--bg-primary)', color: 'var(--text-secondary)', fontSize: 14 }}>
    Loading ProctorLite workspace...
  </div>
);

const PortalRouter: React.FC = () => {
  const { portal, preview } = useAppContext();

  if (preview) {
    return (
      <div className="has-preview">
        <Suspense fallback={<LoadingScreen />}>
          <PreviewBanner />
          {preview.portalType === 'admin' ? <AdminConsole /> : <StudentPortal />}
        </Suspense>
      </div>
    );
  }

  return (
    <Suspense fallback={<LoadingScreen />}>
      {portal === 'owner' ? (
        <OwnerConsole />
      ) : portal === 'admin' ? (
        <AdminConsole />
      ) : portal === 'student_dashboard' ? (
        <StudentDashboard />
      ) : portal === 'exam' ? (
        <ExamRoom />
      ) : (
        <StudentPortal />
      )}
    </Suspense>
  );
};

export const App: React.FC = () => (
  <AppProvider>
    <PortalRouter />
  </AppProvider>
);

export default App;
