import { useState } from 'react'
import type { Spot, VehicleType } from '../api'

const PAGE = 120
const CAR_COLORS = ['#c9ced1', '#8d979d', '#f4f5f4', '#6d3b3b', '#5d6f66']

/** Véhicules vus du dessus. */
const Car = ({ color }: { color: string }) => (
  <svg className="vehicle" viewBox="0 0 40 76" aria-hidden="true">
    <rect x="3" y="2" width="34" height="72" rx="10" fill={color} />
    <path d="M8 24q12-7 24 0l-2 9H10z" fill="#1d2b33" />
    <path d="M10 58h20l2 7q-12 4-24 0z" fill="#1d2b33" />
    <path d="M7 5l6 -1M33 5l-6 -1" stroke="#fff6cf" strokeWidth="3" strokeLinecap="round" />
  </svg>
)
const Motorcycle = ({ color }: { color: string }) => (
  <svg className="vehicle" viewBox="0 0 40 76" aria-hidden="true">
    <path d="M20 8v60" stroke="#1d2b33" strokeWidth="7" strokeLinecap="round" />
    <path d="M7 23q13-7 26 0" fill="none" stroke="#1d2b33" strokeWidth="4" strokeLinecap="round" />
    <path d="M14 26h12l-2 28h-8z" fill={color} />
  </svg>
)

const LABEL = { free: 'libre', occupied: 'occupée', reserved: 'réservée' }

interface Props {
  spots: Spot[]
  mySpotIds: Set<number>
  /** Présent en mode gestion : les places deviennent des boutons. */
  onToggle?: (spot: Spot) => void
}

export function LotMap({ spots, mySpotIds, onToggle }: Props) {
  const zones: [VehicleType, string][] = [
    ['car', 'Places voiture'],
    ['motorcycle', 'Places moto'],
  ]
  return (
    <div className="lot">
      {zones.map(([type, title]) => {
        const zone = spots.filter((s) => s.vehicle_type === type)
        return (
          zone.length > 0 && (
            <Zone key={type} title={title} spots={zone} mySpotIds={mySpotIds} onToggle={onToggle} />
          )
        )
      })}
    </div>
  )
}

function Zone({ title, spots, mySpotIds, onToggle }: Props & { title: string }) {
  const [shown, setShown] = useState(PAGE)
  return (
    <section className="zone">
      <h3>{title}</h3>
      <ul className={`bays bays-${spots[0].vehicle_type}`}>
        {spots.slice(0, shown).map((spot) => {
          const mine = mySpotIds.has(spot.id)
          const label = `Place ${spot.number}, ${mine ? 'votre réservation' : LABEL[spot.status]}`
          const Vehicle = spot.vehicle_type === 'car' ? Car : Motorcycle
          const content = (
            <>
              {(mine || spot.status === 'occupied') && (
                <Vehicle color={mine ? '#2f9fe0' : CAR_COLORS[(spot.number * 7) % 5]} />
              )}
              <span className="bay-number" aria-hidden="true">
                {spot.number}
              </span>
            </>
          )
          const className = `bay bay-${spot.status}${mine ? ' bay-mine' : ''}`
          return (
            <li key={spot.id}>
              {onToggle ? (
                <button
                  type="button"
                  className={className}
                  aria-label={label}
                  disabled={spot.status === 'reserved'}
                  onClick={() => onToggle(spot)}
                >
                  {content}
                </button>
              ) : (
                <div className={className} role="img" aria-label={label}>
                  {content}
                </div>
              )}
            </li>
          )
        })}
      </ul>
      {spots.length > shown && (
        <button type="button" className="button button-on-asphalt" onClick={() => setShown(shown + PAGE)}>
          Afficher plus de places ({spots.length - shown} restantes)
        </button>
      )}
    </section>
  )
}
