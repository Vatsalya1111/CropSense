import React, { useCallback, useEffect, useState } from 'react';
import { Outlet } from 'react-router-dom';
import { Sidebar } from './Sidebar';
import { Header } from './Header';
import { BottomNav } from './BottomNav';
import { farmService } from '../../services';
import { MyFarmPage } from '../../pages/MyFarm/MyFarmPage';
import { HomePage } from '../../pages/Home/HomePage';
import { useI18n } from '../../i18n';

interface MainLayoutProps {
  children?: React.ReactNode;
}

export const MainLayout: React.FC<MainLayoutProps> = ({ children }) => {
  const { t } = useI18n();
  const [profileState, setProfileState] = useState<'loading' | 'home' | 'setup' | 'ready' | 'error'>('loading');
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const loadProfile = useCallback(async () => {
    try {
      const profile = await farmService.getProfile();
      setErrorMessage(null);
      setProfileState(profile.configured ? 'ready' : 'home');
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : null);
      setProfileState('error');
    }
  }, []);

  useEffect(() => {
    let active = true;
    farmService
      .getProfile()
      .then((profile) => {
        if (!active) return;
        setErrorMessage(null);
        setProfileState(profile.configured ? 'ready' : 'home');
      })
      .catch((err) => {
        if (!active) return;
        setErrorMessage(err instanceof Error ? err.message : null);
        setProfileState('error');
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="min-h-screen bg-[#f4efe6] text-[#161922] flex flex-col relative selection:bg-[#2b2f8f] selection:text-white">
      {/* Tactile Paper Grain Overlay */}
      <div className="paper-grain" aria-hidden="true" />

      {/* Desktop Sidebar */}
      {profileState === 'ready' && <Sidebar />}

      {/* Main Content Area */}
      <div className={`flex-1 flex flex-col transition-all duration-200 ${profileState === 'ready' ? 'md:pl-64' : ''}`}>
        {profileState === 'ready' && <Header />}

        <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-7 lg:px-10 py-6 sm:py-8 pb-24 md:pb-12">
          {profileState === 'loading' && (
            <div className="p-16 text-center font-mono font-bold text-sm text-[#585c6d] animate-pulse">
              {t('Loading your farm profile...')}
            </div>
          )}
          {profileState === 'error' && (
            <HomePage
              mode="error"
              errorMessage={errorMessage}
              onStartSetup={() => setProfileState('setup')}
              onRetry={loadProfile}
            />
          )}
          {profileState === 'home' && (
            <HomePage
              mode="setup"
              onStartSetup={() => setProfileState('setup')}
              onRetry={loadProfile}
            />
          )}
          {profileState === 'setup' && (
            <div className="space-y-4">
              <button
                type="button"
                onClick={() => setProfileState('home')}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full border-2 border-[#161922] bg-[#fdfbf7] shadow-[2px_2px_0_#161922] font-mono text-xs font-bold text-[#161922] hover:bg-[#f4efe6] cursor-pointer"
              >
                ← {t('Back to Home')}
              </button>
              <MyFarmPage onSaved={() => setProfileState('ready')} />
            </div>
          )}
          {profileState === 'ready' && (children || <Outlet />)}
        </main>

        {/* Mobile Bottom Navigation */}
        {profileState === 'ready' && <BottomNav />}
      </div>
    </div>
  );
};

export default MainLayout;
