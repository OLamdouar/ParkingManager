# Load tests: nuit-1

Median of the runs. Response times are those of successful requests.
Rates, times, errors and CPU (average, in cores) are measured during the busy part of the test:
the 2 minutes of the spike for `stadium`, the whole test for `normal`. The other columns cover the whole test.

## normal

| Setup | Runs | Successful requests/s | p50 (ms) | p95 (ms) | p99 (ms) | Errors (%) | Reservations | People not served | Pods (max) | CPU parking-service | CPU parking-db | CPU Istio | Double reservations |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A1 | 2 | 39.55 | 6.65 | 210.9 | 557.3 | 0 | 1442 | 0 | 1 | 0.33 | 0.09 | 0.02 | 0 |
| A2 | 2 | 39.55 | 5.7 | 200.6 | 540.6 | 0 | 1441 | 0 | 1 | 0.345 | 0.09 | 0.02 | 0 |
| A3 | 2 | 39.5 | 5.8 | 202.1 | 584.8 | 0 | 1442 | 0 | 1 | 0.355 | 0.09 | 0.025 | 0 |
| B1 | 2 | 39.5 | 8.45 | 217.4 | 605.4 | 0 | 1442 | 0 | 1 | 0.235 | 0.08 | 0.225 | 0 |
| B2 | 2 | 39.5 | 7.9 | 211.7 | 566.5 | 0 | 1441 | 0 | 2 | 0.245 | 0.075 | 0.235 | 0 |
| B4 | 2 | 39.6 | 7.75 | 203.5 | 540.6 | 0 | 1441 | 0 | 4 | 0.275 | 0.08 | 0.25 | 0 |
| C | 2 | 39.5 | 8.1 | 212.6 | 599 | 0 | 1442 | 0 | 2 | 0.25 | 0.075 | 0.235 | 0 |
| D | 2 | 39.5 | 8.75 | 226.1 | 595 | 0 | 1441 | 0 | 2 | 0.235 | 0.07 | 0.24 | 0 |

## stadium

| Setup | Runs | Successful requests/s | p50 (ms) | p95 (ms) | p99 (ms) | Errors (%) | Reservations | People not served | Pods (max) | CPU parking-service | CPU parking-db | CPU Istio | Double reservations |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A1 | 2 | 94.25 | 5806 | 9364 | 9872 | 56.65 | 1058 | 1174 | 1 | 1.005 | 0.225 | 0.08 | 0 |
| A2 | 2 | 277.2 | 3900 | 5502 | 5747 | 0 | 1200 | 727.5 | 1 | 2.03 | 0.445 | 0.31 | 0 |
| A3 | 2 | 367.9 | 1189 | 2328 | 2456 | 0 | 1200 | 19.5 | 1 | 2.9 | 0.575 | 0.68 | 0 |
| B1 | 2 | 121.2 | 2120 | 7892 | 9557 | 67.16 | 832 | 180.5 | 1 | 1.01 | 0.495 | 0.645 | 0 |
| B2 | 2 | 216.9 | 2378 | 6659 | 9318 | 21.96 | 1186 | 747.5 | 2 | 2.04 | 0.865 | 1.1 | 0 |
| B4 | 2 | 409.4 | 246.5 | 634.2 | 1065 | 0 | 1200 | 0 | 4 | 2.98 | 0.96 | 1.62 | 0 |
| C | 2 | 299.6 | 2073 | 6056 | 8381 | 14.13 | 1174 | 460 | 6 | 3.075 | 1.215 | 1.47 | 0 |
| D | 2 | 418.1 | 3.45 | 38.3 | 163.7 | 0 | 1200 | 0 | 6 | 0.995 | 0.125 | 0.965 | 0 |
