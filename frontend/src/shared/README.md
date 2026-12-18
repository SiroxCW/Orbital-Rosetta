# frontend/src/shared

What every page uses, so the app looks and behaves like one product.
Owner: Adrian. Use what is here. Do not copy it into your own folder, and
tell Adrian when something is missing.

See every piece on one page: start the app and open `/styleguide`.

## Look

Dark, high contrast. All colours and fonts are defined once, in
`src/index.css`. Use them by their Tailwind names and add no others:

| For | Classes |
|-----|---------|
| Page background, boxes, hover and picked rows | `bg-page`, `bg-surface`, `bg-raised` |
| Text and notes | `text-ink`, `text-muted` |
| Hairlines, stronger borders | `border-line`, `border-axis` |
| Links, what is in progress | `text-accent`, `bg-accent`, `text-accent-strong` |
| Good, warning, error | `text-good`, `text-warning`, `text-critical` |
| Sunlight, half shadow, shadow | `sunlit`, `penumbra`, `eclipse` (as `bg-`, `text-`, `border-`) |
| Bytes and code | `font-mono` |

A colour is never the only sign for a state. Use `StateBadge`, which adds an
icon and a word.

## Components

```tsx
import { Button, ButtonLink } from "../shared/Button";
import { EmptyState } from "../shared/EmptyState";
import { ErrorNote } from "../shared/ErrorNote";
import { PageHeader } from "../shared/PageHeader";
import { Panel } from "../shared/Panel";
import { Progress } from "../shared/Progress";
import { StateBadge, stateLabel } from "../shared/StateBadge";
import { Stat } from "../shared/Stat";
import { Table, Td, Th, Tr } from "../shared/Table";
```

| Component | Use |
|-----------|-----|
| `<PageHeader title="Satellites" subtitle="..." aside={...} />` | The title of a page. One per page |
| `<Panel title="..." note="..." aside={...}>` | A box around what belongs together: a card, a chart, a table |
| `<Button variant="primary" onClick={decode}>Decode</Button>` | A button. `primary` for the one main action, otherwise leave `variant` out. `disabled` exists |
| `<ButtonLink variant="primary" to="/satellite/61784">View data</ButtonLink>` | Looks like a button, opens a page of the app |
| `<StateBadge state={satellite.state} />` | The state as a small label. `stateLabel(state)` gives only the words |
| `<Progress status={status} />` | What a running satellite is doing: step, message, bar. Shows nothing when the state is not `running` |
| `<Stat value={formatCount(1764)} label="..." note="..." />` | One large number, for the counters on the start page |
| `<Table>`, `<Th>`, `<Td>`, `<Tr onClick={...} selected={...}>` | A table. `numeric` on `Th` and `Td` for numbers |
| `<EmptyState>Why there is nothing.</EmptyState>` | Where there is no data. Shows "No data" and the reason |
| `<ErrorNote>{error}</ErrorNote>` | An error, for example the `error` of a hook |

The frame around every page (`Layout`, with the SatNOGS credit) is already
set in `App.tsx`. A page starts with its `PageHeader`.

## Times and numbers (`format.ts`)

```ts
import { formatCount, formatUtc, formatUtcDay, formatValue } from "../shared/format";

formatUtc("2026-12-18T13:05:00Z")   // "2026-12-18 13:05 UTC"
formatUtcDay("2026-12-18T13:05:00Z") // "2026-12-18"
formatCount(25330)                   // "25,330"
formatValue(7412.123)                // "7,412.12"
```

`formatUtc`, `formatUtcDay` and `formatCount` write "unknown" for `null`.

## API client (`api.ts`)

The four calls of contracts/README.md, section 5, with typed answers.

```ts
import { getSatellites, getStatus, startCheck, startDecode } from "../shared/api";
import type { Satellite, SatelliteList, State, Status, Tle } from "../shared/api";
```

- A failed call throws an `ApiError`. Its `message` is the sentence the API
  sent, ready to show to the user.
- `tle` is `null` for a satellite without an orbit record. `result` is
  filled only when the state is `decoded`.
- While the state is `running`, `step` and `step_name` can be `null`:
  during download and orbit, and before the pipeline wrote its first step.
  Show `message` then.

## Hooks (`hooks.ts`)

```tsx
import { useSatellites, useStatus } from "../shared/hooks";

const { list, error, reload } = useSatellites();
const { status, error, decode, check } = useStatus(norad);
```

- `useSatellites()` loads the shortlist. While a satellite is `running` it
  asks again every 2 seconds. `reload()` asks at once, for example after a
  button started a run.
- `useStatus(norad)` loads the status of one satellite and asks again every
  2 seconds while the state is `running`. `decode()` and `check()` start a
  run and take the status from the answer. `decode` is the action of the
  "Decode" and "Try again" buttons.
- `list` and `status` are `null` until the first answer arrived. `error` is
  a sentence for the user, or `null`. After an error the last answer stays
  visible and the asking goes on.
