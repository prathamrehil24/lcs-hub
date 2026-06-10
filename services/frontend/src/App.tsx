import { useState, useEffect } from 'react';
import { Header } from './components/layout/Header';
import { Sidebar } from './components/layout/Sidebar';
import { Login } from './pages/Login';
import { UserManagement } from './pages/UserManagement';
import { AuthProvider, useAuth } from './contexts/AuthContext';
import { ModuleProvider, useModule } from './contexts/ModuleContext';
import { CccMetadataModule, type CccRoute } from './modules/ccc-metadata';
import { AltTextPdfModule, type PdfRoute } from './modules/alt-text-pdf';
import { AltTextEpubModule, type EpubRoute } from './modules/alt-text-epub';
import { AltTextPptModule } from './modules/alt-text-ppt';
import { PdfToEpubModule, type PdfToEpubRoute } from './modules/pdf-to-epub';
import { PdfToHtmlModule, type PdfToHtmlRoute } from './modules/pdf-to-html';

type AdminRoute = 'users';
type AppRoute = CccRoute | PdfRoute | EpubRoute | PdfToEpubRoute | PdfToHtmlRoute | AdminRoute;

interface Toast { id: number; msg: string; kind: string; }

export default function App() {
  return (
    <AuthProvider>
      <ModuleProvider>
        <AppInner />
      </ModuleProvider>
    </AuthProvider>
  );
}

function AppInner() {
  const { token } = useAuth();
  if (!token) return <Login />;
  return <AppShell />;
}

function AppShell() {
  const { isAdmin, isSuperAdmin, logout } = useAuth();
  const { activeModule } = useModule();
  const [route, setRoute] = useState<AppRoute>('landing');
  const [sidebarExpanded, setSidebarExpanded] = useState(false);
  const [toasts, setToasts] = useState<Toast[]>([]);

  useEffect(() => {
    if (!isAdmin && route === 'users') setRoute('landing');
  }, [isAdmin, route]);

  useEffect(() => { setRoute('landing'); }, [activeModule]);

  function pushToast(msg: string, kind = '') {
    const id = Date.now() + Math.random();
    setToasts(ts => [...ts, { id, msg, kind }]);
    setTimeout(() => setToasts(ts => ts.filter(t => t.id !== id)), 3200);
  }

  const isAdminRoute = route === 'users';

  return (
    <div className={`lcs-app ${sidebarExpanded ? 'sidebar-expanded' : ''}`}>
      <Header
        onNavigate={r => setRoute(r as AppRoute)}
        onLogout={() => { logout(); pushToast('Signed out', 'success'); }}
      />
      <div className="lcs-body">
        <Sidebar
          expanded={sidebarExpanded}
          onToggle={() => setSidebarExpanded(s => !s)}
          onNavigate={r => setRoute(r as AppRoute)}
          currentRoute={route}
          isAdmin={isAdmin}
          isSuperAdmin={isSuperAdmin}
        />
        <main className="lcs-main">
          {route === 'users' && isAdmin && (
            <UserManagement onBack={() => setRoute('landing')} />
          )}
          {!isAdminRoute && (
            <>
              {activeModule === 'icc_xml' && (
                <CccMetadataModule
                  route={route as CccRoute}
                  onRouteChange={r => setRoute(r)}
                  onToast={pushToast}
                />
              )}
              {activeModule === 'alt_text_pdf' && (
                <AltTextPdfModule
                  route={route as PdfRoute}
                  onRouteChange={r => setRoute(r)}
                  onToast={pushToast}
                />
              )}
              {activeModule === 'alt_text_epub' && (
                <AltTextEpubModule
                  route={route as EpubRoute}
                  onRouteChange={r => setRoute(r)}
                  onToast={pushToast}
                />
              )}
              {activeModule === 'alt_text_ppt'  && <AltTextPptModule />}
              {activeModule === 'pdf_to_epub' && (
                <PdfToEpubModule
                  route={route as PdfToEpubRoute}
                  onRouteChange={r => setRoute(r)}
                  onToast={pushToast}
                />
              )}
              {activeModule === 'pdf_to_html' && (
                <PdfToHtmlModule
                  route={route as PdfToHtmlRoute}
                  onRouteChange={r => setRoute(r)}
                  onToast={pushToast}
                />
              )}
            </>
          )}
        </main>
      </div>
      <div className="toast-stack">
        {toasts.map(t => (
          <div key={t.id} className={`toast ${t.kind}`}>{t.msg}</div>
        ))}
      </div>
    </div>
  );
}

