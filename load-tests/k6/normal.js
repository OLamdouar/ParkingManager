// Journée ordinaire : une place près du travail, puis une autre le soir.
// Charge régulière et modérée, répartie sur tous les parkings.
import { sleep } from 'k6'
import * as app from './common.js'

export const handleSummary = app.handleSummary
export const options = {
  ...app.options,
  scenarios: {
    normal: {
      executor: 'constant-arrival-rate', // nouvelles personnes par seconde, même si l'application ralentit
      rate: app.SMOKE ? 2 : 4,
      duration: app.SMOKE ? '15s' : '3m',
      preAllocatedVUs: app.SMOKE ? 20 : 200,
      maxVUs: app.SMOKE ? 50 : 1000,
      gracefulStop: '15s',
    },
  },
}

function visit(user) {
  app.listParkings()
  sleep(0.5 + Math.random())
  const parking = app.random(app.STADIUM_PARKINGS + 1, app.PARKINGS)
  app.freeSpots(parking)
  app.listSpots(parking)
  sleep(0.5 + Math.random())
  const reservation = app.reserve(user, parking)
  sleep(1 + Math.random()) // la journée de travail, en accéléré
  if (reservation) app.cancel(reservation)
}

export default function () {
  const user = app.nextUser()
  app.arrive(user)
  visit(user) // le matin
  visit(user) // le soir
}
