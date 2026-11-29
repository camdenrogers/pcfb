import TeamLogo from './TeamLogo.jsx'
import logo from '../assets/brain-trust.png'
import { line, signed } from '../format.js'

const fmtRecord = (r) => (r ? `${r.wins}-${r.losses}${r.pushes ? `-${r.pushes}` : ''}` : '0-0')
const fmtPct = (r) => (r?.win_pct == null ? '' : ` (${(r.win_pct * 100).toFixed(1)}%)`)

function kickoff(iso) {
  if (!iso) return 'TBD'
  return new Date(iso).toLocaleString(undefined, { weekday: 'short', hour: 'numeric', minute: '2-digit' })
}

function Status({ p }) {
  if (p.result) {
    const label = { win: 'W', loss: 'L', push: 'P' }[p.result]
    return <span className={`pick-result ${p.result}`} title={p.result}>{label}</span>
  }
  if (p.locked) return <span className="pick-when">Live</span>
  return <span className="pick-when">{kickoff(p.kickoff)}</span>
}

function PickRow({ p, onSelect }) {
  const where = p.neutral_site ? 'vs' : p.side === 'home' ? 'vs' : '@'
  const score =
    p.completed && p.home_points != null
      ? p.side === 'home'
        ? `${p.home_points}-${p.away_points}`
        : `${p.away_points}-${p.home_points}`
      : null
  return (
    <li className="pick-row clickable" onClick={() => onSelect(p)}>
      <span className="pick-rank">{p.rank}</span>
      <TeamLogo team={p.pick} size={28} />
      <div className="pick-main">
        <div className="pick-line">
          <strong>{p.pick.school} {line(p.pick_line)}</strong>
        </div>
        <div className="pick-sub muted">
          {where} {p.opponent.school}
          {score && ` · ${score}`}
          {p.neutral_site && !score && ' · neutral'}
        </div>
      </div>
      <div className="pick-nums">
        <div className="pick-edge" title="Points between the model's line and the market's">
          Edge {p.edge.toFixed(1)}
        </div>
        <div className="pick-model muted">Model {p.model_line === 0 ? 'PK' : signed(p.model_line)}</div>
      </div>
      <Status p={p} />
    </li>
  )
}

export default function Picks({ data, onSelect }) {
  const slate = data?.slate
  const picks = data?.picks || []
  const top = data?.brain_trust || []
  const rest = picks.filter((p) => !p.brain_trust)
  const rec = data?.records || {}
  const ats = data?.backtest_ats
  const bowls = slate?.season_type === 'postseason'
  const updated = data?.lines_updated_at
    ? new Date(data.lines_updated_at).toLocaleString(undefined, { weekday: 'short', hour: 'numeric', minute: '2-digit' })
    : null

  if (!picks.length) {
    return (
      <div className="picks-empty muted">
        No lines posted yet for {slate ? `${slate.season} ${slate.label.toLowerCase()}` : 'the next slate'}. Check back
        once the books open.
      </div>
    )
  }

  return (
    <div className="picks">
      <div className="brain-trust">
        <div className="bt-head">
          <img src={logo} alt="The Broad Street Brain Trust" className="bt-logo" width="74" height="80" />
          <div>
            <div className="bt-kicker">The Broad Street Brain Trust</div>
            <h2 className="bt-title">{bowls ? 'Bowl Picks' : 'Picks of the Week'}</h2>
            <div className="bt-record muted">
              {slate.season} season: {fmtRecord(rec.season_brain_trust)}
              {fmtPct(rec.season_brain_trust)}
            </div>
          </div>
        </div>
        <ol className="pick-list">
          {top.map((p) => (
            <PickRow key={p.game_id} p={p} onSelect={onSelect} />
          ))}
        </ol>
      </div>

      {rest.length > 0 && (
        <div className="slate">
          <div className="slate-head">
            <h3>Rest of the {bowls ? 'bowl slate' : `${slate.label} slate`}</h3>
            <span className="muted small">
              All picks {fmtRecord(rec.slate_all)} {bowls ? 'so far' : 'this week'}
            </span>
          </div>
          <ol className="pick-list">
            {rest.map((p) => (
              <PickRow key={p.game_id} p={p} onSelect={onSelect} />
            ))}
          </ol>
        </div>
      )}

      <p className="picks-note muted small">
        Picks are ranked by edge: how many points the model's line differs from the sportsbook's. Tap a game to load
        it into the matchup tool. Lines from DraftKings (Bovada or ESPN Bet if DraftKings has none){updated && `, updated ${updated}`}. Picks
        update daily and lock at kickoff.
        {ats?.all?.win_pct != null && (
          <>
            {' '}
            Backtest against closing lines ({ats.seasons.join('–')}): {fmtRecord(ats.all)}
            {fmtPct(ats.all)} on every game, {fmtRecord(ats.top_weekly)}
            {fmtPct(ats.top_weekly)} on each week's top 5. Breaking even at standard -110 odds takes 52.4%.
          </>
        )}{' '}
        For entertainment purposes.
      </p>
    </div>
  )
}
