import assert from 'node:assert/strict';
import test from 'node:test';
import { forecastStatus, formatProbability } from '../src/utils/aiForecast.ts';

const forecast = {
  status: 'ok',
  decision_at: '2026-11-21T01:00:00+00:00',
  target_at: '2026-11-21T01:10:00+00:00',
  predicted_depth_cm: 9.5,
  flood_probability: 0.72,
  flood_threshold_cm: 10,
  warning_message: null,
} as const;

test('only a flood alert is labeled as a routing exclusion', () => {
  assert.equal(forecastStatus({ ...forecast, alert_level: 'PRE_ALERT' }), 'Cảnh báo sớm');
  assert.match(forecastStatus({ ...forecast, alert_level: 'FLOOD_ALERT' }), /vùng né/);
});

test('unavailable forecasts do not look normal or display a fabricated probability', () => {
  assert.equal(forecastStatus(null), 'Không có dự báo');
  assert.match(forecastStatus({ status: 'insufficient_history' }), /chưa đủ lịch sử/);
  assert.match(forecastStatus({ status: 'sensor_fault' }), /bất thường/);
  assert.match(forecastStatus({ status: 'model_unavailable' }), /chưa khả dụng/);
  assert.equal(formatProbability(forecast.flood_probability), '72.0%');
});
