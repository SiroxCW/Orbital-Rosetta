import type { State, Status } from "./api";
import { Button, ButtonLink } from "./Button";
import { EmptyState } from "./EmptyState";
import { ErrorNote } from "./ErrorNote";
import { formatCount, formatUtc } from "./format";
import { PageHeader } from "./PageHeader";
import { Panel } from "./Panel";
import { Progress } from "./Progress";
import { StateBadge } from "./StateBadge";
import { Stat } from "./Stat";
import { Table, Td, Th, Tr } from "./Table";

const STATES: State[] = ["not_checked", "running", "ready", "not_decodable", "decoded", "failed"];

const COLOURS = [
  "bg-page",
  "bg-surface",
  "bg-raised",
  "bg-line",
  "bg-axis",
  "bg-muted",
  "bg-ink",
  "bg-accent",
  "bg-accent-strong",
  "bg-good",
  "bg-warning",
  "bg-critical",
  "bg-sunlit",
  "bg-penumbra",
  "bg-eclipse",
];

// Made-up values that only show the look. This page is not part of the product.
const EXAMPLE_RUN: Status = {
  norad: 99999,
  state: "running",
  stage: "pipeline",
  step: 4,
  step_name: "Match against physics",
  message: "Testing 14 candidate values against sunlight and shadow",
  started_at_utc: "2026-12-18T13:02:11Z",
  finished_at_utc: null,
  fields_found: 5,
};
const EXAMPLE_DOWNLOAD: Status = {
  ...EXAMPLE_RUN,
  stage: "download",
  step: null,
  step_name: null,
  message: "Downloading the messages and the orbit history.",
  fields_found: 0,
};

/** Every shared piece on one page, at /styleguide. For the people who build pages. */
export function StyleGuidePage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Shared pieces"
        subtitle="Everything in frontend/src/shared. All values on this page are made up."
        aside={<StateBadge state="decoded" />}
      />

      <div className="grid gap-4 sm:grid-cols-3">
        <Stat value={formatCount(1764)} label="Example counter" note="Source and date of the number" />
        <Stat value={formatCount(210)} label="Example counter" />
        <Stat value="0" label="Example counter" />
      </div>

      <Panel title="States" note="StateBadge, one for each state of the contract">
        <div className="flex flex-wrap gap-2">
          {STATES.map((state) => (
            <StateBadge key={state} state={state} />
          ))}
        </div>
      </Panel>

      <Panel title="Buttons" aside={<ButtonLink to="/">ButtonLink</ButtonLink>}>
        <div className="flex flex-wrap gap-3">
          <Button variant="primary" onClick={() => undefined}>
            Primary
          </Button>
          <Button onClick={() => undefined}>Secondary</Button>
          <Button variant="primary" onClick={() => undefined} disabled>
            Primary, disabled
          </Button>
          <Button onClick={() => undefined} disabled>
            Secondary, disabled
          </Button>
        </div>
      </Panel>

      <div className="grid gap-4 md:grid-cols-2">
        <Panel title="Progress, in the pipeline">
          <Progress status={EXAMPLE_RUN} />
        </Panel>
        <Panel title="Progress, before the pipeline">
          <Progress status={EXAMPLE_DOWNLOAD} />
        </Panel>
      </div>

      <Panel title="Table">
        <Table>
          <thead>
            <tr>
              <Th>Name</Th>
              <Th>State</Th>
              <Th numeric>Messages</Th>
              <Th>Last message</Th>
            </tr>
          </thead>
          <tbody>
            <Tr onClick={() => undefined} selected>
              <Td>Example-Sat</Td>
              <Td>
                <StateBadge state="decoded" />
              </Td>
              <Td numeric>{formatCount(25330)}</Td>
              <Td>{formatUtc("2026-12-12T23:10:00Z")}</Td>
            </Tr>
            <Tr onClick={() => undefined}>
              <Td>Example-Sat 2</Td>
              <Td>
                <StateBadge state="not_checked" />
              </Td>
              <Td numeric>{formatCount(null)}</Td>
              <Td>{formatUtc(null)}</Td>
            </Tr>
          </tbody>
        </Table>
      </Panel>

      <div className="grid gap-4 md:grid-cols-2">
        <Panel title="EmptyState">
          <EmptyState>This satellite sends no value for this chart.</EmptyState>
        </Panel>
        <Panel title="ErrorNote">
          <ErrorNote>Satellite 12345 is not on the shortlist.</ErrorNote>
        </Panel>
      </div>

      <Panel title="Colours" note="Use them by name: bg-surface, text-muted, border-line and so on">
        <div className="grid grid-cols-3 gap-3 sm:grid-cols-5">
          {COLOURS.map((colour) => (
            <div key={colour}>
              <div className={`h-10 rounded-md border border-axis ${colour}`} />
              <p className="mt-1 font-mono text-xs text-muted">{colour.replace("bg-", "")}</p>
            </div>
          ))}
        </div>
      </Panel>

      <Panel title="Text">
        <p>Normal text in the colour ink.</p>
        <p className="text-sm text-muted">Smaller text in the colour muted, for notes and sources.</p>
        <p className="mt-2 font-mono text-sm">8A 90 82 A0 98 8A 60 03 F0 09 00 F4 1C</p>
        <p className="mt-2 text-sm">
          A link:{" "}
          <a href="https://satnogs.org" className="text-accent underline-offset-2 hover:underline">
            satnogs.org
          </a>
        </p>
      </Panel>
    </div>
  );
}
