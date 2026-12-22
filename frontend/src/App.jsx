import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CircleMarker, MapContainer, Popup, TileLayer } from 'react-leaflet'
import 'leaflet/dist/leaflet.css'
import { addFavorite, getFavoritePlaces, getLocations, getMe, getMyFeedback, getPlaceDetail, getPlaces, getRecommendations, loginAccount, registerAccount, removeFavorite, submitFeedback } from './api'
import { AdminPanel, FeedbackBar, PlaceFacts, SunsetTimes } from './SunsetParts'
import './App.css'
import './AppExtras.css'
import ChatPanel from './ChatPanel'

const themes = [
  { id: 'all', label: '전체 추천', icon: '✳' },
  { id: 'drive', label: '드라이브', icon: '↗' },
  { id: 'picnic', label: '피크닉', icon: '▧' },
  { id: 'sunset', label: '노을', icon: '◒' },
  { id: 'stargazing', label: '별멍', icon: '☾' },
  { id: 'walk', label: '산책', icon: '⌁' },
  { id: 'photo', label: '사진', icon: '▣' },
  { id: 'car_camping', label: '차박', icon: '⌂' },
  { id: 'fog', label: '안개', icon: '≋' },
  { id: 'clear_sky', label: '맑은 하늘', icon: '○' },
  { id: 'rain', label: '비 오는 날', icon: '☂' },
  { id: 'snow', label: '눈 오는 날', icon: '❄' },
  { id: 'sunrise', label: '일출', icon: '◓' },
  { id: 'moonlight', label: '달 구경', icon: '☾' },
  { id: 'cloudscape', label: '구름 구경', icon: '☁' },
  { id: 'mild_walk', label: '포근한 산책', icon: '☘' },
]
const defaultLocations = [
  { id: 'city-hall', label: '시청' },
  { id: 'hongdae', label: '홍대입구' },
  { id: 'gangnam', label: '강남역' },
  { id: 'jamsil', label: '잠실역' },
]
const apiBaseUrl = import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:8000'
const mapTileUrl = import.meta.env.VITE_OSM_TILE_URL ?? `${apiBaseUrl.replace(/\/$/, '')}/api/map-tiles/{z}/{x}/{y}.png`
function localDateValue(value = new Date()) {
  const local = new Date(value.getTime() - value.getTimezoneOffset() * 60_000)
  return local.toISOString().slice(0, 10)
}
const maxVisitDate = localDateValue(new Date(Date.now() + 15 * 24 * 60 * 60_000))
function commonsPhoto(file, creator, license, licenseUrl) {
  const filePath = encodeURIComponent(file)
  const filePage = `https://commons.wikimedia.org/wiki/File:${filePath.replace(/%20/g, '_')}`
  return {
    url: `https://commons.wikimedia.org/wiki/Special:FilePath/${filePath}?width=960`,
    page: filePage,
    title: file,
    creator,
    license,
    licenseUrl,
  }
}

const placePhotos = {
  'seoul-forest': commonsPhoto('Seoul Forest 서울숲.jpg', 'Christian Bolz', 'CC BY-SA 4.0', 'https://creativecommons.org/licenses/by-sa/4.0/'),
  eungbong: commonsPhoto('View from Eungbongsan.jpg', 'Taewangkorea', 'CC BY-SA 4.0', 'https://creativecommons.org/licenses/by-sa/4.0/'),
  'seoul-ro': commonsPhoto('Seoullo 7017 20181122 071934.jpg', 'LERK', 'CC BY-SA 4.0', 'https://creativecommons.org/licenses/by-sa/4.0/'),
  namsan: commonsPhoto('Locks atop Namsan - Seoul, Korea.jpg', 'Daderot', 'Public domain', 'https://commons.wikimedia.org/wiki/Public_domain'),
  banpo: commonsPhoto('Hangang Park (69068419).jpeg', 'Jaeseop An', 'CC BY-SA 3.0', 'https://creativecommons.org/licenses/by-sa/3.0/'),
  seokchon: commonsPhoto('Seokchon Lake Park.jpg', 'Hyeonyoung Lee 21', 'CC BY-SA 4.0', 'https://creativecommons.org/licenses/by-sa/4.0/'),
  'haneul-park': commonsPhoto('Haneul-Park.jpg', 'Vanessaliam', 'CC BY-SA 3.0', 'https://creativecommons.org/licenses/by-sa/3.0/'),
  'yeouido-hanggang': commonsPhoto('여의도에서 서울의 스카이 라인 Seoul Skyline from Hangang Park - panoramio.jpg', 'Bohao Zhao', 'CC BY 3.0', 'https://creativecommons.org/licenses/by/3.0/'),
  'olympic-park': commonsPhoto('Olympic Park Seoul.jpg', 'Silas Low', 'CC BY-SA 4.0', 'https://creativecommons.org/licenses/by-sa/4.0/'),
  'seoul-botanic-park': commonsPhoto('20261023 Seoul Botanic Park 1.jpg', '슐라', 'CC BY-SA 4.0', 'https://creativecommons.org/licenses/by-sa/4.0/'),
  'bukseoul-dreamforest': commonsPhoto('North Seoul dream forest.jpg', 'Sim1992', 'CC BY-SA 3.0', 'https://creativecommons.org/licenses/by-sa/3.0/'),
  'gyeongui-line-forest': commonsPhoto('Yeonnam-dong Gyeongui Line Forest Park (1).jpg', 'Korea Tourism Organization · Lee Bumsu', 'KOGL Type 1', 'https://www.kogl.or.kr/info/license.do?lCode=1'),
  'childrens-grand-park': commonsPhoto('SeoulChildrensGrandPark.JPG', 'Kang Byeong Kee', 'CC BY-SA 3.0', 'https://creativecommons.org/licenses/by-sa/3.0/'),
  'naksan-park': commonsPhoto('Naksan Park 1.jpg', 'Choism97', 'CC BY-SA 4.0', 'https://creativecommons.org/licenses/by-sa/4.0/'),
  'sorae-wetland': commonsPhoto('소래습지생태공원 갈대밭.jpg', 'Narubaru7', 'CC BY 4.0', 'https://creativecommons.org/licenses/by/4.0/'),
  'gungpyeong-port': commonsPhoto('Gungpyeong Port (9524292812).jpg', 'socialwalker', 'CC BY 2.0', 'https://creativecommons.org/licenses/by/2.0/'),
  'sihwa-narae': commonsPhoto('Sihwa Lake seawall from Sihwanarae service area.jpg', 'Raccoon Dog', 'CC BY-SA 4.0', 'https://creativecommons.org/licenses/by-sa/4.0/'),
  eurwangni: commonsPhoto('Eurwangni Beach, Incheon (인천 을왕리 해수욕장) - panoramio.jpg', '골뱅이', 'CC BY-SA 3.0', 'https://creativecommons.org/licenses/by-sa/3.0/'),
  'seonyudo-park': commonsPhoto('Seonyudo Park - historical - 2005 June 6 various - 03.jpg', 'Nesnad', 'CC BY 4.0', 'https://creativecommons.org/licenses/by/4.0/'),
  'wangsan-beach': commonsPhoto('Wangsan Beach, near Incheon Airport.jpg', 'Ken Eckert', 'CC BY-SA 4.0', 'https://creativecommons.org/licenses/by-sa/4.0/'),
  jebudo: commonsPhoto('Jebudo Island.jpg', 'Lee Hyungchan', 'KOGL Type 1', 'https://www.kogl.or.kr/info/licenseType1.do'),
  'oido-lighthouse': commonsPhoto('Red Lighthouse Oido.jpg', 'VaneTrz20', 'CC0 1.0', 'https://creativecommons.org/publicdomain/zero/1.0/'),
  'bangamoeri-beach': commonsPhoto('Seagulls over Bangameori Beach in Ansan, South Korea.jpg', 'VN.NguyenDucDuy', 'CC BY-SA 4.0', 'https://creativecommons.org/licenses/by-sa/4.0/'),
  'baegot-hanul-park': commonsPhoto('Siheung City Baegot Haesongsimni-ro Road 20251128 (01).jpg', 'Treeinkr', 'CC BY-SA 4.0', 'https://creativecommons.org/licenses/by-sa/4.0/'),
  'nodeul-island': commonsPhoto('Nodeulseom (14005438206).jpg', 'travel oriented', 'CC BY-SA 2.0', 'https://creativecommons.org/licenses/by-sa/2.0/'),
  aegibong: commonsPhoto('The view of North Korea from Aegibong Observatory 2.jpg', 'Motoko C. K.', 'CC BY 4.0', 'https://creativecommons.org/licenses/by/4.0/'),
}

function PlacePhoto({ spot, className }) {
  const [failed, setFailed] = useState(false)
  const photo = placePhotos[spot.id]
  if (!photo || failed) return <span className={`${className}-fallback`}>{spot.emoji}</span>
  return <img className={className} src={photo.url} alt={`${spot.name} 현장 사진`} loading="lazy" onError={() => setFailed(true)} />
}

function formatObservedAt(value) {
  if (!value) return null
  const normalized = /[zZ]|[+-]\d{2}:\d{2}$/.test(value) ? value : `${value}+09:00`
  const parsed = new Date(normalized)
  if (Number.isNaN(parsed.getTime())) return null
  return new Intl.DateTimeFormat('ko-KR', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Seoul' }).format(parsed)
}

function App() {
  const queryClient = useQueryClient()
  // MVP 는 노을 테마. 서해 명소까지 닿도록 기본 반경·이동시간을 넓게 잡는다.
  const [theme, setTheme] = useState('sunset')
  const [customSpec, setCustomSpec] = useState(null) // theme === 'custom' 일 때 채팅이 해석한 조건 조합
  const [location, setLocation] = useState('city-hall')
  const [radius, setRadius] = useState(60)
  const [visitDate, setVisitDate] = useState(() => localDateValue())
  const [travelTimeMinutes, setTravelTimeMinutes] = useState(180)
  const [showAdmin, setShowAdmin] = useState(false)
  const [feedbackBusy, setFeedbackBusy] = useState(false)
  const [feedbackError, setFeedbackError] = useState('')
  const [session, setSession] = useState(() => {
    try { return JSON.parse(localStorage.getItem('weather-spot-session') || 'null') } catch { return null }
  })
  const [authOpen, setAuthOpen] = useState(false)
  const [authMode, setAuthMode] = useState('login')
  const [authEmail, setAuthEmail] = useState('')
  const [authPassword, setAuthPassword] = useState('')
  const [authError, setAuthError] = useState('')
  const [authBusy, setAuthBusy] = useState(false)
  const [showSaved, setShowSaved] = useState(false)
  const [selectedSpot, setSelectedSpot] = useState(null)

  const recommendationQuery = useQuery({
    queryKey: ['recommendations', theme, customSpec, location, radius, visitDate, travelTimeMinutes],
    queryFn: () => getRecommendations({ theme, location, radius, visitDate, travelTimeMinutes, spec: customSpec }),
    refetchInterval: 15 * 60_000,
    refetchIntervalInBackground: false,
  })
  const placesQuery = useQuery({ queryKey: ['places'], queryFn: getPlaces, staleTime: 5 * 60_000 })
  const locationsQuery = useQuery({ queryKey: ['locations'], queryFn: getLocations, staleTime: Infinity })
  const detailQuery = useQuery({
    queryKey: ['place', selectedSpot?.id, visitDate, theme, customSpec, location, travelTimeMinutes],
    queryFn: () => getPlaceDetail(selectedSpot.id, { visitDate, theme, location, travelTimeMinutes, spec: customSpec }),
    enabled: Boolean(selectedSpot),
    staleTime: 15 * 60_000,
  })
  const favoritesQuery = useQuery({ queryKey: ['favorites', session?.user?.id], queryFn: getFavoritePlaces, enabled: Boolean(session?.access_token) })
  const savedIds = favoritesQuery.data?.map((place) => place.id) ?? []
  const today = localDateValue()
  const canRate = theme === 'sunset' && visitDate === today
  const meQuery = useQuery({ queryKey: ['me', session?.user?.id], queryFn: getMe, enabled: Boolean(session?.access_token), staleTime: 5 * 60_000 })
  const isAdmin = Boolean(meQuery.data?.is_admin)
  const feedbackQuery = useQuery({ queryKey: ['feedback', session?.user?.id, visitDate], queryFn: () => getMyFeedback(visitDate), enabled: Boolean(session?.access_token) && canRate })
  const feedbackByPlace = Object.fromEntries((feedbackQuery.data ?? []).map((item) => [item.place_id, item]))

  const data = recommendationQuery.data
  const weather = data?.weather
  const observedTime = formatObservedAt(weather?.observed_at)
  const weatherNote = weather?.source === 'open-meteo'
    ? `${data?.visit_date ?? visitDate} 예보 · ${weather.forecast_window ?? observedTime ?? ''} · Open-Meteo${weather.is_stale ? ' · 오래된 캐시' : ''}`
    : `${data?.visit_date ?? visitDate} · 샘플 예보 · 실시간 관측 없음`
  const loading = recommendationQuery.isLoading
  const weatherValue = (value, suffix = '') => value == null ? '—' : <>{value}<small>{suffix}</small></>
  const error = recommendationQuery.isError ? 'API 서버에 연결할 수 없어요. FastAPI 서버가 실행 중인지 확인해 주세요.' : ''
  const activeError = showSaved ? (favoritesQuery.isError ? '저장한 장소를 불러오지 못했어요. 로그인 상태와 API 연결을 확인해 주세요.' : '') : error
  const activeRefetch = showSaved ? favoritesQuery.refetch : recommendationQuery.refetch
  const activeFetching = showSaved ? favoritesQuery.isFetching : recommendationQuery.isFetching
  const savedLoading = placesQuery.isLoading || favoritesQuery.isLoading
  const allPlaces = placesQuery.data ?? []
  const placesLoading = placesQuery.isLoading
  const locations = locationsQuery.data?.length ? locationsQuery.data : defaultLocations
  const mapLocation = locations.find((item) => item.id === location) ?? { latitude: 37.5665, longitude: 126.978 }
  const detail = detailQuery.data
  const detailLoading = detailQuery.isLoading
  const detailError = detailQuery.isError ? '상세 정보를 불러오지 못했어요. API 서버 연결을 확인해 주세요.' : ''

  useEffect(() => {
    if (session?.access_token) {
      localStorage.setItem('weather-spot-token', session.access_token)
      localStorage.setItem('weather-spot-session', JSON.stringify(session))
    } else {
      localStorage.removeItem('weather-spot-token')
      localStorage.removeItem('weather-spot-session')
    }
  }, [session])

  useEffect(() => {
    if (favoritesQuery.error?.response?.status === 401) {
      setSession(null)
      setShowSaved(false)
    }
  }, [favoritesQuery.error])

  useEffect(() => {
    if (!selectedSpot) return undefined
    const closeOnEscape = (event) => {
      if (event.key === 'Escape') setSelectedSpot(null)
    }
    window.addEventListener('keydown', closeOnEscape)
    return () => window.removeEventListener('keydown', closeOnEscape)
  }, [selectedSpot])

  // 채팅이 이해한 조건(테마·날짜·출발지·이동시간)으로 화면을 맞추고, 눌린 장소의 상세를 연다.
  function openFromChat(spot, context) {
    setShowSaved(false)
    setTheme(context.theme)
    setCustomSpec(context.spec ?? null)
    setLocation(context.location)
    setVisitDate(context.visit_date)
    setTravelTimeMinutes(context.travel_time_minutes)
    setRadius(context.radius_km)
    setSelectedSpot(spot)
  }

  function toggleSaved(id) {
    if (!session) {
      setAuthMode('login')
      setAuthOpen(true)
      setAuthError('장소를 계정에 저장하려면 로그인해 주세요.')
      return
    }
    const change = savedIds.includes(id) ? removeFavorite(id) : addFavorite(id)
    change.then(() => queryClient.invalidateQueries({ queryKey: ['favorites', session.user.id] })).catch((requestError) => {
      setAuthError(requestError.response?.data?.detail ?? '저장 상태를 변경하지 못했습니다.')
      if (requestError.response?.status === 401) setSession(null)
    })
  }

  async function submitAuth(event) {
    event.preventDefault()
    setAuthBusy(true)
    setAuthError('')
    try {
      const request = authMode === 'login' ? loginAccount : registerAccount
      const result = await request({ email: authEmail, password: authPassword })
      localStorage.setItem('weather-spot-token', result.access_token)
      setSession(result)
      setAuthPassword('')
      setAuthOpen(false)
      setShowSaved(true)
    } catch (requestError) {
      setAuthError(requestError.response?.data?.detail ?? '요청을 처리하지 못했습니다. 입력값을 확인해 주세요.')
    } finally {
      setAuthBusy(false)
    }
  }

  async function rateSunset(spot, rating) {
    setFeedbackError('')
    if (!session) {
      setAuthMode('login')
      setAuthOpen(true)
      setAuthError('노을 평가는 로그인 후 남길 수 있어요.')
      return
    }
    setFeedbackBusy(true)
    try {
      await submitFeedback({ place_id: spot.id, visit_date: visitDate, rating })
      await queryClient.invalidateQueries({ queryKey: ['feedback', session.user.id] })
    } catch (requestError) {
      if (requestError.response?.status === 401) setSession(null)
      setFeedbackError(requestError.response?.data?.detail ?? '평가를 저장하지 못했어요.')
    } finally {
      setFeedbackBusy(false)
    }
  }

  function openDetail(spot) {
    setSelectedSpot(spot)
  }

  const shownSpots = showSaved ? allPlaces.filter((place) => savedIds.includes(place.id)) : (data?.recommendations ?? [])

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="#top" aria-label="Weather Spot 홈">
          <span className="brand-mark">w.</span>
          <span>weather spot</span>
        </a>
        <nav className="main-nav" aria-label="주 메뉴">
          <a className="active" href="#recommendations">장소 추천</a>
          <a href="#how-it-works">서비스 소개</a>
          {isAdmin && <a href="#admin" className={showAdmin ? 'active' : ''} onClick={() => setShowAdmin((current) => !current)}>운영 현황</a>}
        </nav>
        {session ? <button className="auth-trigger" type="button" onClick={() => { setSession(null); setShowSaved(false); setShowAdmin(false) }}>{session.user.email} · 로그아웃</button> : <button className="auth-trigger" type="button" onClick={() => { setAuthMode("login"); setAuthOpen(true); setAuthError("") }}>로그인</button>}
        <div className="header-actions"><button className={`saved-count ${showSaved ? 'active' : ''}`} aria-label={`저장한 장소 ${savedIds.length}개`} aria-pressed={showSaved} onClick={() => setShowSaved((current) => !current)} type="button">♡ <b>{savedIds.length}</b></button><label className="location-chip"><span className="location-label">출발</span><select aria-label="출발 지역" value={location} onChange={(event) => setLocation(event.target.value)}>{locations.map((item) => <option key={item.id} value={item.id}>서울 · {item.label}</option>)}</select><span className="chevron">⌄</span></label></div>
      </header>

      <main id="top">
        <section className="hero">
          <div className="hero-copy">
            <div className="eyebrow"><span className="eyebrow-dot" /> 골든아워 &amp; 뷰포인트 파인더</div>
            <h1>날씨와 취향,<br /><em>어디로 가볼까요?</em></h1>
            <p className="hero-subtitle">출발 지역, 방문 날짜, 이동 시간과 테마를 고르면 날씨에 맞는 장소를 찾아드려요.</p>
            <a className="scroll-link" href="#recommendations"><span>↓</span> 오늘의 추천 보기</a>
          </div>
          <div className="hero-art" aria-label="맑은 날 산과 호수 풍경">
            <div className="sun-glow" />
            <div className="sun-disc" />
            <div className="cloud cloud-one" /><div className="cloud cloud-two" />
            <div className="mountain mountain-back" />
            <div className="mountain mountain-front" />
            <div className="lake" />
            <div className="art-caption"><span>SEOUL · {locations.find((item) => item.id === location)?.label ?? '서울'}</span><b>선택한 날짜의 빛을 따라</b></div>
            <div className="art-weather"><span>☀</span><strong>{data?.weather?.temperature == null ? '—' : `${data.weather.temperature}°`}</strong><small>{data?.weather?.condition ?? '날씨 확인 중'}</small></div>
          </div>
          <div className="hero-index">01 <i /> 04</div>
        </section>

        <section className="weather-strip" aria-label="현재 날씨">
          <div className="weather-place"><span className="weather-icon">☀</span><div><span className="label">선택한 날 · {data?.weather?.city ?? '서울'}</span><strong>{data?.weather?.condition ?? '예보 확인 중'}</strong></div></div>
          <div className="weather-stat"><span className="label">기온</span><strong>{weatherValue(data?.weather?.temperature, '°C')}</strong></div>
          <div className="weather-stat"><span className="label">강수 확률</span><strong>{weatherValue(data?.weather?.rain_probability, '%')}</strong></div>
          <div className="weather-stat"><span className="label">바람</span><strong>{weatherValue(data?.weather?.wind_speed, 'm/s')}</strong></div>
          <div className="weather-sunset"><span className="sunset-icon">◔</span><div><span className="label">선택 날짜 일몰</span><strong>{data?.weather?.sunset ?? '—'}</strong></div></div>
          <span className="weather-note">{weatherNote}</span>
        </section>

        <section className="recommend-section" id="recommendations">
          <div className="section-heading">
            <div><div className="eyebrow muted">{showSaved ? 'YOUR COLLECTION' : 'TOP 3 · WEATHER + TRAVEL TIME'}</div><h2>{showSaved ? <>내가 저장한 <em>스팟</em></> : <>날짜와 취향으로 찾는 <em>추천 스팟</em></>}</h2></div>
            <p>{showSaved ? <>마음에 담아둔 장소를<br />다시 살펴보세요.</> : <>방문 날짜와 이동 한도를 정하면<br />날씨에 맞는 TOP 3를 골라드려요.</>}</p>
          </div>
          {!showSaved && <div className="theme-row" role="group" aria-label="추천 테마 선택">
            {theme === 'custom' && <button className="theme-button selected" type="button" aria-pressed="true"><span>✨</span>내 취향 조건</button>}
            {themes.map((item) => <button key={item.id} className={`theme-button ${theme === item.id ? 'selected' : ''}`} onClick={() => setTheme(item.id)} type="button" aria-pressed={theme === item.id}><span>{item.icon}</span>{item.label}</button>)}
          </div>}
          {!showSaved && <div className="trip-controls" aria-label="방문 조건">
            <label><span>방문 날짜</span><input type="date" value={visitDate} min={localDateValue()} max={maxVisitDate} onChange={(event) => setVisitDate(event.target.value)} /></label>
            <label><span>최대 편도 이동시간</span><select value={travelTimeMinutes} onChange={(event) => setTravelTimeMinutes(Number(event.target.value))}><option value={30}>30분</option><option value={60}>1시간</option><option value={90}>1시간 30분</option><option value={120}>2시간</option><option value={180}>3시간</option><option value={240}>4시간</option><option value={300}>5시간</option></select></label>
            <label><span>검색 반경</span><select value={radius} onChange={(event) => setRadius(Number(event.target.value))}><option value={5}>5 km</option><option value={10}>10 km</option><option value={15}>15 km</option><option value={25}>25 km</option><option value={40}>40 km</option><option value={60}>60 km</option><option value={100}>100 km</option></select></label>
            <span className="estimate-note">이동시간은 직선거리 기반 예상값이에요.</span>
          </div>}
          {!showSaved && data && <div className="recommend-insight"><span className="insight-spark">✳</span><p>{data.summary}</p><span className="insight-label">{data.location_label} · 반경 {data.radius_km} km</span></div>}
          {!showSaved && canRate && feedbackError && <div className="error-banner" role="alert"><span>{feedbackError}</span></div>}
          {activeError && <div className="error-banner" role="alert"><span>{activeError}</span><button className="retry-button" type="button" onClick={() => activeRefetch()} disabled={activeFetching}>{activeFetching ? '연결 중…' : '다시 시도'}</button></div>}
          {(showSaved ? savedLoading : loading) && <div className="loading-state">{showSaved ? '저장한 장소를 모으고 있어요…' : '오늘의 장소를 살펴보고 있어요…'}</div>}
          {!(showSaved ? savedLoading : loading) && <div className="spot-grid">
            {shownSpots.map((spot, index) => <article className="spot-card" key={spot.id}>
              <div className={`spot-visual ${spot.color} ${placePhotos[spot.id] ? 'has-photo' : ''}`}>
                <PlacePhoto spot={spot} className="spot-photo" />
                <span className="spot-number">0{index + 1}</span>
                {placePhotos[spot.id] && <div className="spot-photo-credit"><a href={placePhotos[spot.id].page} target="_blank" rel="noreferrer">{placePhotos[spot.id].title}</a> · {placePhotos[spot.id].creator} · 크롭 · <a href={placePhotos[spot.id].licenseUrl} target="_blank" rel="noreferrer">{placePhotos[spot.id].license}</a></div>}
                <span className="spot-kind">{spot.kind}</span>
                <button className={`save-button ${savedIds.includes(spot.id) ? 'is-saved' : ''}`} type="button" aria-label={`${spot.name} ${savedIds.includes(spot.id) ? '저장 취소' : '저장'}`} aria-pressed={savedIds.includes(spot.id)} onClick={() => toggleSaved(spot.id)}>{savedIds.includes(spot.id) ? '♥' : '♡'}</button>
              </div>
              <div className="spot-content">
                <div className="spot-overline">{spot.area}<span>·</span> {spot.distance_km} km {spot.estimated_drive_minutes != null && <><span>·</span> 차로 약 {spot.estimated_drive_minutes}분</>}</div>
                <div className="spot-title-line"><h3>{spot.name}</h3>{spot.grade ? <div className="score grade-badge"><strong style={{ fontSize: '1rem', whiteSpace: 'nowrap' }}>{spot.grade}</strong></div> : typeof spot.score === 'number' ? <div className="score"><strong>{spot.score}</strong><span>점</span></div> : <span className="saved-mark">저장됨</span>}</div>
                {typeof spot.score === 'number' && !spot.grade && <div className="score-caption">선택 날짜·테마 적합도</div>}
                {spot.grade && spot.score_reasons?.[0] && <p className="grade-reason">{spot.score_reasons[0]}</p>}
                <SunsetTimes spot={spot} />
                {spot.tips?.length > 0 && <ul className="score-reasons" aria-label="준비 팁">{spot.tips.map((tip) => <li key={tip}>{tip}</li>)}</ul>}
                {spot.score_reasons?.length > (spot.grade ? 1 : 0) && <ul className="score-reasons" aria-label="추천 점수 근거">{spot.score_reasons.slice(spot.grade ? 1 : 0).map((reason) => <li key={reason}>{reason}</li>)}</ul>}
                <PlaceFacts spot={spot} />
                <p className="spot-description">{spot.description}</p>
                <div className="tag-list">{spot.tags.map((tag) => <span key={tag}>#{tag}</span>)}</div>
                {!showSaved && canRate && spot.grade && <FeedbackBar spot={spot} current={feedbackByPlace[spot.id]} onRate={rateSunset} busy={feedbackBusy} />}
                <button className="detail-link" type="button" aria-label={`${spot.name} 스팟 둘러보기`} onClick={() => openDetail(spot)}>스팟 둘러보기 <span>상세 안내 · 지도 ↗</span></button>
              </div>
            </article>)}
          </div>}
          {!(showSaved ? savedLoading : loading) && shownSpots.some((spot) => spot.latitude != null && spot.longitude != null) && <section className="recommend-map" aria-label="추천 장소 지도">
            <div className="recommend-map-heading"><div><div className="eyebrow muted">FIND YOUR SPOT</div><h3>지도에서 <em>장소 보기</em></h3></div><span>마커를 누르면 장소 상세를 열 수 있어요.</span></div>
            <MapContainer key={`recommendations-${location}-${showSaved}`} center={[mapLocation.latitude, mapLocation.longitude]} zoom={12} scrollWheelZoom={false}>
              <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' url={mapTileUrl} />
              {shownSpots.filter((spot) => spot.latitude != null && spot.longitude != null).map((spot) => <CircleMarker key={spot.id} center={[spot.latitude, spot.longitude]} radius={8} pathOptions={{ color: '#284b3a', fillColor: '#6fa27f', fillOpacity: 0.9 }} eventHandlers={{ click: () => openDetail(spot) }}><Popup><strong>{spot.name}</strong><br /><button className="map-popup-link" type="button" onClick={() => openDetail(spot)}>상세 안내 보기</button></Popup></CircleMarker>)}
            </MapContainer>
          </section>}
          {!(showSaved ? savedLoading : loading) && shownSpots.length === 0 && <div className="loading-state">{showSaved ? (session ? '저장한 장소가 아직 없어요. 추천 카드의 하트를 눌러 저장해 보세요.' : '로그인하면 계정별 저장 장소를 확인할 수 있어요.') : theme === 'car_camping' ? '현재 서울 장소 데이터에는 차박이 허용된 캠핑장이 확인되지 않아 추천을 보류했어요. 공원이나 한강공원을 차박 장소로 대신 표시하지 않습니다.' : '조건에 맞는 장소가 없어요. 이동시간이나 반경을 늘리거나 다른 테마를 선택해 보세요.'}</div>}
        </section>

        {isAdmin && showAdmin && <AdminPanel />}

        <section className="how-section" id="how-it-works">
          <div><div className="eyebrow muted">A LITTLE MORE OUTSIDE</div><h2>날짜와 이동시간을<br /><em>날씨와 함께 살펴요</em></h2></div>
          <div className="how-copy"><p>출발 지역, 방문 날짜, 이동 한도와 테마를 기준으로 예보를 분석해 장소 TOP 3를 추천합니다. 장소 상세에서는 Watsonx.ai와 RAG가 만든 짧은 방문 가이드를 볼 수 있어요.</p><span>날짜별 예보 · 테마 점수 · 장소 데이터 범위 내 추천</span></div>
          <div className="how-stamp">GO<br />OUTSIDE<span>✳</span></div>
        </section>
      </main>
      {selectedSpot && <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setSelectedSpot(null) }}>
        <section className="detail-modal" role="dialog" aria-modal="true" aria-labelledby="detail-title">
          <button className="modal-close" type="button" onClick={() => setSelectedSpot(null)} aria-label="상세 정보 닫기">×</button>
          <div className={`modal-visual ${selectedSpot.color} ${placePhotos[selectedSpot.id] ? 'has-photo' : ''}`}><PlacePhoto spot={selectedSpot} className="modal-photo" /><small>{selectedSpot.kind} · {selectedSpot.area}</small></div>
          {placePhotos[selectedSpot.id] && <div className="modal-photo-credit"><a href={placePhotos[selectedSpot.id].page} target="_blank" rel="noreferrer">{placePhotos[selectedSpot.id].title}</a> · {placePhotos[selectedSpot.id].creator} · 크롭 · <a href={placePhotos[selectedSpot.id].licenseUrl} target="_blank" rel="noreferrer">{placePhotos[selectedSpot.id].license}</a></div>}
          <div className="modal-body">
            <div className="eyebrow muted">YOUR WEATHER SPOT</div><h2 id="detail-title">{selectedSpot.name}</h2>
            {detailLoading && <p className="modal-message">방문 정보를 불러오고 있어요…</p>}
            {detailError && <p className="modal-message modal-error">{detailError}</p>}
            {detail && <>
              {detail.latitude != null && detail.longitude != null && <div className="detail-map">
                <MapContainer key={selectedSpot.id} center={[detail.latitude, detail.longitude]} zoom={14} scrollWheelZoom={false}>
                  <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' url={mapTileUrl} />
                  <CircleMarker center={[detail.latitude, detail.longitude]} radius={8} pathOptions={{ color: '#284b3a', fillColor: '#6fa27f', fillOpacity: 0.9 }}><Popup>{selectedSpot.name}</Popup></CircleMarker>
                </MapContainer>
              </div>}
              <p className="modal-guide">{detail.guide}</p>
              <p className="guide-sources">{detail.guide_source === 'watsonx-rag' ? 'Watsonx.ai · RAG' : 'Local knowledge · RAG'} · {detail.guide_citations.join(', ')}</p>
              <div className="visit-facts"><div><span>방문 날짜 · 테마</span><strong>{detail.visit_date} · {detail.selected_theme === 'custom' ? '내 취향 조건' : themes.find((item) => item.id === detail.selected_theme)?.label ?? '전체 추천'}</strong></div><div><span>추천 방문 시간</span><strong>{detail.best_time}</strong></div><div><span>예상 편도 이동</span><strong>차로 약 {detail.estimated_drive_minutes}분 · 직선거리 기반 참고값</strong></div><div><span>선택 시간대 예보</span><strong>{detail.weather_tip}</strong></div></div>
              <div className="checklist-title">가볍게 챙겨요</div><div className="modal-checklist">{detail.checklist.map((item) => <span key={item}>✓ {item}</span>)}</div>
              <a className="map-link" href={detail.latitude != null && detail.longitude != null ? `https://www.openstreetmap.org/?mlat=${detail.latitude}&mlon=${detail.longitude}#map=16/${detail.latitude}/${detail.longitude}` : `https://www.openstreetmap.org/search?query=${encodeURIComponent(`${selectedSpot.name} 서울`)}`} target="_blank" rel="noreferrer">OpenStreetMap에서 위치 보기 <span>↗</span></a>
            </>}
            <button className={`modal-save ${savedIds.includes(selectedSpot.id) ? 'is-saved' : ''}`} type="button" onClick={() => toggleSaved(selectedSpot.id)}>{savedIds.includes(selectedSpot.id) ? '♥ 저장됨' : '♡ 장소 저장'}</button>
          </div>
        </section>
      </div>}
      {authOpen && <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setAuthOpen(false) }}>
        <section className="auth-modal" role="dialog" aria-modal="true" aria-labelledby="auth-title">
          <button className="modal-close" type="button" onClick={() => setAuthOpen(false)} aria-label="닫기">×</button>
          <div className="eyebrow muted">WEATHER SPOT ACCOUNT</div>
          <h2 id="auth-title">{authMode === "login" ? "로그인" : "회원가입"}</h2>
          <p>저장한 장소를 계정에 보관하고 어디서든 확인하세요.</p>
          <form onSubmit={submitAuth}>
            <label>이메일<input type="email" value={authEmail} onChange={(event) => setAuthEmail(event.target.value)} autoComplete="email" required /></label>
            <label>비밀번호<input type="password" value={authPassword} onChange={(event) => setAuthPassword(event.target.value)} autoComplete={authMode === "login" ? "current-password" : "new-password"} minLength={8} required /></label>
            {authError && <p className="auth-error" role="alert">{authError}</p>}
            <button className="auth-submit" type="submit" disabled={authBusy}>{authBusy ? "처리 중…" : authMode === "login" ? "로그인" : "계정 만들기"}</button>
          </form>
          <button className="auth-switch" type="button" onClick={() => { setAuthMode(authMode === "login" ? "register" : "login"); setAuthError("") }}>{authMode === "login" ? "처음 오셨나요? 회원가입" : "이미 계정이 있나요? 로그인"}</button>
        </section>
      </div>}
      <ChatPanel onOpenSpot={openFromChat} />
      <footer><a className="brand footer-brand" href="#top"><span className="brand-mark">w.</span><span>weather spot</span></a><span>오늘의 날씨가 좋은 이유를 찾아서.</span><a className="data-credit" href="https://open-meteo.com/" target="_blank" rel="noreferrer">Weather data by Open-Meteo</a><a className="data-credit" href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">Map data © OpenStreetMap contributors</a><span>© 2026 WEATHER SPOT</span></footer>
    </div>
  )
}

export default App
