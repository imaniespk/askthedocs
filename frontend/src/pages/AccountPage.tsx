import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { LogOut } from 'lucide-react'
import axios from 'axios'
import client, { API } from '../api/client'

export default function AccountPage() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const account = useQuery({
    queryKey: ['profile'],
    gcTime: 0,
    queryFn: async () => (await client.get<{ email: string }>(API + '/auth/me')).data,
  })

  function signOut() {
    localStorage.removeItem('token')
    window.location.replace('/login')
  }

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = e.currentTarget
    const fields = new FormData(form)
    const password = fields.get('password')
    setError('')
    setNotice('')
    if (password !== fields.get('confirm')) {
      setError('New passwords do not match.')
      return
    }
    setBusy(true)
    try {
      const result = await client.post(API + '/auth/change-password', {
        current_password: fields.get('current'), password,
      })
      localStorage.setItem('token', result.data.access_token)
      form.reset()
      setNotice('Password changed. Other sessions have been signed out.')
    } catch (err) {
      const detail = axios.isAxiosError(err) && err.response?.data?.detail
      setError(typeof detail === 'string' ? detail : 'Could not change password. Please try again.')
    } finally {
      setBusy(false)
    }
  }

  const input = 'mt-1 block w-full rounded-lg border border-gray-300 p-3 text-base focus:outline-indigo-600'
  return (
    <section className="mx-auto w-full max-w-md px-5 py-10 text-sm text-gray-800">
      <div className="flex items-center justify-between mb-5">
        <h1 className="text-2xl font-bold text-indigo-800">Your profile</h1>
        <button className="flex items-center gap-2" onClick={signOut}><LogOut size={16} /> Log out</button>
      </div>
      <p className="text-gray-500">Sign-in email</p>
      <p className="break-all font-medium text-base">{account.data?.email ?? (account.isError ? 'Could not load email.' : 'Loading...')}</p>
      <h2 className="text-lg font-semibold border-t border-gray-200 mt-6 pt-5 mb-4">Change password</h2>
      <form className="space-y-4" onSubmit={submit}>
        <input type="hidden" name="username" autoComplete="username" value={account.data?.email ?? ''} />
        <label className="block">Current password
          <input className={input} name="current" type="password" autoComplete="current-password" required />
        </label>
        <label className="block">New password
          <input className={input} name="password" type="password" autoComplete="new-password" minLength={8} required />
          <span className="text-xs text-gray-500">At least 8 characters</span>
        </label>
        <label className="block">Confirm new password
          <input className={input} name="confirm" type="password" autoComplete="new-password" required />
        </label>
        <button className="action w-full justify-center disabled:opacity-50" disabled={busy || !account.data}>
          {busy ? 'Changing password...' : 'Change password'}
        </button>
      </form>
      {error && <p role="alert" className="mt-4 text-red-700">{error}</p>}
      {notice && <p role="status" className="mt-4 text-indigo-700">{notice}</p>}
    </section>
  )
}
