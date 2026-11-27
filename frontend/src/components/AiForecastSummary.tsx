import type { AiPrediction } from '../types';
import { forecastStatus, formatProbability } from '../utils/aiForecast';

const forecastTime = new Intl.DateTimeFormat('vi-VN', { hour: '2-digit', minute: '2-digit' });

export default function AiForecastSummary({ prediction }: { prediction?: AiPrediction | null }) {
  const status = forecastStatus(prediction);
  if (prediction?.status !== 'ok') return <div>AI: {status}</div>;

  return (
    <div>
      <strong>AI dự báo +10 phút:</strong> {prediction.predicted_depth_cm} cm ({forecastTime.format(new Date(prediction.target_at))})
      <br />
      Xác suất đạt ≥{prediction.flood_threshold_cm} cm: {formatProbability(prediction.flood_probability)}
      <br />
      {status}
    </div>
  );
}
