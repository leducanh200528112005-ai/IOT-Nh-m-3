import type { AiPrediction } from '../types';

const ALERT_LABEL = {
  NORMAL: 'Dưới mức cảnh báo AI',
  PRE_ALERT: 'Cảnh báo sớm',
  FLOOD_ALERT: 'Cảnh báo ngập · vùng né',
};

const UNAVAILABLE_LABEL = {
  insufficient_history: 'chưa đủ lịch sử số đo',
  sensor_fault: 'chuỗi số đo có dấu hiệu bất thường',
  model_unavailable: 'model chưa khả dụng',
};

export function forecastStatus(prediction?: AiPrediction | null): string {
  if (!prediction) return 'Không có dự báo';
  if (prediction.status !== 'ok') return `Không có dự báo (${UNAVAILABLE_LABEL[prediction.status]})`;
  return ALERT_LABEL[prediction.alert_level];
}

export function formatProbability(probability: number): string {
  return `${(probability * 100).toFixed(1)}%`;
}
