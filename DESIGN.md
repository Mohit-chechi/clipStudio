# ClipStudio design rules

Give this file to your AI with **every** screen task. If a new screen does not follow it, ask the AI to redo the screen.

Where this file and `BUILD_GUIDE.md` disagree, this file wins.

## 1. The style

- **What people call it:** a dark "AI SaaS" interface. It mixes three styles:
  - **Glassmorphism:** see-through cards with a blur behind them and a thin border.
  - **Aurora gradient:** soft patches of colour glowing in the background.
  - **Bento grid:** content arranged in neat boxes of different sizes.
- **Name of our theme:** Aurora Glass, built on your existing Signal Studio colours.
- **Feeling:** calm, dark, clean. The video is the brightest thing on the screen.

**About orionedits.com:** I could read only the text of that site, not its colours or layout. So this design is original and not a copy. Their browser theme colour is near white, so their site may be light. If you want a light look later, only the colours in `theme.css` need to change.

Never copy their logo, name, text or pictures.

## 2. Rules that must never break

1. Colours come only from the theme names in section 4. Never write a colour code inside a page.
2. Every page inside the app starts with `PageHeader`.
3. The only card is `Panel`. Do not make a second card style.
4. The only main button is `ActionButton`. Do not use the small `Button` from `components/ui` on pages.
5. One primary button in each view. All others are secondary.
6. Glow, blur and gradients come only from the classes in `styles/effects.css`.
7. Pages never call `fetch` themselves. They use the hooks in `api/studio.ts`.
8. Every page that loads data shows four states: loading, empty, error and ready.
9. Every page works on a 360 px wide phone with no sideways scrolling.
10. Anything that can be clicked is at least 44 px tall and works with the keyboard.
11. Status is shown with words and an icon, never with colour alone.
12. To add a page to the menu, add one line to `NAV` in `AppShell.tsx`.
13. No new UI library, font or icon set. Icons come from `lucide-react`.
14. Do not edit `theme.css`, `effects.css` or the shared parts while building a page.

## 3. Logo

- **Mark:** a rounded square with a violet gradient, a white play triangle, and a lime bar below it that stands for a caption line.
- **Name:** ClipStudio. "Clip" is in text colour and "Studio" is in gradient.
- **Files:** `frontend/public/favicon.svg` (the mark) and `components/brand/Logo.tsx` (mark with name).
- **Use:** `<Logo />` in the menu and sign-in page. `<Logo compact />` shows the mark only.
- **Size:** the mark is 32 px in the app. Never below 16 px.
- **Space:** keep at least 8 px of empty space around it.
- **Never:** stretch it, rotate it, change its colours, or place it on a busy picture.

These files are added by fix 09 in the build plan.

## 4. Colours

Use these Tailwind names.

**Backgrounds**

- `bg-canvas` (#121E3D): page background. The app shell already sets it.
- `bg-surface` (#1C2C52): menu and bars.
- `bg-elevated` (#263A68): selected rows, secondary buttons, pop-ups.

**Text**

- `text-ink` (#DCE6FF): normal text and headings.
- `text-ink-muted` (#9FB0D9): help text and labels.

**Meaning**

- `violet` (#7566E8): selected choice.
- `cyan` (#32B8C8): work in progress, focus ring.
- `lime` (#B8D96A): approved, done, strong score.
- `coral` (#F07D78): error, reject, delete.

**Lines**

- `border-border`: faint line around cards.
- `border-input`: stronger line around inputs and buttons.

## 5. Effect classes

- `ss-aurora`: the glowing page background. Only for the app shell and sign-in page.
- `ss-glass`: the glass card. `Panel` already uses it.
- `ss-glass-hover`: lift and glow on hover. Use `<Panel interactive>` for cards you can click.
- `ss-gradient-text`: gradient words. Only the logo and one big number on a screen.
- `ss-btn-primary`: the gradient button. `ActionButton` already uses it.

Never put a glass card inside another glass card. Inside a card, use `bg-elevated` rows.

## 6. Type

- Headings use Space Grotesk (`font-heading`). Body text uses Inter (`font-sans`).
- Hindi letters fall back to Noto Sans Devanagari automatically.
- `text-page` (28 px): one page title.
- `text-section` (20 px): card headings.
- `text-body` (16 px): normal text.
- `text-small` (14 px): labels and chips.
- Never use text smaller than 12 px.
- Do not add letter spacing or capital-letter styling to Hindi text. It breaks the letters.
- Give Hindi text normal or loose line height. Tight line height cuts off the marks.

## 7. Spacing, shape and layout

- Space in steps of 4 px: `gap-2`, `gap-3`, `gap-4`, `gap-6`.
- Space between big blocks: `gap-6`.
- Card padding comes from `Panel`.
- Corners: `rounded-control` (10 px) for buttons and inputs, `rounded-card` (14 px) for cards.
- Menu width: 232 px on a computer.
- Content width: 1200 px at most.
- **Computer (768 px and wider):** menu on the left.
- **Phone:** logo bar on top and four menu buttons at the bottom.
- **Card grid:** `grid gap-4 sm:grid-cols-2 lg:grid-cols-3`
- **Clip grid:** `grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4`
- **Video box:** always `aspect-[9/16]` with `bg-black`.

## 8. Shared parts

### Page title

```tsx
<PageHeader
  title="Your projects"
  subtitle="Turn one long video into short clips."
  action={<ActionButton onClick={() => navigate('/new')}>New project</ActionButton>}
/>
```

### Card

```tsx
<Panel>Plain card</Panel>
<Panel interactive>Card that opens something</Panel>
```

### Buttons

```tsx
<ActionButton busy={save.isPending}>Save</ActionButton>
<ActionButton tone="secondary">Cancel</ActionButton>
<ActionButton tone="danger">Delete project</ActionButton>
```

Set `busy` while the server is working. It shows a spinner and blocks a second click.

### Empty and error

```tsx
<EmptyState icon={Film} title="No clips yet" text="Upload a talking video to begin." />
<ErrorBox message={query.error.message} onRetry={() => void query.refetch()} />
```

### Loading

```tsx
<Skeleton className="h-40 w-full rounded-card" />
```

Show skeletons in the same shape as the real content. Do not show a lone spinner on a whole page.

### Status and score

```tsx
<StatusChip status="working" label="Writing transcript" />
<ScoreRing value={clip.score} label="Potential" />
```

Status kinds are `waiting`, `working`, `ready`, `approved`, `rejected` and `failed`.

The score ring is lime from 75, cyan from 50 and coral below 50.

### Choice group

Make this in chunk F2 as `components/common/ChoiceGroup.tsx`. Use it for every "pick one" control, including editor tabs.

```tsx
import { cn } from 'cn'

interface ChoiceGroupProps<T extends string | number> {
  label: string
  value: T
  options: { value: T; label: string; hint?: string }[]
  onChange: (value: T) => void
}

export function ChoiceGroup<T extends string | number>({
  label,
  value,
  options,
  onChange,
}: ChoiceGroupProps<T>) {
  return (
    <fieldset>
      <legend className="mb-2 text-small font-medium text-ink">{label}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map((option) => (
          <label
            key={option.value}
            className={cn(
              'flex min-h-11 cursor-pointer flex-col justify-center rounded-control border px-4 py-2',
              'transition-colors has-focus-visible:ring-3 has-focus-visible:ring-ring/50',
              option.value === value
                ? 'border-violet bg-violet/20 text-ink'
                : 'border-input text-ink-muted hover:text-ink',
            )}
          >
            <input
              type="radio"
              name={label}
              className="sr-only"
              checked={option.value === value}
              onChange={() => onChange(option.value)}
            />
            <span className="font-medium">{option.label}</span>
            {option.hint ? <span className="text-small">{option.hint}</span> : null}
          </label>
        ))}
      </div>
    </fieldset>
  )
}
```

### Inputs

Use `Input` with `Label` from `components/ui`, and add `className="h-11"`. Every input has a visible label. A placeholder is not a label.

## 9. Words on screen

- Short, plain sentences. No technical words.
- Say "video", not "asset". Say "Making clips", not "Rendering".
- Buttons start with a verb: "Make clips", "Save cut", "Download ZIP".
- Errors say what happened and what to do next.
- Call the score "Potential". Never promise that a clip will go viral.
- Status words come only from `lib/status.ts`.
- Screen text is in English. Video titles, captions and post text can be in Hindi.

## 10. Motion

- Hover and press: 150 ms.
- Cards and pop-ups appearing: 200 to 250 ms, moving up 8 px while fading in.
- Nothing loops except a loading spinner.
- People who turn on "reduce motion" get no animation. This is already set up.

## 11. Page recipes

Each recipe lists what the page shows in each state. The build plan tells the order to make them.

### Sign in (already made by fix 09)

- Centre card with logo, username, password and one button.
- Wrong password: error box inside the card.

### Home

- Title "Your projects" with a "New project" button.
- One clickable card for each video: title, status chip, date, number of clips.
- Loading: three skeleton cards.
- Empty: "No projects yet" with a button to make one.
- Error: error box with "Try again".

### New project

- One column, at most 720 px wide.
- Card 1: a big drop area for a file, then "or paste a YouTube link".
- Card 2: title, number of clips, clip length, caption style, video language.
- Permission tick box, then one button: "Make clips".
- While uploading: progress bar with percent. The button stays busy.

### Project

- Title is the video name, with its status chip.
- While working: five steps in order, the current one with a progress bar.
- Failed: error box with "Try again".
- Ready: the clip grid appears in place of the steps.

### Clip card

- Video box on top.
- Headline, length, score ring.
- Three thin bars for Hook, Pacing and Engagement.
- "Why this clip" opens the reason.
- Buttons: Approve, Reject, Edit.
- Approved cards have a lime border. Rejected cards are faded.

### Editor

- Computer: video on the left, tools on the right.
- Phone: video on top, tools below.
- Tools are a choice group: Cut, Captions, Framing, Thumbnail, Details.
- A clear button "Apply changes to video" with its progress.
- Warn before leaving with unsaved changes.

### Export bar

- A bar stuck to the bottom of the project page when at least one clip is approved.
- It says how many are approved and offers "Download ZIP" and "Schedule".
- On a phone it sits above the bottom menu.

### Schedule

- List grouped by day, in Indian time.
- Each row: thumbnail, title, time, status chip, edit and cancel.
- A calendar view can come later. The list comes first.

### Settings

- Three cards: password, YouTube, sign out.

### Privacy

- Plain headings: what stays on this laptop, what goes to Google, how to delete.

## 12. Checklist for every new screen

- It starts with `PageHeader`.
- It uses only `Panel`, `ActionButton` and the other shared parts.
- There are no colour codes in the file.
- Loading, empty, error and ready states all exist.
- It works at 360 px and at 1280 px.
- Tab moves through every control and the focus ring is visible.
- A Hindi title displays fully.
- `npm run lint` and `npm run build` pass.

## 13. Starting shape of a new page

```tsx
import { Film } from 'lucide-react'
import { EmptyState } from '@/components/common/EmptyState'
import { ErrorBox } from '@/components/common/ErrorBox'
import { PageHeader } from '@/components/common/PageHeader'
import { Skeleton } from '@/components/ui/skeleton'
import { useVideos } from '@/api/studio'

export function ExamplePage() {
  const query = useVideos()

  return (
    <>
      <PageHeader title="Page title" subtitle="One helpful line." />
      {query.isPending ? (
        <Skeleton className="h-40 w-full rounded-card" />
      ) : query.isError ? (
        <ErrorBox message={query.error.message} onRetry={() => void query.refetch()} />
      ) : query.data.videos.length === 0 ? (
        <EmptyState icon={Film} title="Nothing here yet" text="Say what to do next." />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{/* content */}</div>
      )}
    </>
  )
}
```
