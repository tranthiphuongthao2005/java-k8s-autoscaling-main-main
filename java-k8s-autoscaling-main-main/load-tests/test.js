import http from 'k6/http';
import { check } from 'k6';
import { Rate } from 'k6/metrics';

const sloViolations = new Rate('slo_violations');
const profile = __ENV.LOAD_PROFILE || 'burst';
const baseUrl = __ENV.BASE_URL || 'http://autoscale-demo';

const scenarios = {
  burst: {
    executor: 'ramping-arrival-rate',
    startRate: 2,
    timeUnit: '1s',
    stages: [
      { duration: '30s', target: 2 },
      { duration: '10s', target: 6 },
      { duration: '60s', target: 6 },
      { duration: '10s', target: 2 },
      { duration: '30s', target: 2 },
    ],
    preAllocatedVUs: 100,
    maxVUs: 300,
  },
  ramp: {
    executor: 'ramping-arrival-rate',
    startRate: 2,
    timeUnit: '1s',
    stages: [
      { duration: '20s', target: 2 },
      { duration: '60s', target: 6 },
      { duration: '30s', target: 6 },
      { duration: '30s', target: 2 },
    ],
    preAllocatedVUs: 100,
    maxVUs: 300,
  },
  periodic: {
    executor: 'ramping-arrival-rate',
    startRate: 2,
    timeUnit: '1s',
    stages: [
      { duration: '20s', target: 2 },
      { duration: '20s', target: 4 },
      { duration: '20s', target: 2 },
      { duration: '20s', target: 4 },
      { duration: '20s', target: 2 },
      { duration: '20s', target: 4 },
      { duration: '20s', target: 2 },
    ],
    preAllocatedVUs: 100,
    maxVUs: 300,
  },
};

if (!scenarios[profile]) {
  throw new Error(`Unknown LOAD_PROFILE: ${profile}`);
}

export const options = {
  scenarios: { workload: scenarios[profile] },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<500'],
    slo_violations: ['rate<0.05'],
  },
};

export default function () {
  const response = http.get(`${baseUrl}/api/work?cpuMillis=100`);
  const success = check(response, {
    'work endpoint returned 200': (r) => r.status === 200,
  });
  sloViolations.add(!success || response.timings.duration > 500);
}
