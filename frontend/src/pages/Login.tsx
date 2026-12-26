import { useState, type FormEvent } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { apiRequest } from '@/api/client'
import { Logo } from '@/components/brand/Logo'
import { ActionButton } from '@/components/common/ActionButton'
import { ErrorBox } from '@/components/common/ErrorBox'
import { Panel } from '@/components/common/Panel'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

export function Login() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')

  const login = useMutation({
    mutationFn: () =>
      apiRequest('/api/login', {
        method: 'POST',
        body: JSON.stringify({ username, password }),
      }),
    onSuccess: () => {
      queryClient.clear()
      void navigate('/', { replace: true })
    },
  })

  function submit(event: FormEvent) {
    event.preventDefault()
    login.mutate()
  }

  return (
    <main className="ss-aurora grid min-h-svh place-items-center p-4">
      <Panel className="w-full max-w-sm">
        <Logo className="mb-6" />
        <h1 className="mb-1 text-page font-semibold text-ink">Sign in</h1>
        <p className="mb-6 text-ink-muted">Long videos in, short clips out.</p>
        <form onSubmit={submit} className="flex flex-col gap-4">
          <div className="flex flex-col gap-2">
            <Label htmlFor="username">Username</Label>
            <Input
              id="username"
              className="h-11"
              autoComplete="username"
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
            />
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="password">Password</Label>
            <Input
              id="password"
              type="password"
              className="h-11"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>
          {login.isError ? <ErrorBox message={login.error.message} /> : null}
          <ActionButton type="submit" busy={login.isPending}>
            Sign in
          </ActionButton>
        </form>
      </Panel>
    </main>
  )
}
