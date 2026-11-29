import { useEffect, useState } from 'react';
import { KidKioskView } from './components/KidKioskView.tsx';
import { ParentPortalView } from './components/ParentPortalView.tsx';
import { PlayerProvider } from './context/PlayerContext.tsx';

function getRoute(): 'kiosk' | 'parent' {
  return window.location.pathname.startsWith('/parent') ? 'parent' : 'kiosk';
}

export default function App() {
  const [route, setRoute] = useState<'kiosk' | 'parent'>(getRoute);

  useEffect(() => {
    const onPopState = () => setRoute(getRoute());
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  const navigate = (next: 'kiosk' | 'parent') => {
    const targetPath = next === 'parent' ? '/parent' : '/';
    if (window.location.pathname !== targetPath) {
      window.history.pushState({}, '', targetPath);
    }
    setRoute(next);
    window.scrollTo({ top: 0 });
  };

  return (
    <PlayerProvider>
      {route === 'parent' ? (
        <ParentPortalView onBackToKiosk={() => navigate('kiosk')} />
      ) : (
        <KidKioskView onNavigateParent={() => navigate('parent')} />
      )}
    </PlayerProvider>
  );
}
