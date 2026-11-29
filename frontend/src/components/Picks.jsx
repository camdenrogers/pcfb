import TeamLogo from './TeamLogo.jsx'
import logo from '../assets/brain-trust.png'
import { line, signed } from '../format.js'

const fmtRecord = (r) => (r ? `${r.wins}-${r.losses}${r.pushes ? `-${r.pushes}` : ''}` : '0-0')
const fmtPct = (r) => (r?.win_pct == null ? '' : ` (${(r.win_pct * 100).toFixed(1)}%)`)
// The selector's estimates are well calibrated up to about 60% and overconfident above it, so cap the display.
const fmtConf = (p) => (p >= 0.6 ? '60%+' : `${Math.round(p * 100)}%`)

function kickoff(iso) {
  if (!iso) return 'TBD'
  return new Date(iso).toLocaleString(undefined, { weekday: 'short', hour: 'numeric', minute: '2-digit' })
}

function Status({ p }) {
  if (p.result) {
    const label = { win: 'W', loss: 'L', push: 'P' }[p.result]
    return <span className={`pick-result ${p.result}`} title={`${p.result} at the opening line`}>{label}</span>
  }
  if (p.locked) return <span className="pick-when">Live</span>
  return <span className="pick-when">{kickoff(p.kickoff)}</span>
}

function Move({ p }) {
  if (p.line_move == null || p.line_move === 0) return null
  const good = p.line_move > 0
  return (
    <span className={good ? 'move good' : 'move bad'} title="How far the line has moved toward (+) or against (−) this pick since it opened">
      {good ? '▲' : '▼'} {Math.abs(p.line_move).toFixed(1)}
    </span>
  )
}

function PickRow({ p, onSelect }) {
  const where = p.neutral_site || p.side === 'home' ? 'vs' : '@'
  const score =
    p.completed && p.home_points != null
      ? p.side === 'home'
        ? `${p.home_points}-${p.away_points}`
        : `${p.away_points}-${p.home_points}`
      : null
  const moved = p.current_line != null && p.current_line !== p.open_line
  return (
    <li className="pick-row clickable" onClick={() => onSelect(p)}>
      <span className="pick-rank">{p.rank}</span>
      <TeamLogo team={p.pick} size={28} />
      <div className="pick-main">
        <div className="pick-line">
          <strong>
            {p.pick.school} {line(p.open_line)}
          </strong>{' '}
          <Move p={p} />
        </div>
        <div className="pick-sub muted">
          {where} {p.opponent.school}
          {score && ` · ${score}`}
          {moved && ` · ${p.completed ? 'closed' : 'now'} ${line(p.current_line)}`}
        </div>
      </div>
      <div className="pick-nums">
        <div className="pick-edge" title="Estimated chance of covering at the opening line">
          {fmtConf(p.p_cover)}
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
  const moves = data?.line_moves || {}
  const rule = data?.rule || { min_p: 0.55, max_picks: 5 }
  const check = data?.selector_check
  const bowls = slate?.season_type === 'postseason'
  const btMoves = moves.season_brain_trust

  if (!picks.length) {
    return (
      <div className="picks-empty muted">
        No opening lines yet for {slate ? `${slate.season} ${slate.label.toLowerCase()}` : 'the next slate'}. Picks are
        made as soon as the books open.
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
              {slate.season}: {fmtRecord(rec.season_brain_trust)}
              {fmtPct(rec.season_brain_trust)}
              {btMoves?.n > 0 && ` · line moved our way ${Math.round(btMoves.our_way * 100)}%`}
            </div>
          </div>
        </div>
        {top.length > 0 ? (
          <ol className="pick-list">
            {top.map((p) => (
              <PickRow key={p.game_id} p={p} onSelect={onSelect} />
            ))}
          </ol>
        ) : (
          <p className="bt-none muted">
            No game clears the bar {bowls ? 'yet' : 'this week'}. The Brain Trust only picks when the estimated chance of
            covering at the opening line is {Math.round(rule.min_p * 100)}% or better.
          </p>
        )}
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
        Every pick is made once, at the sportsbook's opening line, and graded against it. The percentage is the
        estimated chance of covering at that line, from a model of how far lines tend to move toward our side before
        kickoff. Brain Trust picks are the up to {rule.max_picks} games at {Math.round(rule.min_p * 100)}% or better.
        ▲/▼ shows how far the line has moved toward or against a pick since it opened. Tap a game to load it into the
        matchup tool.
        {check?.check?.brain_trust?.vs_opener?.win_pct != null && (
          <>
            {' '}
            Tested on {check.check_seasons.join('–')} after fitting on {check.fit_seasons[0]}–
            {check.fit_seasons[check.fit_seasons.length - 1]}: Brain Trust picks went {fmtRecord(check.check.brain_trust.vs_opener)}
            {fmtPct(check.check.brain_trust.vs_opener)} against the opener, with the line moving our way{' '}
            {Math.round(check.check.brain_trust.moved_our_way * 100)}% of the time. Breaking even at standard -110 odds
            takes 52.4%.
          </>
        )}{' '}
        For entertainment purposes.
      </p>
    </div>
  )
}
