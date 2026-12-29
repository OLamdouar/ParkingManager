// Match de football : les billets sont mis en vente, et chaque acheteur cherche aussitôt une
// place près du stade. Pic soudain sur quelques parkings, bien plus de monde que de places.
import { sleep } from 'k6'
import * as app from './common.js'

const PEAK = Number(__ENV.PEAK || (app.SMOKE ? 15 : 60)) // nouvelles personnes par seconde
const HOLD = __ENV.HOLD || (app.SMOKE ? '10s' : '2m') // durée du pic

export const handleSummary = app.handleSummary
export const options = {
  ...app.options,
  scenarios: {
    stadium: {
      executor: 'ramping-arrival-rate',
      startRate: 5,
      preAllocatedVUs: app.SMOKE ? 60 : 1000,
      maxVUs: app.SMOKE ? 200 : 3000,
      gracefulStop: '15s',
      stages: app.SMOKE
        ? [
            { target: 5, duration: '3s' },
            { target: PEAK, duration: '2s' },
            { target: PEAK, duration: HOLD },
          ]
        : [
            { target: 5, duration: '30s' }, // calme
            { target: PEAK, duration: '10s' }, // mise en vente
            { target: PEAK, duration: HOLD },
            { target: 5, duration: '20s' },
            { target: 5, duration: '1m' }, // retour au calme
          ],
    },
  },
}

export default function () {
  const user = app.nextUser()
  app.arrive(user)
  app.listParkings()

  // Regarde les parkings près du stade, choisit le plus libre, recommence s'il s'est rempli
  for (let attempt = 0; attempt < 3; attempt++) {
    const parkings = []
    for (let id = 1; id <= app.STADIUM_PARKINGS; id++) parkings.push({ id, free: app.freeSpots(id) })
    const best = parkings.reduce((a, b) => (b.free > a.free ? b : a))
    if (best.free === 0 && attempt > 0) return // tout est complet
    app.listSpots(best.id)
    sleep(0.5 + Math.random())
    if (app.reserve(user, best.id)) return
  }
}
