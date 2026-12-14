import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CloudSun,
  Cpu,
  Droplets,
  Languages,
  RefreshCw,
  ShieldCheck,
  Sprout,
} from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { useI18n } from '../../i18n';
import { apiGet } from '../../services/apiClient';

interface HomePageProps {
  mode: 'setup' | 'error';
  errorMessage?: string | null;
  onStartSetup: () => void;
  onRetry: () => void;
}

interface HealthResponse {
  status: string;
  service: string;
  database?: string;
}

export const HomePage: React.FC<HomePageProps> = ({
  mode,
  errorMessage,
  onStartSetup,
  onRetry,
}) => {
  const { settings, updateSettings } = useApp();
  const { t } = useI18n();
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [retrying, setRetrying] = useState(false);

  useEffect(() => {
    let active = true;
    apiGet<HealthResponse>('health')
      .then((res) => {
        if (active) setHealth(res);
      })
      .catch(() => {
        if (active) setHealth(null);
      });
    return () => {
      active = false;
    };
  }, [mode]);

  const handleRetry = async () => {
    setRetrying(true);
    try {
      await onRetry();
    } finally {
      setRetrying(false);
    }
  };

  const features = [
    {
      icon: CloudSun,
      title: 'Hyperlocal Weather',
      description: '5-day field forecast, rainfall risk, and temperature tracking for your exact farm coordinates.',
      accent: 'bg-[#eef4ff]',
    },
    {
      icon: Cpu,
      title: 'Live Soil Sensor',
      description: 'Connect an external ESP32 or Arduino soil moisture probe over HTTP from anywhere.',
      accent: 'bg-[#f0f9db]',
    },
    {
      icon: Droplets,
      title: 'Smart Irrigation',
      description: 'Clear daily watering decisions combining live soil moisture with expected rainfall.',
      accent: 'bg-[#fff5f0]',
    },
    {
      icon: ShieldCheck,
      title: 'Alerts & Advisories',
      description: 'Early warnings for heat stress, heavy rain, and crop protection in English and Hindi.',
      accent: 'bg-[#f4efe6]',
    },
  ];

  return (
    <div className="max-w-5xl mx-auto space-y-8 animate-print-hit py-2 sm:py-6">
      {/* Top Bar */}
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="w-11 h-11 rounded-2xl border-2 border-[#161922] bg-[#b6ff2e] shadow-[3px_3px_0_#161922] flex items-center justify-center text-[#161922]">
            <Sprout size={22} strokeWidth={2.5} />
          </div>
          <div>
            <span className="font-black text-xl tracking-tight text-[#161922] block leading-none">
              {t('CropSense')}
            </span>
            <span className="font-mono text-[11px] font-bold uppercase tracking-wider text-[#585c6d]">
              {t('Farmer Decision Support')}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-3">
          {health && (
            <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border-2 border-[#161922] bg-[#fdfbf7] shadow-[2px_2px_0_#161922] font-mono text-[11px] font-bold uppercase tracking-wider text-[#161922]">
              <span className="h-2 w-2 rounded-full bg-emerald-600 animate-pulse" />
              {t('API Online')} · {health.database || 'db'}
            </span>
          )}
          <button
            type="button"
            onClick={() => updateSettings({ language: settings.language === 'en' ? 'hi' : 'en' })}
            className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full border-2 border-[#161922] bg-[#fdfbf7] shadow-[2px_2px_0_#161922] font-mono text-xs font-bold text-[#161922] hover:bg-[#b6ff2e] transition-colors cursor-pointer"
          >
            <Languages size={14} strokeWidth={2.5} />
            <span>{settings.language === 'en' ? 'हिन्दी' : 'English'}</span>
          </button>
        </div>
      </header>

      {/* Error Banner if API/Profile Failed */}
      {mode === 'error' && (
        <div className="p-5 sm:p-6 rounded-[24px] border-2 border-[#161922] bg-[#fff1e8] shadow-[5px_5px_0_#ff5a36] space-y-3">
          <div className="flex items-start gap-3">
            <AlertTriangle className="text-[#c32a10] shrink-0 mt-0.5" size={22} strokeWidth={2.5} />
            <div className="space-y-1">
              <h2 className="font-black text-lg text-[#161922]">
                {t('Could not connect to CropSense API')}
              </h2>
              <p className="text-sm font-medium text-[#585c6d]">
                {errorMessage || t('Farm profile could not be loaded. Check that the CropSense API is running and refresh.')}
              </p>
              <p className="font-mono text-xs text-[#585c6d]">
                {t('If you just connected Supabase Postgres on Vercel, ensure DATABASE_URL is set and redeploy.')}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-3 pt-1">
            <button
              type="button"
              disabled={retrying}
              onClick={handleRetry}
              className="press-btn press-btn-primary text-xs"
            >
              <RefreshCw size={14} className={retrying ? 'animate-spin' : ''} />
              <span>{t(retrying ? 'Retrying...' : 'Retry Connection')}</span>
            </button>
            <a
              href="/api/health"
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full border-2 border-[#161922] bg-[#fdfbf7] font-mono text-xs font-bold text-[#161922] shadow-[2px_2px_0_#161922] hover:bg-[#f4efe6]"
            >
              <span>{t('Check /api/health')}</span>
            </a>
          </div>
        </div>
      )}

      {/* Hero Section */}
      <section className="p-7 sm:p-10 rounded-[28px] border-2 border-[#161922] bg-[#fdfbf7] shadow-[6px_6px_0_#161922] space-y-6">
        <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full border-2 border-[#161922] bg-[#b6ff2e] font-mono text-xs font-bold uppercase tracking-wider text-[#161922] shadow-[2px_2px_0_#161922]">
          <span>{t('Agrometeorological Advisory')}</span>
        </div>

        <div className="space-y-3 max-w-3xl">
          <h1 className="text-3xl sm:text-5xl font-black text-[#161922] tracking-tight leading-[1.1]">
            {t('Hyperlocal weather, live soil sensing, and daily crop guidance.')}
          </h1>
          <p className="text-base sm:text-lg text-[#585c6d] font-medium leading-relaxed">
            {t('Set up your farm once to get tailored irrigation decisions, crop health scores, weather forecasts, and live ESP32 soil moisture monitoring.')}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-4 pt-2">
          {mode === 'setup' ? (
            <button
              type="button"
              onClick={onStartSetup}
              className="press-btn press-btn-primary text-sm sm:text-base px-6 py-3"
            >
              <span>{t('Set up your farm profile')}</span>
              <ArrowRight size={18} strokeWidth={2.5} />
            </button>
          ) : (
            <button
              type="button"
              onClick={handleRetry}
              disabled={retrying}
              className="press-btn press-btn-primary text-sm sm:text-base px-6 py-3"
            >
              <RefreshCw size={17} className={retrying ? 'animate-spin' : ''} />
              <span>{t(retrying ? 'Retrying...' : 'Retry Connection')}</span>
            </button>
          )}
        </div>
      </section>

      {/* Feature Grid */}
      <section className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        {features.map((feature) => {
          const Icon = feature.icon;
          return (
            <div
              key={feature.title}
              className={`p-5 sm:p-6 rounded-[22px] border-2 border-[#161922] ${feature.accent} shadow-[4px_4px_0_#161922] space-y-2.5`}
            >
              <div className="w-10 h-10 rounded-2xl border-2 border-[#161922] bg-[#fdfbf7] shadow-[2px_2px_0_#161922] flex items-center justify-center text-[#2b2f8f]">
                <Icon size={20} strokeWidth={2.5} />
              </div>
              <h3 className="text-lg font-black text-[#161922]">{t(feature.title)}</h3>
              <p className="text-sm text-[#585c6d] font-medium leading-snug">
                {t(feature.description)}
              </p>
            </div>
          );
        })}
      </section>
    </div>
  );
};

export default HomePage;
