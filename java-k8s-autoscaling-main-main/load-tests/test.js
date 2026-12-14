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

const config = __ENV.LAB_CONFIG ? JSON.parse(__ENV.LAB_CONFIG) : null;
const slo = config?.slo || { latencyMs: 500, errorRate: 0.01, violationRate: 0.05 };
const cpuMillis = config?.cpuMillis || 100;
if (!config && !scenarios[profile]) {
  throw new Error(`Unknown LOAD_PROFILE: ${profile}`);
}

export const options = {
  scenarios: { workload: config?.scenario || scenarios[profile] },
  thresholds: {
    http_req_failed: ['rate<' + slo.errorRate],
    http_req_duration: ['p(95)<' + slo.latencyMs],
    slo_violations: ['rate<' + slo.violationRate],
  },
};

export default function () {
  const response = http.get(`${baseUrl}/api/work?cpuMillis=${cpuMillis}`);
  const success = check(response, {
    'work endpoint returned 200': (r) => r.status === 200,
  });
  sloViolations.add(!success || response.timings.duration > slo.latencyMs);
}
