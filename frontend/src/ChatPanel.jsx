import { useEffect, useRef, useState } from 'react'
import { sendChat } from './api'
import './ChatPanel.css'

const EXAMPLES = [
  '오늘 밤 별이 보고 싶어',
  '혼자서 안개 자욱한 경치를 느끼고 싶어',
  '내일 비 오는 날 빗소리 들으며 쉬고 싶어',
  '눈 오는 날 눈 구경하고 싶어, 차로 1시간',
  '노을 보러 가고 싶어',
]
const GRADE_TONE = { '매우 좋음': 'great', 좋음: 'good', 보통: 'ok', 나쁨: 'bad' }

// AI 가 해석한 조건은 하나씩 뺄 수 있다(✕). 빼면 같은 날짜·출발지로 남은 조건만 다시 찾는다.
function Understood({ items, context, onAsk }) {
  if (!items?.length) return null
  const redo = (item) => onAsk(`'${item.label.replace('피함: ', '')}' 빼고 다시 찾기`, {
    spec: item.spec_without, visit_date: context.visit_date, location: context.location, travel_time_minutes: context.travel_time_minutes,
  })
  return (
    <div className="chat-understood" aria-label="이해한 내용">
      <span className="chat-understood-title">이렇게 이해했어요</span>
      <div>
        {items.map((item, index) => (
          <em key={`${item.field}-${index}`} className={item.assumed ? 'assumed' : ''}>
            {item.label}
            {item.hint && <small>{item.hint}</small>}
            {item.field === 'quality' && item.spec_without && (
              <button type="button" className="chat-chip-x" onClick={() => redo(item)} aria-label={`${item.label} 조건 빼고 다시 찾기`}>×</button>
            )}
          </em>
        ))}
      </div>
    </div>
  )
}

function SpotCard({ spot, rank, onOpen }) {
  const reason = spot.score_reasons?.[0]
  return (
    <li>
      <button type="button" className="chat-spot" onClick={() => onOpen(spot)}>
        <span className="chat-spot-rank">{rank}</span>
        <span className="chat-spot-main">
          <strong>{spot.emoji} {spot.name}</strong>
          <small>{spot.area} · 차로 약 {spot.estimated_drive_minutes}분</small>
          {reason && <span className="chat-spot-reason">{reason}</span>}
        </span>
        {spot.grade && <span className={`chat-grade ${GRADE_TONE[spot.grade] ?? 'ok'}`}>{spot.grade}</span>}
      </button>
    </li>
  )
}

// 제목이 근거 내용과 어긋나지 않게: 좋은 곳이면 '좋은 점', 보통이면 '판단 근거', 안 좋으면 '이유'
function explainTitle(data) {
  if (data.verdict === 'poor') return '왜 그런가요?'
  const top = data.recommendations?.[0]?.grade
  return top === '보통' ? '이렇게 판단했어요' : '이런 점이 좋아요'
}

function Answer({ data, onAsk, onOpen }) {
  return (
    <div className={`chat-bubble assistant ${data.verdict}`}>
      <Understood items={data.understood} context={data.context} onAsk={onAsk} />
      <p className="chat-message">{data.message}</p>
      {data.explanation?.length > 0 && (
        <div className="chat-explain">
          <strong>{explainTitle(data)}</strong>
          {data.weather?.forecast_window && (
            <small className="chat-window">{data.weather.forecast_window}{data.weather.forecast_window.includes('샘플') ? '' : ' 예보 기준'}</small>
          )}
          <ul>{data.explanation.map((line) => <li key={line}>{line}</li>)}</ul>
        </div>
      )}
      {data.recommendations?.length > 0 && (
        <ol className="chat-spots" aria-label="추천 장소">
          {data.recommendations.map((spot, index) => <SpotCard key={spot.id} spot={spot} rank={index + 1} onOpen={(item) => onOpen(item, data.context)} />)}
        </ol>
      )}
      {data.notes?.length > 0 && <ul className="chat-notes">{data.notes.map((note) => <li key={note}>{note}</li>)}</ul>}
      {data.suggestions?.length > 0 && (
        <div className="chat-chips">
          {data.suggestions.map((item) => <button key={item.label} type="button" onClick={() => onAsk(item.message, item.overrides)}>{item.label}</button>)}
        </div>
      )}
    </div>
  )
}

export default function ChatPanel({ onOpenSpot }) {
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [messages, setMessages] = useState([])
  const bodyRef = useRef(null)

  useEffect(() => {
    if (bodyRef.current) bodyRef.current.scrollTop = bodyRef.current.scrollHeight
  }, [messages, busy, open])

  async function ask(message, overrides) {
    const clean = message.trim()
    if (!clean || busy) return
    setText('')
    setMessages((items) => [...items, { role: 'user', text: clean }])
    setBusy(true)
    try {
      const data = await sendChat(clean, overrides)
      setMessages((items) => [...items, { role: 'assistant', data }])
    } catch {
      setMessages((items) => [...items, { role: 'assistant', error: true }])
    } finally {
      setBusy(false)
    }
  }

  function openSpot(spot, context) {
    setOpen(false)
    onOpenSpot(spot, context)
  }

  return (
    <div className="chat-root">
      {open && (
        <section className="chat-panel" role="dialog" aria-label="날씨 취향 채팅">
          <header>
            <div><strong>기분 가는 대로 물어보세요</strong><small>날씨·풍경 취향을 말하면 골라드려요</small></div>
            <button type="button" onClick={() => setOpen(false)} aria-label="채팅 닫기">×</button>
          </header>
          <div className="chat-body" ref={bodyRef}>
            <div className="chat-bubble assistant intro">
              <p className="chat-message">어떤 날씨와 풍경을 원하세요? 날짜, 출발 지역, 이동시간도 함께 말씀해 주시면 더 잘 찾아요.</p>
              <div className="chat-chips">
                {EXAMPLES.map((example) => <button key={example} type="button" onClick={() => ask(example)}>{example}</button>)}
              </div>
            </div>
            {messages.map((item, index) => item.role === 'user'
              ? <div key={index} className="chat-bubble user">{item.text}</div>
              : item.error
                ? <div key={index} className="chat-bubble assistant error"><p className="chat-message">지금은 답을 가져오지 못했어요. 잠시 뒤 다시 물어봐 주세요.</p></div>
                : <Answer key={index} data={item.data} onAsk={ask} onOpen={openSpot} />)}
            {busy && <div className="chat-bubble assistant typing" role="status" aria-live="polite">예보를 살펴보는 중이에요<span className="dots"><i /><i /><i /></span></div>}
          </div>
          <form onSubmit={(event) => { event.preventDefault(); ask(text) }}>
            <input value={text} onChange={(event) => setText(event.target.value)} placeholder="예) 오늘 밤 별 보고 싶어, 차로 1시간" maxLength={200} aria-label="질문 입력" />
            <button type="submit" disabled={busy || !text.trim()}>보내기</button>
          </form>
        </section>
      )}
      {!open && <button type="button" className="chat-fab" onClick={() => setOpen(true)} aria-label="날씨 취향 채팅 열기"><span aria-hidden="true">💬</span>기분 가는 대로</button>}
    </div>
  )
}
