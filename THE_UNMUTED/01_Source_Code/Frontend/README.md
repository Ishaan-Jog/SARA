# Frontend: `frontend/`

React 19 + TypeScript + Vite + Tailwind 4. Interface in English, Hindi and Marathi (`src/lib/i18n.tsx`).

| Path | What it holds |
|---|---|
| `frontend/src/pages/citizen/` | Chat-based complaint filing (typed or voice), my complaints, complaint detail, confirm or dispute a resolution, follow-up replies |
| `frontend/src/pages/staff/` | Officer and admin console: overview, grievances, case analysis, review queue, SLA, duplicates, agent runs, outbox, security events, policy versions (Ext 01), evidence review (Ext 04), silent citizens (Ext 05), recurring hotspots + impact map (Ext 06) |
| `frontend/src/pages/Profile.tsx` | Profile and preferred language |
| `frontend/src/components/` | `DecisionReceipt.tsx` (AI decision receipt), `ImpactMap.tsx` (Leaflet heat map, admin only), `TasksPanel.tsx` (Ext 03), `Evidence.tsx` (Ext 04), `EscalationPanel.tsx` (Ext 07), `VoiceRecorder.tsx`, `ListenButton.tsx`, `AccessibilityMenu.tsx` |
| `frontend/src/lib/` | API client (`api.ts`), types, i18n, answer parser, offline waiting list (`pending.ts`), place coordinates (`nandedPlaces.ts`) |
| `frontend/tests/` | `logic.test.mjs`, `browser.test.mjs`, `integration.test.mjs` |

Run it: `cd frontend`, then `npm ci`, then `npm run dev`.
