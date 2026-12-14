import React, { FormEvent, useCallback, useEffect, useState } from 'react';
import {
  Activity,
  Check,
  CheckCircle2,
  Clock,
  Copy,
  Cpu,
  Droplets,
  HelpCircle,
  Radio,
  Sliders,
} from 'lucide-react';
import { DataSourceNotice } from '../../components/common/DataSourceNotice';
import { useI18n } from '../../i18n';
import { irrigationService } from '../../services';
import {
  IrrigationRecommendation,
  SoilSensorReading,
  SoilSensorStatus,
} from '../../types';
import { SoilMoistureBar } from '../../components/common/SoilMoistureBar';
import { Card } from '../../components/common/Card';

export const IrrigationPage: React.FC = () => {
  const { t } = useI18n();
  const [data, setData] = useState<IrrigationRecommendation | null>(null);
  const [sensorStatus, setSensorStatus] = useState<SoilSensorStatus | null>(null);
  const [history, setHistory] = useState<SoilSensorReading[]>([]);
  const [error, setError] = useState<string | null>(null);

  const [dryVoltage, setDryVoltage] = useState('3.0');
  const [wetVoltage, setWetVoltage] = useState('1.0');
  const [calibrationSource, setCalibrationSource] = useState<string | null>(null);
  const [calibrationMessage, setCalibrationMessage] = useState<string | null>(null);
  const [calibrationError, setCalibrationError] = useState<string | null>(null);
  const [savingCalibration, setSavingCalibration] = useState(false);

  const [apiKeyInput, setApiKeyInput] = useState('');
  const [testingSensor, setTestingSensor] = useState(false);
  const [testMessage, setTestMessage] = useState<string | null>(null);
  const [copiedEndpoint, setCopiedEndpoint] = useState(false);

  const endpointUrl =
    typeof window !== 'undefined'
      ? `${window.location.origin}/api/sensors/soil-moisture`
      : '/api/sensors/soil-moisture';

  const refreshSensorExtras = useCallback(async () => {
    try {
      const [status, hist] = await Promise.all([
        irrigationService.getSensorStatus(),
        irrigationService.getSensorHistory(6),
      ]);
      setSensorStatus(status);
      setHistory(hist.readings);
    } catch {
      // Non-fatal: irrigation recommendation still works independently
    }
  }, []);

  useEffect(() => {
    let active = true;
    irrigationService
      .getSensorCalibration()
      .then((res) => {
        if (!active || !res.calibration) return;
        setDryVoltage(String(res.calibration.dryVoltage));
        setWetVoltage(String(res.calibration.wetVoltage));
        setCalibrationSource(res.calibration.source ?? null);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    const refresh = () => {
      irrigationService
        .getIrrigationRecommendation()
        .then((next) => {
          if (active) {
            setData(next);
            setError(null);
          }
        })
        .catch(() => {
          if (active) {
            setError((prev) =>
              prev ?? 'Irrigation recommendations are unavailable. Start the CropSense API and try again.',
            );
          }
        });
      void refreshSensorExtras();
    };
    refresh();
    const interval = window.setInterval(refresh, 5000);
    return () => {
      active = false;
      window.clearInterval(interval);
    };
  }, [t, refreshSensorExtras]);

  const handleCopyEndpoint = () => {
    if (typeof navigator !== 'undefined' && navigator.clipboard) {
      void navigator.clipboard.writeText(endpointUrl);
      setCopiedEndpoint(true);
      window.setTimeout(() => setCopiedEndpoint(false), 2000);
    }
  };

  const handleSaveCalibration = async (event: FormEvent) => {
    event.preventDefault();
    setCalibrationError(null);
    setCalibrationMessage(null);
    const dry = Number(dryVoltage);
    const wet = Number(wetVoltage);
    if (!Number.isFinite(dry) || !Number.isFinite(wet) || dry < 0 || wet < 0 || dry > 10 || wet > 10) {
      setCalibrationError(t('Enter valid voltages between 0 and 10 V.'));
      return;
    }
    if (dry === wet) {
      setCalibrationError(t('Dry voltage and wet voltage must be different.'));
      return;
    }
    setSavingCalibration(true);
    try {
      const res = await irrigationService.updateSensorCalibration({
        deviceId: sensorStatus?.reading?.deviceId || 'soil-sensor-1',
        dryVoltage: dry,
        wetVoltage: wet,
      });
      setCalibrationSource(res.calibration?.source ?? 'database');
      setCalibrationMessage(t('Sensor calibration saved.'));
      await refreshSensorExtras();
    } catch (err) {
      setCalibrationError(err instanceof Error ? err.message : t('Could not save calibration.'));
    } finally {
      setSavingCalibration(false);
    }
  };

  const handleSendTestReading = async () => {
    setTestingSensor(true);
    setTestMessage(null);
    try {
      await irrigationService.sendTestSensorReading(
        {
          deviceId: 'web-test-node',
          rawAdc: 2150,
          voltage: 1.75,
          moisturePercent: 44,
        },
        apiKeyInput.trim() || undefined,
      );
      const next = await irrigationService.getIrrigationRecommendation();
      setData(next);
      await refreshSensorExtras();
      setTestMessage(t('Test sensor reading received and detected.'));
    } catch (err) {
      setTestMessage(err instanceof Error ? err.message : t('Failed to send test reading.'));
    } finally {
      setTestingSensor(false);
    }
  };

  if (error) {
    return (
      <div className="p-16 text-center">
        <div className="inline-block p-6 rounded-2xl border-2 border-[#161922] bg-[#fff1e8] text-[#c32a10] shadow-[4px_4px_0_#161922] font-mono text-sm font-bold">
          {t(error)}
        </div>
      </div>
    );
  }

  if (!data) {
    return (
      <div className="p-16 text-center">
        <div className="inline-block p-4 rounded-full border-2 border-[#161922] bg-[#fdfbf7] shadow-[3px_3px_0_#161922] font-mono text-sm font-bold animate-pulse">
          {t('Checking soil water levels...')}
        </div>
      </div>
    );
  }

  const waterNeeded = data.irrigationStatus === 'Irrigate immediately';
  const liveReading = sensorStatus?.reading ?? data.sensorReading;

  return (
    <div className="space-y-7 max-w-5xl mx-auto animate-print-hit">
      <div className="page-heading">
        <div className="flex items-center gap-2 font-mono text-xs font-bold text-[#2b2f8f] uppercase tracking-wider mb-1">
          <Droplets size={14} strokeWidth={2.5} />
          <span>{t('Irrigation Decision')}</span>
        </div>
        <h2 className="text-2xl sm:text-4xl font-black text-[#161922] tracking-tight">
          {t('Should I water my crop?')}
        </h2>
        <p className="text-sm text-[#585c6d] mt-1 font-medium">
          {t('Recommendation derived from soil moisture and expected rainfall.')}
        </p>
      </div>

      <DataSourceNotice source={data.dataSource} isFallback={data.isFallback} />

      <div
        className={`p-6 sm:p-8 rounded-[24px] border-2 border-[#161922] transition-all ${
          waterNeeded
            ? 'bg-[#fff5f0] shadow-[5px_5px_0_#ff5a36]'
            : 'bg-[#fdfbf7] shadow-[5px_5px_0_#161922]'
        }`}
      >
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-5 pb-6 border-b-2 border-[#161922]/10">
          <div className="flex items-center gap-4">
            <div
              className={`w-14 h-14 rounded-2xl border-2 border-[#161922] shadow-[2px_2px_0_#161922] flex items-center justify-center shrink-0 ${
                waterNeeded ? 'bg-[#ff5a36] text-white' : 'bg-[#b6ff2e] text-[#161922]'
              }`}
            >
              <Droplets size={28} strokeWidth={2.5} />
            </div>
            <div>
              <span className="font-mono text-xs font-bold uppercase tracking-wider text-[#585c6d]">
                {t('Current Decision')}
              </span>
              <h3 className="text-2xl sm:text-3xl lg:text-4xl font-black text-[#161922] tracking-tight mt-0.5">
                {t(data.irrigationStatus)}
              </h3>
            </div>
          </div>
          <div className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-[#f4efe6] border-2 border-[#161922] shadow-[2px_2px_0_#161922] font-mono text-xs font-bold text-[#161922] uppercase tracking-wider self-start sm:self-auto">
            <Clock size={14} className="text-[#2b2f8f]" strokeWidth={2.5} />
            <span>{t(data.recommendedTime)}</span>
          </div>
        </div>

        <div className="py-6 grid grid-cols-1 sm:grid-cols-2 gap-4 border-b-2 border-[#161922]/10">
          <div className="p-4 sm:p-5 bg-[#f4efe6] rounded-[18px] border-2 border-[#161922] shadow-[2px_2px_0_#161922]">
            <div className="flex items-center gap-1.5 font-mono text-xs font-bold text-[#585c6d] uppercase tracking-wider mb-1.5">
              <HelpCircle size={14} className="text-[#2b2f8f]" strokeWidth={2.5} />
              <span>{t('Why?')}</span>
            </div>
            <p className="text-[#161922] text-sm sm:text-base font-bold leading-snug">
              {t(data.reason)}
            </p>
          </div>

          <div className="p-4 sm:p-5 bg-[#f0f9db] rounded-[18px] border-2 border-[#161922] shadow-[2px_2px_0_#161922]">
            <div className="flex items-center gap-1.5 font-mono text-xs font-black text-[#161922] uppercase tracking-wider mb-1.5">
              <CheckCircle2 size={14} className="text-[#2b2f8f]" strokeWidth={2.5} />
              <span>{t('Action')}</span>
            </div>
            <p className="text-[#161922] text-sm sm:text-base font-black leading-snug">
              {t(data.recommendedAction)}
            </p>
          </div>
        </div>

        <div className="pt-6">
          <div className="flex justify-between items-baseline mb-3">
            <span className="font-mono text-xs font-bold text-[#585c6d] uppercase tracking-wider">
              {t('Soil Moisture Estimate')}
            </span>
            <span className="font-mono text-3xl font-black text-[#161922]">
              {data.soilMoisture}%
            </span>
          </div>
          <SoilMoistureBar value={data.soilMoisture} source={data.soilMoistureSource} />
        </div>
      </div>

      {/* Live Soil Sensor & External Connection Card */}
      <Card
        title={t('Live Soil Sensor')}
        subtitle={t('Connect an external ESP32/Arduino probe or test sensor detection')}
        headerAction={
          <span
            className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full border-2 border-[#161922] font-mono text-[11px] font-bold uppercase tracking-wider ${
              data.sensorConnected
                ? 'bg-[#b6ff2e] text-[#161922]'
                : 'bg-[#f4efe6] text-[#585c6d]'
            }`}
          >
            <span
              className={`h-2 w-2 rounded-full ${
                data.sensorConnected ? 'bg-emerald-700 animate-pulse' : 'bg-[#858585]'
              }`}
            />
            {t(data.sensorConnected ? 'Sensor connected' : 'Sensor not connected')}
          </span>
        }
      >
        <div className="space-y-5">
          {liveReading ? (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="p-3 rounded-2xl border-2 border-[#161922] bg-[#f4efe6]">
                <span className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#585c6d] block">
                  {t('Device ID')}
                </span>
                <span className="font-mono text-sm font-black text-[#161922] break-all">
                  {liveReading.deviceId || 'soil-sensor-1'}
                </span>
              </div>
              <div className="p-3 rounded-2xl border-2 border-[#161922] bg-[#f4efe6]">
                <span className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#585c6d] block">
                  {t('Raw ADC')}
                </span>
                <span className="font-mono text-sm font-black text-[#161922]">
                  {liveReading.rawAdc ?? '—'}
                </span>
              </div>
              <div className="p-3 rounded-2xl border-2 border-[#161922] bg-[#f4efe6]">
                <span className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#585c6d] block">
                  {t('Voltage')}
                </span>
                <span className="font-mono text-sm font-black text-[#161922]">
                  {liveReading.voltage !== null && liveReading.voltage !== undefined
                    ? `${liveReading.voltage} V`
                    : '—'}
                </span>
              </div>
              <div className="p-3 rounded-2xl border-2 border-[#161922] bg-[#f4efe6]">
                <span className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#585c6d] block">
                  {t('Last Seen')}
                </span>
                <span className="font-mono text-xs font-black text-[#161922]">
                  {new Date(liveReading.receivedAt).toLocaleTimeString()}
                </span>
              </div>
            </div>
          ) : (
            <div className="p-4 rounded-2xl border-2 border-dashed border-[#161922]/40 bg-[#f4efe6]/60 flex items-center gap-3 text-sm text-[#585c6d] font-medium">
              <Radio size={18} className="text-[#2b2f8f] shrink-0" />
              <span>
                {t(
                  'No live reading received in the last 2 minutes. Post a reading from your sensor or send a test reading below.',
                )}
              </span>
            </div>
          )}

          {/* External Endpoint URL & Test Button */}
          <div className="p-4 rounded-2xl border-2 border-[#161922] bg-[#f4efe6] space-y-3">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-mono text-xs font-bold uppercase tracking-wider text-[#161922]">
                <Cpu size={14} className="text-[#2b2f8f]" />
                <span>{t('External Sensor Endpoint (HTTP POST)')}</span>
              </div>
              <button
                type="button"
                onClick={handleCopyEndpoint}
                className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full border-2 border-[#161922] bg-[#fdfbf7] font-mono text-xs font-bold text-[#161922] shadow-[2px_2px_0_#161922] hover:bg-[#b6ff2e] transition-colors self-start sm:self-auto cursor-pointer"
              >
                {copiedEndpoint ? <Check size={13} /> : <Copy size={13} />}
                <span>{t(copiedEndpoint ? 'Copied' : 'Copy URL')}</span>
              </button>
            </div>
            <code className="block font-mono text-xs bg-[#fdfbf7] border-2 border-[#161922] rounded-xl px-3 py-2 text-[#161922] break-all">
              {endpointUrl}
            </code>
            <p className="font-mono text-[11px] text-[#585c6d]">
              {t('JSON payload')}:{' '}
              <code className="text-[#161922] font-bold">
                {'{"deviceId":"field-node","rawAdc":2310,"voltage":1.87}'}
              </code>
            </p>
            <div className="flex flex-col sm:flex-row sm:items-center gap-3 pt-1">
              {sensorStatus?.requiresApiKey && (
                <input
                  type="password"
                  value={apiKeyInput}
                  onChange={(e) => setApiKeyInput(e.target.value)}
                  placeholder={t('Sensor API Key (X-Sensor-Key)')}
                  className="bg-[#fdfbf7] border-2 border-[#161922] rounded-xl px-3 py-2 font-mono text-xs text-[#161922]"
                />
              )}
              <button
                type="button"
                disabled={testingSensor}
                onClick={handleSendTestReading}
                className="press-btn press-btn-primary text-xs self-start"
              >
                <Activity size={14} />
                <span>{t(testingSensor ? 'Sending...' : 'Send Test Reading')}</span>
              </button>
              {testMessage && (
                <span className="font-mono text-xs font-bold text-[#2b2f8f]">{testMessage}</span>
              )}
            </div>
          </div>

          {/* Calibration Form */}
          <form
            onSubmit={handleSaveCalibration}
            className="p-4 rounded-2xl border-2 border-[#161922] bg-[#fdfbf7] space-y-3"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-mono text-xs font-bold uppercase tracking-wider text-[#161922]">
                <Sliders size={14} className="text-[#2b2f8f]" />
                <span>{t('Voltage Calibration')}</span>
              </div>
              {calibrationSource && (
                <span className="font-mono text-[11px] font-bold uppercase px-2.5 py-0.5 rounded-full border border-[#161922] bg-[#f4efe6] text-[#585c6d]">
                  {t('Source')}: {calibrationSource}
                </span>
              )}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block font-mono text-xs font-bold text-[#585c6d] mb-1">
                  {t('Dry Soil Voltage (0%)')}
                </label>
                <div className="flex gap-2">
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    max="10"
                    value={dryVoltage}
                    onChange={(e) => setDryVoltage(e.target.value)}
                    className="w-full bg-[#f4efe6] border-2 border-[#161922] rounded-xl px-3 py-2 font-mono text-sm font-bold text-[#161922]"
                  />
                  {liveReading?.voltage !== null && liveReading?.voltage !== undefined && (
                    <button
                      type="button"
                      onClick={() => setDryVoltage(String(liveReading.voltage))}
                      className="px-2.5 py-1 rounded-xl border-2 border-[#161922] bg-[#f4efe6] font-mono text-[11px] font-bold hover:bg-[#b6ff2e] cursor-pointer shrink-0"
                    >
                      {t('Use live')}
                    </button>
                  )}
                </div>
              </div>
              <div>
                <label className="block font-mono text-xs font-bold text-[#585c6d] mb-1">
                  {t('Wet Soil Voltage (100%)')}
                </label>
                <div className="flex gap-2">
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    max="10"
                    value={wetVoltage}
                    onChange={(e) => setWetVoltage(e.target.value)}
                    className="w-full bg-[#f4efe6] border-2 border-[#161922] rounded-xl px-3 py-2 font-mono text-sm font-bold text-[#161922]"
                  />
                  {liveReading?.voltage !== null && liveReading?.voltage !== undefined && (
                    <button
                      type="button"
                      onClick={() => setWetVoltage(String(liveReading.voltage))}
                      className="px-2.5 py-1 rounded-xl border-2 border-[#161922] bg-[#f4efe6] font-mono text-[11px] font-bold hover:bg-[#b6ff2e] cursor-pointer shrink-0"
                    >
                      {t('Use live')}
                    </button>
                  )}
                </div>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <button
                type="submit"
                disabled={savingCalibration}
                className="press-btn press-btn-primary text-xs"
              >
                <span>{t(savingCalibration ? 'Saving...' : 'Save calibration')}</span>
              </button>
              {calibrationMessage && (
                <span className="font-mono text-xs font-bold text-emerald-700">
                  {calibrationMessage}
                </span>
              )}
              {calibrationError && (
                <span className="font-mono text-xs font-bold text-[#c32a10]">
                  {calibrationError}
                </span>
              )}
            </div>
          </form>

          {/* Recent Sensor Readings */}
          {history.length > 0 && (
            <div>
              <h4 className="font-mono text-xs font-bold uppercase tracking-wider text-[#585c6d] mb-2">
                {t('Recent Sensor Readings')}
              </h4>
              <div className="overflow-x-auto rounded-2xl border-2 border-[#161922]">
                <table className="w-full text-left font-mono text-xs">
                  <thead className="bg-[#f4efe6] border-b-2 border-[#161922] text-[#585c6d] uppercase">
                    <tr>
                      <th className="px-3 py-2">{t('Time')}</th>
                      <th className="px-3 py-2">{t('Device ID')}</th>
                      <th className="px-3 py-2">{t('Voltage')}</th>
                      <th className="px-3 py-2">{t('Moisture')}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#161922]/15 bg-[#fdfbf7]">
                    {history.map((item, idx) => (
                      <tr key={item.id ?? `${item.receivedAt}-${idx}`}>
                        <td className="px-3 py-2 text-[#161922]">
                          {new Date(item.receivedAt).toLocaleTimeString()}
                        </td>
                        <td className="px-3 py-2 text-[#161922]">{item.deviceId}</td>
                        <td className="px-3 py-2 text-[#161922]">
                          {item.voltage !== null ? `${item.voltage} V` : '—'}
                        </td>
                        <td className="px-3 py-2 font-bold text-[#161922]">
                          {item.moisturePercent !== null ? `${item.moisturePercent}%` : t('Uncalibrated')}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      </Card>
    </div>
  );
};

export default IrrigationPage;
