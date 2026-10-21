import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  vus: 10,
  duration: '30s',
  thresholds: { http_req_failed: ['rate<0.01'], http_req_duration: ['p(95)<500'], checks: ['rate==1'] },
};

export default function () {
  const base = __ENV.FORGE_BASE_URL || 'http://127.0.0.1:8081';
  const response = http.get(`${base}/api/v1/products`, { tags: { name: 'catalogue' } });
  check(response, { 'catalogue 200': (r) => r.status === 200, 'three lab products': (r) => r.status === 200 && r.json('products').length === 3 });
  sleep(0.1);
}
