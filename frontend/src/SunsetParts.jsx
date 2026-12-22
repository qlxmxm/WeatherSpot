import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { getAdminStats, triggerCollection } from './api'

const RATINGS = [
  { id: 'bad', label: '별로' },
  { id: 'ok', label: '보통' },
  { id: 'good', label: '좋았음' },
]
const SLOT_LABELS = { morning: '오전', afternoon: '오후', pre_sunset: '일몰 2시간 전' }
const STATUS_LABELS = { success: '성공', partial: '일부 실패', failed: '실패', running: '진행 중' }

function fact(value) {
  return value === '미확인' || value == null ? <em className="fact-unknown">미확인</em> : value
}

export function PlaceFacts({ spot }) {
  if (spot.parking == null) return null
  const view = spot.west_openness ? `${'●'.repeat(spot.west_openness)}${'○'.repeat(5 - spot.west_openness)}` : null
  return (
    <div className="place-facts" aria-label="장소 확인 정보">
      <dl>
        <div><dt>서쪽 시야</dt><dd>{view ? <span title={`${spot.west_openness}/5`}>{view}</span> : <em className="fact-unknown">미평가</em>}</dd></div>
        <div><dt>주차</dt><dd>{fact(spot.parking)}</dd></div>
        <div><dt>화장실</dt><dd>{fact(spot.toilet)}</dd></div>
        <div><dt>차박</dt><dd>{fact(spot.car_camping)}</dd></div>
      </dl>
      <span className={`verify-mark ${spot.verified ? 'is-verified' : ''}`}>{spot.verified ? `현장 확인 ${spot.verified_at ?? ''}` : '현장 확인 전 · 출발 전 직접 확인해 주세요'}</span>
    </div>
  )
}

export function SunsetTimes({ spot }) {
  if (!spot.grade || (!spot.golden_start && !spot.sunset_time)) return null  // 노을 외 테마에는 노을 시각이 없다
  return (
    <div className="sunset-times" aria-label="노을 시간">
      <div><span>골든아워</span><strong>{spot.golden_start ?? '—'}</strong></div>
      <div><span>일몰</span><strong>{spot.sunset_time ?? '—'}</strong></div>
      <div><span>여운 끝</span><strong>{spot.afterglow_end ?? '—'}</strong></div>
    </div>
  )
}

export function FeedbackBar({ spot, current, onRate, busy }) {
  return (
    <div className="feedback-bar">
      <span className="feedback-question">{current ? '오늘 노을 평가' : '다녀오셨나요? 오늘 노을은'}</span>
      <div className="feedback-buttons" role="group" aria-label={`${spot.name} 노을 평가`}>
        {RATINGS.map((item) => <button key={item.id} type="button" disabled={busy} aria-pressed={current?.rating === item.id} className={current?.rating === item.id ? 'selected' : ''} onClick={() => onRate(spot, item.id)}>{item.label}</button>)}
      </div>
      {current && <span className="feedback-saved">저장됨 · 그날 예측 {current.predicted_grade ?? '기록 없음'}</span>}
    </div>
  )
}

function Rate({ value }) {
  return value == null ? <b>—</b> : <b>{value}<small>%</small></b>
}

export function AdminPanel() {
  const queryClient = useQueryClient()
  const [days, setDays] = useState(14)
  const [message, setMessage] = useState('')
  const stats = useQuery({ queryKey: ['admin-stats', days], queryFn: () => getAdminStats(days), refetchInterval: 60_000 })

  async function collectNow() {
    setMessage('')
    try {
      const result = await triggerCollection()
      setMessage(`수집을 시작했어요 (${result.slot}). 잠시 뒤 새로고침돼요.`)
      setTimeout(() => queryClient.invalidateQueries({ queryKey: ['admin-stats'] }), 8000)
    } catch (error) {
      setMessage(error.response?.data?.detail ?? '수집을 시작하지 못했어요.')
    }
  }

  const data = stats.data
  return (
    <section className="admin-panel" id="admin" aria-label="관리자 통계">
      <div className="admin-heading">
        <div><div className="eyebrow muted">OPERATIONS</div><h2>운영 <em>현황</em></h2></div>
        <div className="admin-actions">
          <select value={days} onChange={(event) => setDays(Number(event.target.value))} aria-label="통계 기간"><option value={7}>최근 7일</option><option value={14}>최근 14일</option><option value={30}>최근 30일</option></select>
          <button type="button" onClick={collectNow}>지금 수집</button>
        </div>
      </div>
      {message && <p className="admin-message">{message}</p>}
      {stats.isLoading && <p className="admin-message">통계를 불러오는 중…</p>}
      {stats.isError && <p className="admin-message modal-error">{stats.error.response?.data?.detail ?? '통계를 불러오지 못했어요.'}</p>}
      {data && <>
        <div className="admin-cards">
          <article><span>수집 성공률</span><Rate value={data.collection.success_rate} /><p>{data.collection.runs}회 · 자동 수집 {data.collector_enabled ? '켜짐' : '꺼짐'}</p></article>
          <article><span>피드백 적중률</span><Rate value={data.feedback.hit_rate} /><p>예측 있는 피드백 {data.feedback.with_prediction} / 전체 {data.feedback.total}</p></article>
          <article><span>watsonx 오늘</span><b>{data.ai.used_today}<small> / {data.ai.daily_limit}</small></b><p>{data.ai.configured ? `캐시 ${data.ai.today.cache_hit ?? 0} · 상한 초과 ${data.ai.today.limited ?? 0} · 이번 달 ${data.ai.tokens_month} 토큰` : '꺼짐 (로컬 RAG만 사용)'}</p></article>
          <article><span>현장 확인 장소</span><b>{data.places.verified}<small> / {data.places.curated}</small></b><p>미확인 {data.places.unverified.length}곳</p></article>
        </div>
        <div className="admin-tables">
          <div>
            <h3>등급별 적중</h3>
            {Object.keys(data.feedback.by_grade).length === 0 ? <p className="admin-empty">아직 예측이 기록된 피드백이 없어요.</p> : <table><thead><tr><th>예측</th><th>수</th><th>좋았음</th><th>보통</th><th>별로</th><th>적중</th></tr></thead><tbody>{Object.entries(data.feedback.by_grade).map(([grade, row]) => <tr key={grade}><td>{grade}</td><td>{row.count}</td><td>{row.good}</td><td>{row.ok}</td><td>{row.bad}</td><td>{row.hit_rate}%</td></tr>)}</tbody></table>}
            <p className="admin-note">{data.feedback.rule}</p>
          </div>
          <div>
            <h3>최근 수집</h3>
            {data.collection.recent.length === 0 ? <p className="admin-empty">아직 수집 기록이 없어요.</p> : <table><thead><tr><th>날짜</th><th>회차</th><th>결과</th><th>성공</th></tr></thead><tbody>{data.collection.recent.map((run) => <tr key={`${run.run_date}-${run.slot}`} title={run.error ?? ''}><td>{run.run_date.slice(5)}</td><td>{SLOT_LABELS[run.slot] ?? '수동'}</td><td className={`run-${run.status}`}>{STATUS_LABELS[run.status] ?? run.status}</td><td>{run.places_ok}/{run.places_total}</td></tr>)}</tbody></table>}
          </div>
        </div>
        <p className="admin-note">{data.ai.note}</p>
      </>}
    </section>
  )
}
