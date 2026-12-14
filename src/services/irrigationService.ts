import {
  IrrigationRecommendation,
  SoilSensorCalibrationResponse,
  SoilSensorReading,
  SoilSensorStatus,
} from '../types';
import { apiGet, apiPost, apiPut } from './apiClient';

export const irrigationService = {
  async getIrrigationRecommendation(): Promise<IrrigationRecommendation> {
    return apiGet<IrrigationRecommendation>('irrigation');
  },
  async getSensorStatus(): Promise<SoilSensorStatus> {
    return apiGet<SoilSensorStatus>('sensors/soil-moisture');
  },
  async getSensorHistory(limit = 10): Promise<{ readings: SoilSensorReading[] }> {
    return apiGet<{ readings: SoilSensorReading[] }>(`sensors/soil-moisture/history?limit=${limit}`);
  },
  async getSensorCalibration(): Promise<SoilSensorCalibrationResponse> {
    return apiGet<SoilSensorCalibrationResponse>('sensors/calibration');
  },
  async updateSensorCalibration(payload: {
    deviceId: string;
    dryVoltage: number;
    wetVoltage: number;
  }): Promise<SoilSensorCalibrationResponse> {
    return apiPut<SoilSensorCalibrationResponse>('sensors/calibration', payload);
  },
  async sendTestSensorReading(
    payload: {
      deviceId: string;
      rawAdc?: number;
      voltage?: number;
      moisturePercent?: number;
    },
    apiKey?: string,
  ): Promise<{ accepted: boolean; reading: SoilSensorReading }> {
    const headers = apiKey ? { 'X-Sensor-Key': apiKey } : undefined;
    return apiPost<{ accepted: boolean; reading: SoilSensorReading }>('sensors/soil-moisture', payload, headers);
  },
};
