import axios from 'axios'

const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:8000',
  timeout: 10000,
  headers: { Accept: 'application/json' },
})

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('weather-spot-token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

export async function loginAccount(credentials) {
  const { data } = await api.post('/api/auth/login', credentials)
  return data
}

export async function registerAccount(credentials) {
  const { data } = await api.post('/api/auth/register', credentials)
  return data
}

export async function getFavoritePlaces() {
  const { data } = await api.get('/api/me/favorites')
  return data
}

export async function addFavorite(placeId) {
  const { data } = await api.put(`/api/me/favorites/${encodeURIComponent(placeId)}`)
  return data
}

export async function removeFavorite(placeId) {
  const { data } = await api.delete(`/api/me/favorites/${encodeURIComponent(placeId)}`)
  return data
}

export async function getRecommendations({ theme, location, radius, visitDate, travelTimeMinutes, spec }) {
  const { data } = await api.get('/api/recommendations', {
    params: { theme, location, radius_km: radius, visit_date: visitDate, travel_time_minutes: travelTimeMinutes, spec: theme === 'custom' ? spec : undefined },
  })
  return data
}

export async function sendChat(message, overrides) {
  // 첫 질문은 테마별 예보를 새로 받아와 수 초가 걸릴 수 있어 시간을 넉넉히 준다.
  const { data } = await api.post('/api/chat', { message, ...(overrides ? { overrides } : {}) }, { timeout: 45000 })
  return data
}

export async function getPlaces() {
  const { data } = await api.get('/api/places')
  return data
}

export async function getLocations() {
  const { data } = await api.get('/api/locations')
  return data
}

export async function getPlaceDetail(placeId, { visitDate, theme, location, travelTimeMinutes, spec }) {
  const { data } = await api.get(`/api/places/${encodeURIComponent(placeId)}`, {
    params: { visit_date: visitDate, theme, location, travel_time_minutes: travelTimeMinutes, spec: theme === 'custom' ? spec : undefined },
  })
  return data
}

export async function getMe() {
  const { data } = await api.get('/api/auth/me')
  return data
}

export async function submitFeedback(payload) {
  const { data } = await api.post('/api/feedback', payload)
  return data
}

export async function getMyFeedback(visitDate) {
  const { data } = await api.get('/api/me/feedback', { params: { visit_date: visitDate } })
  return data
}

export async function getAdminStats(days = 14) {
  const { data } = await api.get('/api/admin/stats', { params: { days } })
  return data
}

export async function triggerCollection() {
  const { data } = await api.post('/api/admin/collect')
  return data
}
