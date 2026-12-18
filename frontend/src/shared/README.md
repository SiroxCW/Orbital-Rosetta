# frontend/src/shared

What every page uses, so the app looks and behaves like one product.
Owner: Adrian. Use what is here. Do not copy it into your own folder, and
tell Adrian when something is missing.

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
