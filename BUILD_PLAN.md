# ClipStudio build plan

This plan starts from commit `4e8ef7d` of your repository. Where it and `BUILD_GUIDE.md` disagree, this plan wins. Keep `DESIGN.md` next to it.

## How to use this plan

### The rules for you

1. Do **one chunk at a time**, in order.
2. Start each chunk with a clean tree (`git status` shows nothing).
3. Run the chunk's check yourself. Do not trust "it works" from the AI.
4. Commit after each good chunk.
5. If a chunk goes wrong, throw it away and try again:

```powershell
git restore .
git clean -n    # shows new files that would be deleted
git clean -fd   # deletes them
```

Read the `git clean -n` list before running `git clean -fd`. Your `.env` and `data` folder are ignored by git, so these commands leave them alone.

### The prompt to paste to your AI

```text
Read CLAUDE.md, DESIGN.md and chunk <NAME> in BUILD_PLAN.md.
Do only that chunk.

Rules:
- Change only the files the chunk names. If you need another file, stop and ask me.
- Do not rewrite or "clean up" code that already works.
- Do not add a library unless the chunk says so.
- Do not delete or weaken a test to make it pass.
- Never put keys, tokens, videos or model files in git.
- First tell me your plan in 5 lines. Wait for my "go".
- When done, run the check commands and show me their real output.
```

### Check commands

Backend:

```powershell
cd M:\clipstudio\backend
uv run pytest -q
uv run ruff check .
```

Frontend:

```powershell
cd M:\clipstudio\frontend
npm run lint
npm run build
```

`npm run build` may warn that a file is large. Chunk F11 fixes that.

### Running the app

```powershell
M:\clipstudio\start.ps1
```

- While building screens, also run `npm run dev` in `frontend` and open `http://localhost:5173`.
- After `npm run build`, restart the app and open `http://localhost:8000`.

## Where your project stands

### What is good

- The backend does the whole job: get video, write transcript, pick moments, make vertical clips, captions and thumbnails.
- Your report says one real run made 2 clips. I did not have your data folder, so I could not repeat that run.
- Accounts, permissions, uploads and tests are in good shape.

### What is missing

- Almost the whole website. Only a test console and a style page exist.
- Hindi does not work.
- YouTube publishing has never been tried for real.

### Problems I found, and what the reports missed

Fixed by the ready-made fixes below:

- One test fails when your `.env` has real keys.
- A new copy from GitHub has no face model, so 5 tests fail and clips cannot be made.
- Publishing could upload the wrong post when one clip had two posts.
- A video could finish as "ready" with **zero clips**.
- One headline that was too long threw away the whole AI answer.
- The website had no way to ask "is my re-render finished?"
- Pressing re-render twice made two jobs.
- Deleting a video while it was processing left files behind.
- After trimming a clip, its thumbnail stayed old.
- An upload could not continue after reloading the page.
- Hindi captions and thumbnails could not be drawn correctly.

Still open (chunks B1 to B5):

- No way to cancel a running job.
- No "use this moment as thumbnail".
- Video downloads sometimes pick a fragile format.
- Old notes in `PROGRESS.md` and `CLAUDE.md`.

### Advice on the other AI's suggestions

- **Keep:** fix the small backend problems before building screens. That is the right order.
- **Keep:** one server process only. Login limits and YouTube sign-in state live in memory.
- **Change:** build the schedule as a simple list first. A calendar is a lot of work for little gain.
- **Skip for now:** the loud-sound fallback for songs. Your app is for talking videos.

## Before you start

1. Open PowerShell in `M:\clipstudio`.
2. Check you are where this plan expects:

```powershell
git status
git log --oneline -1
```

The tree should be clean and the line should start with `4e8ef7d`. If it is different, stop. The ready fixes may not fit.

3. Back up your database and mark this point:

```powershell
cd backend
uv run python -m app.cli backup-db
cd ..
git tag before-fixes
```

4. Unzip `clipstudio-patches.zip` so the files are in `M:\patches\`. Keep them outside the project folder.

# Part A: ready-made fixes

I wrote and tested these. Apply them yourself with git. Do not let your AI retype them.

For each one:

```powershell
cd M:\clipstudio
git apply --ignore-whitespace --whitespace=nowarn M:\patches\FILE_NAME.patch
```

Then do the step's extra command (if any), run the check, and commit:

```powershell
git add -A
git commit -m "apply FILE_NAME"
```

If `git apply` prints an error, stop. Nothing is changed when it fails.

To go back to where you started, run `git reset --hard before-fixes`.

My tests ran on Linux without the face model. All 11 fixes apply in order to a copy with Windows line endings. With all of them, 166 backend tests pass and the 5 that need the face model could not run. On your laptop all of them should pass.

### P01: tests and face model

- File: `01-tests-and-face-model.patch`
- Extra: `powershell -ExecutionPolicy Bypass -File scripts\get-face-model.ps1` (it does nothing if you already have the model)
- Check: backend tests all pass.

### P02: new database columns

- File: `02-new-database-columns.patch`
- Extra: close the app first. Then run this once, **before** starting the app again:

```powershell
cd backend
uv run python -m app.cli backup-db
uv run python -c "from app.db import init_db; init_db()"
```

- Check: backend tests pass. Your old video is still there.

### P03: publishing fixes

- File: `03-publish-fixes.patch`
- Check: backend tests pass.

### P04: safer buttons and job status

- File: `04-safer-actions-and-job-status.patch`
- Adds `GET /api/jobs/{job_id}` so the website can watch a re-render.
- Check: backend tests pass.

### P05: YouTube return page and download logs

- File: `05-youtube-redirect-and-logs.patch`
- Check: backend tests pass.

### P06: Hindi listening

- File: `06-hindi-listening.patch`
- The first Hindi or "Auto" video downloads a second speech model, about 500 MB.
- Check: backend tests pass.

### P07: Hindi captions and thumbnails

- File: `07-hindi-captions-and-thumbnails.patch`
- Adds the Poppins font, which has both Hindi and English letters.
- Check: backend tests pass.

### P08: better clip choosing

- File: `08-better-clip-choosing.patch`
- No more zero clips. Long headlines are shortened. Hindi videos get Hindi headlines.
- Check: backend tests pass.

### P09: design base, logo and sign-in page

- File: `09-design-foundation-and-login.patch`
- Extra:

```powershell
cd frontend
npm ci
npm run build
```

- Check: restart the app and open `http://localhost:8000`. Sign in. You see the menu and "Not built yet" pages. A wrong password shows a red message.
- The old test console is still at `/dev` until chunk F10.

### P10: shared data helpers

- File: `10-shared-data-helpers.patch`
- Adds `api/studio.ts`, `lib/status.ts` and `lib/format.ts`. All screens use these.
- Check: `npm run build` passes.

### P11: fresh thumbnail after re-render

- File: `11-refresh-thumbnail-after-rerender.patch`
- Keeps the thumbnail words you typed.
- Check: backend tests pass.

# Part B: test Hindi before building screens

I checked that Hindi letters draw correctly. I could **not** check how well the speech model hears Hindi. Test that now.

1. Start the app, open `http://localhost:8000/dev` and sign in there.
2. Add a clear Hindi talking video of 3 to 5 minutes that you may use. The test console has no language box, so it uses `auto`, which detects Hindi. Screen F2 adds the box.
3. Note how long "transcript" takes.
4. Open `http://localhost:8000/api/videos/VIDEO_ID/transcript` with your video's id. Count wrong words in 10 sentences.
5. If it is poor, add this line to `.env`, restart, and try a new project:

```text
WHISPER_MODEL_MULTI=medium
```

`medium` hears better but is much slower on your laptop. `large-v3-turbo` is also worth one try. Keep the one you can live with.

6. Try one video that mixes Hindi and English.
7. Open a finished clip and check the captions.

# Part C: the screens

Every chunk here follows `DESIGN.md`. Each one replaces one "Not built yet" page.

## F1: Home

**Goal:** see all videos and open one.

**Files:** `pages/Home.tsx`.

**Steps**

1. Call `useVideos()`. It already refreshes while something is processing.
2. Add loading, error and empty states (see the starting shape in `DESIGN.md`).
3. Add the "New project" button to `PageHeader`.
4. For each video make a `Link` to `/projects/{video.id}` around `<Panel interactive>`.
5. In the card show `video.title`, `StatusChip` from `videoStatus(video)`, `formatDate(video.created_at)` and `video.clip_count_ready` clips.
6. Add a delete button **beside** the link, not inside it. Ask first with the `Dialog` from `components/ui/dialog`.
7. Delete with `useDeleteVideo()`. Show its error message. The server refuses while the video is processing.

**Check**

- Your Mel Robbins video appears and opens.
- Deleting a test video removes it.
- On a phone width the cards are in one column.

## F2: New project

**Goal:** upload a file or paste a link, pick options, start.

**Files:** `pages/NewProject.tsx`, new `components/common/ChoiceGroup.tsx` (code is in `DESIGN.md`).

**Fields and starting values**

- Title: empty, optional.
- Number of clips: 2 to 10, starts at 5.
- Length: `short`, `medium` (start), `long`.
- Caption style: `bold_pop` (start), `boxed`, `clean`.
- Language: `auto` (start), `en`, `hi`. Show them as "Auto", "English", "हिन्दी".
- Permission tick: "This is my video or I have permission to use it." Starts off.

**Steps**

1. Make `ChoiceGroup.tsx` first and check the build.
2. Make the drop area: a `label` around a hidden file input with `accept=".mp4,.mov,.mkv,.webm,.m4v,.avi"`. Handle `onDragOver` and `onDrop`.
3. Show the chosen file's name and size with a "Remove" button.
4. Add the link box. Choosing a file clears the link, and typing a link clears the file.
5. Enable "Make clips" only when there is a file or link **and** the tick is on.
6. Send with this hook:

```tsx
import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { apiRequest, uploadFileInChunks } from '@/api/client'

interface Options {
  title: string
  clip_count: number
  length_choice: 'short' | 'medium' | 'long'
  style: 'bold_pop' | 'boxed' | 'clean'
  language: 'auto' | 'en' | 'hi'
  rights_confirmed: boolean
}

export function useCreateProject(file: File | null, link: string, options: Options) {
  const navigate = useNavigate()
  const [percent, setPercent] = useState(0)
  const create = useMutation({
    mutationFn: async () => {
      if (file) {
        const done = await uploadFileInChunks(file, { ...options, onProgress: setPercent })
        return done.video_id
      }
      const made = await apiRequest<{ video: { id: string } }>('/api/videos', {
        method: 'POST',
        body: JSON.stringify({
          ...options,
          title: options.title || undefined,
          source_url: link.trim(),
        }),
      })
      return made.video.id
    },
    onSuccess: (videoId) => void navigate(`/projects/${videoId}`),
  })
  return { create, percent }
}
```

7. While sending, show `<Progress value={percent} />` for files and keep the button busy.
8. Show `create.error.message` in an `ErrorBox`.
9. Under the form, say: "Videos up to 2 hours and 4 GB."

**Check**

- A small file uploads and opens its project page.
- A link works (while `ALLOW_YOUTUBE_LINKS=true`).
- A wrong link shows a clear error.
- Reload during a big upload, choose the same file, press "Make clips": it continues instead of starting at 0.

## F3: Project progress

**Goal:** watch the five steps, and retry after a failure.

**Files:** `pages/Project.tsx`, new `components/project/ProgressSteps.tsx`.

**Steps**

1. Read `videoId` with `useParams()` and call `useVideo(videoId)`.
2. Show the title and status chip in `PageHeader`.
3. List the five `STAGES` from `lib/status.ts`. Stages before `job.stage` are done. The current one shows `<Progress value={job.progress} />`.
4. When `video.status` is `failed`, show `job.error` in an `ErrorBox` and call `useRetryVideo(videoId)` from its button.
5. When `ready`, show "Clips are ready". F4 replaces that line.
6. Say: "You can close this page. The work goes on while the app is running."

**Check:** start a new video and watch all five steps move without reloading.

## F4: Clip gallery

**Goal:** watch, compare, approve and download.

**Files:** new `components/clip/ClipCard.tsx`, new `components/clip/ExportBar.tsx`, `pages/Project.tsx`.

**Steps**

1. Call `useClips(videoId, video.status === 'ready')`. They arrive sorted by score.
2. In `ClipCard` show the video:

```tsx
<video
  key={clip.version}
  src={`/api/clips/${clip.id}/file?v=${clip.version}`}
  poster={clip.has_thumb ? `/api/clips/${clip.id}/thumbnail?v=${clip.version}` : undefined}
  controls
  playsInline
  preload="metadata"
  className="aspect-[9/16] w-full rounded-card bg-black"
  onPlay={(event) =>
    document.querySelectorAll('video').forEach((other) => {
      if (other !== event.currentTarget) other.pause()
    })
  }
/>
```

3. Add headline, `formatTime(clip.duration)`, `ScoreRing`, and three bars for `hook`, `pacing`, `engagement`.
4. Add "Why this clip" using `<details>` with `clip.reason` inside.
5. Approve and Reject call `useSaveClip(videoId)` with `{ clipId: clip.id, changes: { decision: 'approved' } }` (or `'rejected'`). Pressing the same one again sends `'pending'`.
6. Edit is a link to `/projects/{videoId}/clips/{clip.id}`.
7. `ExportBar` shows when at least one clip is approved. "Download ZIP" calls `downloadZip(videoId)`. Show its error. Keep it above the phone menu (`bottom-16 md:bottom-4`).
8. Last, add keys: J next, K previous, A approve, R reject, E edit. Ignore keys while the person is typing in a box.

**Check**

- Only one video plays at a time.
- Approve survives a reload.
- The ZIP holds the approved clips.

## F5: Editor basics

**Goal:** change words and style, then make the clip again.

**Files:** `pages/ClipEditor.tsx`, new `components/editor/RemakeButton.tsx`, new `components/editor/DetailsTab.tsx`.

**Steps**

1. Get the clip from the list, because there is no "get one clip" endpoint:

```tsx
const { videoId = '', clipId = '' } = useParams()
const clips = useClips(videoId)
const clip = clips.data?.clips.find((item) => item.id === clipId)
```

2. Layout: `grid gap-6 lg:grid-cols-[320px_1fr]`. Video left (use the video tag from F4, without `onPlay`), tools right.
3. Add the `ChoiceGroup` of tabs: Cut, Captions, Framing, Thumbnail, Details. Only Details works in this chunk. The others say "Coming soon".
4. Details: headline (120 letters), description (5000), exactly three hashtags, caption style, position `lower` or `middle`. Save with `useSaveClip`.
5. Make `RemakeButton`:

```tsx
import { useEffect, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import type { ClipInfo } from '@/api/client'
import { useJob, useRenderClip } from '@/api/studio'
import { ActionButton } from '@/components/common/ActionButton'
import { ErrorBox } from '@/components/common/ErrorBox'

export function RemakeButton({ videoId, clip }: { videoId: string; clip: ClipInfo }) {
  const queryClient = useQueryClient()
  const render = useRenderClip()
  const [jobId, setJobId] = useState<string | null>(null)
  const job = useJob(jobId)
  const state = job.data?.job.status
  const busy = render.isPending || (jobId !== null && state !== 'done' && state !== 'failed')

  useEffect(() => {
    if (state === 'done') void queryClient.invalidateQueries({ queryKey: ['clips', videoId] })
  }, [state, queryClient, videoId])

  return (
    <div className="flex flex-col gap-3">
      <ActionButton
        busy={busy}
        onClick={() => render.mutate(clip.id, { onSuccess: (data) => setJobId(data.job.id) })}
      >
        {busy ? 'Making the clip again' : 'Apply changes to video'}
      </ActionButton>
      {state === 'failed' ? (
        <ErrorBox message={job.data?.job.error ?? 'Could not make the clip.'} />
      ) : null}
      {render.isError ? <ErrorBox message={render.error.message} /> : null}
    </div>
  )
}
```

6. Say under the save button: "Headline and style appear in the video after you apply changes."

**Check:** change the headline, save, apply. The new video plays without a manual reload.

## F6: Trim by sentences

**Goal:** choose where the clip starts and ends by clicking sentences.

**Files:** new `components/editor/CutTab.tsx`, `pages/ClipEditor.tsx`.

**Steps**

1. Load `GET /api/videos/{videoId}/transcript` with `useQuery`. Add a `useTranscript` hook to `api/studio.ts`. It returns `words` and `sentences`.
2. Keep `start` and `end` in state, starting from the clip.
3. Show sentences from 30 seconds before the clip to 30 seconds after.
4. Highlight sentences inside the cut. Each has "Start here" and "End here".
5. Show the length. The server allows **20 to 90 seconds**. Disable "Save cut" outside that.
6. Save `{ start, end }` with `useSaveClip`, then the person presses "Apply changes to video".
7. To preview the cut, show the original video and stop at the end:

```tsx
<video
  src={`/api/videos/${videoId}/preview`}
  controls
  onLoadedMetadata={(e) => {
    e.currentTarget.currentTime = start
  }}
  onTimeUpdate={(e) => {
    if (e.currentTarget.currentTime >= end) e.currentTarget.pause()
  }}
/>
```

**Check:** move the start one sentence earlier, save and apply. The clip and thumbnail both change.

## F7: Caption fixes and framing

**Files:** new `components/editor/CaptionsTab.tsx`, new `components/editor/FramingTab.tsx`, `pages/ClipEditor.tsx`.

**Captions steps**

1. Take the words where `word.start >= clip.start` and `word.end <= clip.end`.
2. Show each word as a button. Pressing it opens an input.
3. Keep the edits like this:

```ts
export function captionEdits(
  old: Record<string, string>,
  wordIndex: number,
  original: string,
  typed: string,
): Record<string, string> {
  const next = { ...old }
  const value = typed.trim()
  if (value === '' || value === original) delete next[String(wordIndex)]
  else next[String(wordIndex)] = value
  return next
}
```

4. The key is `word.i`. `ClipInfo` in `api/client.ts` needs `caption_edits: Record<string, string>` added. The server already sends it.
5. Save `{ caption_edits }`, then apply.

**Framing steps**

1. Choice group: "Follow the face" (`auto`), "I choose" (`manual`), "Show whole picture" (`full`).
2. For manual, add a range input from 0 to 1 in steps of 0.01. It is `crop_x`: 0 is left, 1 is right.
3. Over the original video draw the box that will be kept. Its width is `(9 / 16) / (videoWidth / videoHeight)` of the picture. Its left edge is `crop_x * (1 - width)`.
4. Save `{ crop_mode, crop_x }`, then apply.

**Check:** fix one misheard word, apply, and see it in the video. Move the box and see the framing change.

## F7B: Thumbnail tab

**Files:** new `components/editor/ThumbnailTab.tsx`, `api/client.ts` (add `thumb_choice` and `thumb_text` to `ClipInfo`).

**Steps**

1. Load `GET /api/clips/{clipId}/frames`. Show the three pictures to pick from.
2. Inputs: line 1 (needed, 60 letters), line 2 (optional, 60).
3. Colour choices: white, yellow `#FFD60A`, lime, cyan. Keep this list in one file. These colours are for the picture, not the website.
4. Position: top, middle, bottom.
5. Send `POST /api/clips/{clipId}/thumbnail` with `frame_name`, `line1`, `line2`, `line1_color`, `line2_color`, `position`.
6. Refresh the clips and show `/api/clips/{clipId}/thumbnail?v={clip.version}` with a "Download" link.

**Check:** make a Hindi thumbnail and look closely at the letter marks.

## F8: Schedule

**Goal:** plan YouTube uploads. You can build this screen before setting up YouTube.

**Files:** `pages/Schedule.tsx`, new `components/schedule/ScheduleDialog.tsx`, `api/studio.ts`, `lib/status.ts`, `components/clip/ClipCard.tsx`.

**Steps**

1. Add hooks `usePosts()` and `useYouTubeAccount()` to `api/studio.ts`.
2. Add post words to `lib/status.ts`: `draft` "Not sent", `uploading` "Uploading", `scheduled` "Scheduled", `posted` "Posted", `private` "Uploaded as private", `failed` "Failed", `cancelled` "Cancelled".
3. If YouTube is not connected, show "Connect YouTube in Settings first" and disable sending.
4. Add a "Schedule" button on approved clips. The dialog has title (100 letters), description, "Made for kids" (the person must choose yes or no), and date and time.
5. Send in two calls:

```ts
export async function schedule(
  clipId: string,
  title: string,
  description: string,
  madeForKids: boolean,
  localTime: string,
) {
  const made = await apiRequest<{ post: { id: string } }>('/api/posts', {
    method: 'POST',
    body: JSON.stringify({
      clip_id: clipId,
      title: title.slice(0, 100),
      description,
      made_for_kids: madeForKids,
      publish_at: localTime ? new Date(localTime).toISOString() : null,
    }),
  })
  await apiRequest(`/api/posts/${made.post.id}/publish`, { method: 'POST' })
}
```

6. The time must be at least 15 minutes ahead. Say so under the field.
7. The list shows posts grouped by day with `formatDate`. Show the thumbnail, title, chip and error.
8. Change time: `PATCH /api/posts/{id}` with `publish_at`. Cancel: the same with `status: 'cancelled'`.

**Check:** without YouTube, the screen explains what to do and nothing breaks.

## F9: Settings

**Files:** `pages/Settings.tsx`.

**Steps**

1. Card "Password": current and new. `POST /api/password` with `current_password`, `new_password`. Show the server's message.
2. Card "YouTube": `GET /api/youtube/account`. Show the channel name, or a "Connect YouTube" button.
3. Connect: call `GET /api/youtube/connect`, then `window.location.assign(data.auth_url)`.
4. When the address has `?youtube=connected`, show "YouTube is connected".
5. If `needs_reconnect` is true, show "Connect again".
6. Disconnect: `DELETE /api/youtube/account`, after asking.
7. Card "Sign out": `POST /api/logout`, `queryClient.clear()`, go to `/login`.

If you press "Cancel" on Google's page, the server shows a plain error text instead of your website. That is a small item you can fix later.

**Check:** change the password, sign out, sign in with the new one.

## F10: Privacy page and clean-up

**Files:** new `pages/Privacy.tsx`, `App.tsx`, `pages/Settings.tsx`, `api/client.ts`, delete `pages/TestConsole.tsx`.

**Steps**

1. Write the privacy page: videos stay on this laptop. The transcript **text** goes to Google Gemini. On the free tier Google may use it to improve its models, so use only non-private videos. A clip goes to YouTube only if you publish it.
2. Say how to delete: delete the project on Home.
3. Add the `/privacy` route and a link in Settings.
4. Remove the `/dev` route, the test console file, and the `/dev` condition in `api/client.ts`.

**Check:** `npm run build` passes and every menu item works.

## F11: Faster first load

**Files:** `App.tsx`, `components/layout/AppShell.tsx`.

**Steps**

1. Load each page only when needed:

```tsx
const ClipEditor = lazy(() =>
  import('@/pages/ClipEditor').then((m) => ({ default: m.ClipEditor })),
)
```

2. Do the same for the other pages except `Login`.
3. Wrap `<Outlet />` in `<Suspense fallback={<Skeleton className="h-40 w-full rounded-card" />}>`.
4. Wrap the `/styleguide` route in `Suspense` too.

**Check:** the build shows several smaller files.

# Part D: remaining backend fixes

Each one must include a new test.

## B1: Cancel a job

**Files:** `api/videos.py`, `worker.py`, tests, `components/project/ProgressSteps.tsx`.

1. Add `POST /api/videos/{video_id}/cancel`. Only the owner may call it.
2. Set the queued or running `process_video` job to `cancelled`, and the video to `failed`.
3. In the worker's `_StageReporter.report`, read the job. If it is `cancelled`, raise a new `JobCancelled` error.
4. Where the worker handles errors, do not turn a cancelled job into `failed`.
5. Add a "Cancel" button that asks first. "Try again" already works for cancelled jobs.

The stop happens at the next progress report, so a long step may run a little longer. Tell the user "Stopping".

## B2: Use a chosen moment as thumbnail

**Files:** `api/clips.py`, tests, `ThumbnailTab.tsx`.

1. Add `POST /api/clips/{clip_id}/frame` with `{ "time": seconds_inside_the_clip }`.
2. Check the time is between 0 and the clip length.
3. Do not cut the frame from `clip.mp4`, because captions are burned into it. Render a half-second piece with `render_tracked_vertical` from `work.mp4` at `clip.start + time`, save its first picture as `frames/frame_9.jpg`, and delete the piece.
4. Add a "Use this moment" button under the video.

## B3: Prefer safer download formats

**Files:** `pipeline/ingest.py`, `tests/test_ingest.py`.

1. Change `YOUTUBE_FORMAT` to:

```python
YOUTUBE_FORMAT = (
    "bv*[height<=1080][ext=mp4][protocol^=http]+ba[ext=m4a][protocol^=http]/"
    "bv*[height<=1080]+ba/b[height<=1080]"
)
```

2. The second line is the old value, kept as a fallback.
3. Check with one real link you have permission to use.

## B4: Picture on Home cards

**Files:** `api/videos.py`, `api/client.ts`, `pages/Home.tsx`, tests.

1. In the video list, add `cover_clip_id`: the id of the top-scored clip, or nothing.
2. On the card show `/api/clips/{cover_clip_id}/thumbnail`, or a film icon.

## B5: Update the notes

1. In `PROGRESS.md` write what is finished.
2. In `CLAUDE.md` correct the check commands and add: "Read DESIGN.md before any screen work."
3. In `README.md` replace the old status line.

# Part E: new features

Ideas come from what orionedits.com offers. Your product is different: it starts from a **long** video, theirs from a short raw clip. E8 adds their way of working too.

Do one at a time. I tested the FFmpeg filters shown in E3, E4, E6, E7 and E9 on a test video, not inside your app.

## How to add a new clip option

Every option that changes a video needs all of these, or it will be lost on re-render:

1. A field on `Clip` in `models.py`.
2. A line in `_NEW_COLUMNS` in `db.py` (look at how `language` was added).
3. The field in `PatchClipRequest` in `api/clips.py`.
4. The field in `_serialize_clip` in `api/videos.py`.
5. The type in `ClipInfo` and `ClipChanges` in the frontend.
6. Use in **both** `process_video_job` and `render_clip_job`.
7. A test.
8. A control in the editor.

Order of video steps: cut and frame, then colour, then captions, then progress bar, then sound.

## E1: Copy post text (easy, website only)

Add a "Copy post text" button on each clip card:

```ts
await navigator.clipboard.writeText(
  `${clip.headline}\n\n${clip.description}\n\n${clip.hashtags.join(' ')}`,
)
```

Show "Copied" for two seconds.

## E2: Before and after (easy, website only)

In the editor add a "Show original" switch that puts the preview video (from F6) beside the finished clip.

## E3: Colour looks (easy)

Add the option `color_look` with `none`, `bright`, `warm`, `mono`. Apply with `-vf` on the raw clip before captions.

```text
bright:  eq=contrast=1.08:saturation=1.18:brightness=0.01
warm:    colorbalance=rs=0.06:bs=-0.06:rm=0.04:bm=-0.04,eq=saturation=1.08
mono:    hue=s=0,eq=contrast=1.1
```

## E4: Progress bar (easy)

A bar at the bottom that fills as the clip plays. `DUR` is the clip length in seconds. Keep the sound.

```text
-filter_complex "color=c=0x6C5CE4:s=1080x14:r=30[bar];[0:v][bar]overlay=x='-w+w*t/DUR':y=H-h:shortest=1[v]" -map "[v]" -map 0:a
```

## E5: More caption looks (easy)

1. In `pipeline/captions.py`, copy one block in `CAPTION_STYLES` and change its colours and size.
2. Add the new name everywhere `"bold_pop", "boxed", "clean"` is listed, in backend and frontend.
3. Test with Hindi and English.

## E6: Punch-in zoom (medium)

A small zoom during the first moments to catch the eye. The numbers 1 and 2.5 are start and end seconds.

```text
-vf "scale=w='trunc(1080*(1+0.08*between(t,1,2.5))/2)*2':h=-2:eval=frame,crop=1080:1920,setsar=1"
```

## E7: Sound effect (medium)

A short sound when the headline appears. Use only sound files you have the right to use. `1000` is the delay in milliseconds.

```text
-i clip.mp4 -i whoosh.wav -filter_complex "[1:a]adelay=1000:all=1,volume=0.4[fx];[0:a][fx]amix=inputs=2:duration=first:normalize=0[a]" -map 0:v -map "[a]" -c:v copy
```

## E8: "Polish my short" (medium, very useful)

This is closest to the main thing Orion sells: give a raw short clip, get a finished one.

1. In New project add a choice: "Cut clips from a long video" or "Polish one short video". Save it as `mode` on the video.
2. In short mode, require a video of 90 seconds or less.
3. In `transcribe.py` the app refuses fewer than 50 words (`MIN_TRANSCRIPT_WORDS`). Short mode needs a lower limit, such as 5.
4. In the choose step, make one clip from 0 to the end. Still ask the AI for headline, description and hashtags.
5. Everything else stays the same.

Note: the editor's trim rule of 20 to 90 seconds also needs a lower minimum for short mode.

## E9: Background music (medium)

Music gets quieter while someone speaks. Put your own licensed files in `backend/assets/music`. Do not commit music you may not share.

```text
-i clip.mp4 -stream_loop -1 -i music.mp3 -filter_complex "[0:a]asplit=2[voice][key];[1:a]volume=0.20[bed];[bed][key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=300[low];[voice][low]amix=inputs=2:duration=first:normalize=0[a]" -map 0:v -map "[a]" -c:v copy
```

## E10: Remove long pauses and "um" (harder)

1. Make `pipeline/tighten.py` with this tested code:

```python
"""Find the parts of a clip worth keeping, and move word times to match."""

FILLERS = {"um", "umm", "uh", "uhh", "hmm", "अं", "उम्म", "हम्म"}
MAX_PAUSE = 0.6
PAD = 0.12


def keep_intervals(words, *, drop_fillers=False):
    spoken = [
        w for w in words
        if not (drop_fillers and w.text.strip(" .,!?।").lower() in FILLERS)
    ]
    if not spoken:
        return []
    ranges = [[max(0.0, spoken[0].start - PAD), spoken[0].end + PAD]]
    for previous, word in zip(spoken, spoken[1:], strict=False):
        dropped_between = word.i - previous.i > 1
        if word.start - previous.end > MAX_PAUSE or dropped_between:
            start = max(ranges[-1][1], word.start - PAD)
            ranges.append([start, word.end + PAD])
        else:
            ranges[-1][1] = word.end + PAD
    return [(round(a, 3), round(b, 3)) for a, b in ranges]


def new_time(old, ranges):
    """Where a moment lands after the other parts are cut out."""
    kept = 0.0
    for start, end in ranges:
        if old < start:
            break
        kept += min(old, end) - start
    return round(kept, 3)
```

2. Times must be counted from the start of the clip. Subtract `clip.start` from each word first.
3. Cut the raw clip (before captions) with one `between` for each range:

```text
-vf "select='between(t,0,1.2)+between(t,2,3.5)',setpts=N/FRAME_RATE/TB" -af "aselect='between(t,0,1.2)+between(t,2,3.5)',asetpts=N/SR/TB"
```

4. Drop the filler words you removed, move every other word with `new_time`, then write captions and `.srt` with start 0 and the new length.
5. Make it an option that starts **off**. Listen to the result: cuts can sound abrupt.

The speech model often leaves out "um" by itself, so pauses are the bigger win.

## E11: Hinglish captions (harder)

Hindi words written in English letters.

1. Add `POST /api/clips/{clip_id}/romanize`.
2. Send the clip's words to Gemini as a numbered list. Ask for the same number of items in Roman letters.
3. If the count differs, change nothing and show an error.
4. Save the result in `caption_edits`, so no new database field is needed.
5. Add a button "Write Hindi in English letters" and one to undo it.

## E12: Brand kit (harder)

Let a person save a logo and a caption colour. Put the logo on top right with:

```text
-i clip.mp4 -i logo.png -filter_complex "[1:v]scale=160:-1[logo];[0:v][logo]overlay=W-w-40:40[v]" -map "[v]" -map 0:a
```

## Later, maybe

- **Saved looks:** store a set of choices under a name and apply it in one click. Orion's "clone a creator" studies another video, which is far harder and not in this plan.
- **Faster Hindi with an online speech service:** your audio would leave the laptop. Check price, limits and privacy first.

# Part F: publish and finish

## YouTube setup (only if you want auto-upload)

1. In Google Cloud Console, create a project and turn on "YouTube Data API v3".
2. Set the consent screen to External and Testing. Add yourself as a test user.
3. Make a "Web application" sign-in client. Redirect address: `http://localhost:8000/api/youtube/callback`
4. Put the two keys in `.env`. Make a `TOKEN_KEY` with the command below, add it too, and restart.

```powershell
cd M:\clipstudio\backend
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

5. Open the app as `http://localhost:8000`, **not** `127.0.0.1`, then connect in Settings.
6. First test: schedule a harmless clip 20 minutes ahead and check it in YouTube Studio.

Good to know:

- Google changed a rule in November 2026. Uploads from projects it has not reviewed are no longer forced to stay private. Your YouTube account settings may still make some uploads private, so check your first one.
- While the project is in Testing, you may have to connect again about once a week.
- YouTube's developer rules do not allow an app that uses their API to offer YouTube downloads. Set `ALLOW_YOUTUBE_LINKS=false` before you show the app publicly.

## Quality test

1. Run 3 to 5 non-private videos, at least 2 in Hindi.
2. Rate each clip `good`, `usable` or `bad` in `ratings.csv`.
3. Aim for at least 3 of every 5 being good or usable.
4. Ask two friends which moments they would cut, and compare.

## Share with friends

1. Install Tailscale on the laptop and on your friends' devices.
2. Run `tailscale serve --bg 8000`.
3. Make each friend an account: `uv run python -m app.cli create-user NAME`
4. Never open ports on your router.

## Final checklist

- File upload works.
- Link works.
- Hindi and English videos both give readable captions.
- Edit, apply, approve and ZIP work.
- A second user cannot see your videos.
- It works on a phone.
- Restarting the laptop in the middle of a job continues the job.
- A new person can set it up from `README.md` alone.

## Free space

Your report said the folder `data\videos\86747648...` belongs to a deleted project and is safe to remove. Check that no project on Home uses it, then delete it.
