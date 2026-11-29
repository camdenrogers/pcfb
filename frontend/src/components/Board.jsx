import { useEffect, useState } from 'react'
import Picks from './Picks.jsx'
import Rankings from './Rankings.jsx'

const fromHash = () => {
  const h = window.location.hash.replace('#', '')
  return h === 'picks' || h === 'ratings' ? h : null
}

// The lower panel: this week's picks and the power ratings, one tab at a time.
export default function Board({ teams, picks, onPickTeam, onPickGame }) {
  const hasPicks = (picks?.picks?.length || 0) > 0
  const [tab, setTab] = useState(() => fromHash() || (hasPicks ? 'picks' : 'ratings'))
  const [touched, setTouched] = useState(() => fromHash() !== null)

  // Picks arrive after the first render; switch to them unless the visitor already chose a tab.
  useEffect(() => {
    if (!touched) setTab(hasPicks ? 'picks' : 'ratings')
  }, [hasPicks, touched])

  useEffect(() => {
    const onHash = () => {
      const h = fromHash()
      if (h) {
        setTab(h)
        setTouched(true)
      }
    }
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  function choose(t) {
    setTab(t)
    setTouched(true)
    history.replaceState(null, '', `#${t}`)
  }

  const bowls = picks?.slate?.season_type === 'postseason'
  const tabs = [
    ['picks', bowls ? 'Bowl Picks' : 'This Week'],
    ['ratings', 'Power Ratings'],
  ]

  return (
    <section className="board">
      <div className="tabs" role="tablist">
        {tabs.map(([id, label]) => (
          <button
            key={id}
            role="tab"
            aria-selected={tab === id}
            className={`tab${tab === id ? ' active' : ''}`}
            onClick={() => choose(id)}
          >
            {label}
          </button>
        ))}
      </div>
      {tab === 'picks' ? <Picks data={picks} onSelect={onPickGame} /> : <Rankings teams={teams} onPick={onPickTeam} />}
    </section>
  )
}
