# Load tests: nuit-2

Median of the runs. Response times are those of successful requests.
Rates, times, errors and CPU (average, in cores) are measured during the busy part of the test:
the 2 minutes of the spike for `stadium`, the whole test for `normal`. The other columns cover the whole test.

## stadium

| Setup | Runs | Successful requests/s | p50 (ms) | p95 (ms) | p99 (ms) | Errors (%) | Reservations | People not served | Pods (max) | CPU parking-service | CPU parking-db | CPU Istio | Double reservations |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A1 | 2 | 95.9 | 6192 | 9235 | 9834 | 56.62 | 1012 | 1203 | 1 | 1.005 | 0.17 | 0.08 | 0 |
| A2 | 2 | 288.4 | 3347 | 5054 | 5418 | 0 | 1200 | 619 | 1 | 2.025 | 0.31 | 0.345 | 0 |
| A3 | 2 | 378.3 | 1021 | 1911 | 2032 | 0 | 1200 | 0 | 1 | 2.945 | 0.435 | 0.69 | 0 |
| B1 | 2 | 136.6 | 2376 | 7963 | 9536 | 66.66 | 863 | 164.5 | 1 | 1.005 | 0.16 | 0.61 | 0 |
| B2 | 2 | 268 | 2966 | 5237 | 7706 | 3.815 | 1200 | 700.5 | 2 | 2.035 | 0.295 | 0.98 | 0 |
| B4 | 3 | 419 | 10.1 | 72.3 | 191.3 | 0 | 1200 | 0 | 4 | 2.2 | 0.43 | 1.41 | 0 |
| C | 3 | 304.4 | 2663 | 5419 | 8830 | 2.88 | 1200 | 470 | 6 | 2.5 | 0.35 | 1.16 | 0 |
| D | 2 | 419.2 | 3.45 | 48.95 | 211.8 | 0 | 1200 | 0 | 6 | 1.07 | 0.14 | 1.01 | 0 |
