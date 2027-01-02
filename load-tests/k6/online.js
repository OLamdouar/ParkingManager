// Pic de lectures sur le site en ligne (voir online.py). Aucune écriture : ni compte, ni réservation.
import http from 'k6/http'

const BASE = __ENV.BASE_URL
const RATE = Number(__ENV.RATE)

export const options = {
  discardResponseBodies: true,
  scenarios: {
    readers: {
      executor: 'ramping-arrival-rate',
      startRate: 10,
      preAllocatedVUs: 100,
      maxVUs: 400,
      stages: [
        { duration: '20s', target: 10 },
        { duration: '10s', target: RATE },
        { duration: __ENV.HOLD, target: RATE },
        { duration: '5s', target: 10 },
        { duration: '15s', target: 10 },
      ],
    },
  },
  // Le site n'arrive plus à répondre : ne pas insister
  thresholds: { http_req_failed: [{ threshold: 'rate<0.2', abortOnFail: true, delayAbortEval: '15s' }] },
}

const ids = JSON.parse(__ENV.PARKINGS)

export default function () {
  const id = ids[Math.floor(Math.random() * ids.length)]
  http.get(Math.random() < 0.5 ? `${BASE}/api/parkings` : `${BASE}/api/parkings/${id}/availability`)
}
