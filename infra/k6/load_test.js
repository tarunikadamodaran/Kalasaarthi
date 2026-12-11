import http from "k6/http";
import { check, sleep } from "k6";

const BASE_URL = __ENV.BASE_URL || "http://localhost:8000";

export const options = {
  stages: [
    { duration: "15s", target: 10 },
    { duration: "30s", target: 25 },
    { duration: "15s", target: 0 },
  ],
  thresholds: {
    http_req_failed: ["rate<0.01"],
    http_req_duration: ["p(95)<500"],
    "http_req_duration{endpoint:ssr_home}": ["p(95)<400"],
    "http_req_duration{endpoint:search}": ["p(95)<350"],
  },
};

export default function () {
  const healthRes = http.get(`${BASE_URL}/healthz`, { tags: { endpoint: "health" } });
  check(healthRes, { "healthz 200": (r) => r.status === 200 });

  const homeRes = http.get(`${BASE_URL}/?lang=en`, { tags: { endpoint: "ssr_home" } });
  check(homeRes, { "home 200": (r) => r.status === 200 });

  const searchRes = http.get(`${BASE_URL}/api/v1/search?q=terracotta`, {
    tags: { endpoint: "search" },
  });
  check(searchRes, { "search 200": (r) => r.status === 200 });

  sleep(0.5);
}
