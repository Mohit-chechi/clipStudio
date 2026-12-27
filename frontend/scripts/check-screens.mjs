// Opens every screen, saves pictures and lists problems.
// Run from the frontend folder, with the app running:  node scripts/check-screens.mjs
import { mkdirSync } from 'node:fs'
import { chromium } from 'playwright-core'

const BASE = process.env.CS_URL || 'http://localhost:8000'
const browser = await chromium.launch({
  channel: process.env.CS_BROWSER || 'msedge',
  headless: process.env.CS_HEADLESS === '1',
})
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const problems = []
page.on('pageerror', (error) => problems.push(`${page.url()}: ${error.message}`))
page.on('response', (res) => {
  if (res.status() >= 500) problems.push(`${res.url()}: server error ${res.status()}`)
})

await page.goto(`${BASE}/login`)
if (process.env.CS_USER) {
  await page.fill('#username', process.env.CS_USER)
  await page.fill('#password', process.env.CS_PASS || '')
  await page.click('button[type=submit]')
} else {
  console.log('Sign in yourself in the window that just opened (3 minutes).')
}
await page.waitForURL((url) => !url.pathname.startsWith('/login'), { timeout: 180000 })

const paths = ['/', '/new', '/schedule', '/settings', '/privacy']
const getJson = async (path) => (await page.request.get(BASE + path)).json()
const { videos } = await getJson('/api/videos')
const video = videos.find((v) => v.status === 'ready')
if (video) {
  paths.push(`/projects/${video.id}`)
  const { clips } = await getJson(`/api/videos/${video.id}/clips`)
  if (clips[0]) paths.push(`/projects/${video.id}/clips/${clips[0].id}`)
}

mkdirSync('screen-checks', { recursive: true })
for (const [name, size] of [
  ['computer', { width: 1440, height: 900 }],
  ['phone', { width: 360, height: 780 }],
]) {
  await page.setViewportSize(size)
  for (const [index, path] of paths.entries()) {
    await page.goto(BASE + path)
    await page.waitForLoadState('networkidle', { timeout: 5000 }).catch(() => {})
    await page.waitForTimeout(700)
    const extra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    if (extra > 1) problems.push(`${name} ${path}: ${extra}px too wide`)
    await page.screenshot({ path: `screen-checks/${name}-${index}.png`, fullPage: true })
    console.log(`${name}-${index}.png  ${path}`)
  }
}

await browser.close()
console.log(problems.length ? `PROBLEMS:\n${problems.join('\n')}` : 'No problems found by the script.')
