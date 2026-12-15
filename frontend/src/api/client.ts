import axios from 'axios'

export const API = import.meta.env.VITE_API_URL as string

const client = axios.create({ baseURL: API })

client.interceptors.request.use(config => {
  const token = localStorage.getItem('token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

client.interceptors.response.use(
  res => res,
  err => {
    if (err.response?.status === 401 && err.config?.url !== `${API}/auth/login`) {
      localStorage.removeItem('token')
      window.location.href = '/login'
    }
    return Promise.reject(err)
  }
)

export default client
