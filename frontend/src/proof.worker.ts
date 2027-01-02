import { solve, type Challenge } from './proof'

self.onmessage = (event: MessageEvent<Challenge>) => self.postMessage(solve(event.data))
