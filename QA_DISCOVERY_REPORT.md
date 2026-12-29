# SOPTOOLS Application-Wide QA Discovery

## Executive summary

Read-only discovery mapped the Dashboard and all 14 visible sidebar routes. The observed areas include Current Script, Trade History, Trade Response, Net P&L, Strategy Tag, Plans, Panel Track, Backtest, Tech Pattern, Last Pattern, Option Chain, Description, Tickets, and Release & Updates.

The discovery found no visible dedicated JoinTrade, Reports, or Client Management route. This means those features were **not found in the inspected navigation**, not that they are conclusively absent elsewhere.

During the live discovery, no application code was changed. The follow-up read-only QA runner and offline tests are documented separately. No form was submitted; no script was created, edited, continued, or deleted; no JoinTrade or trade action was triggered; Live Trading was not enabled; and no simulator, purchase, or ticket-creation action was performed. See [READ_ONLY_TEST_EXECUTION_REPORT.md](./READ_ONLY_TEST_EXECUTION_REPORT.md) for what was subsequently exercised and what remains unverified.

## Method and evidence

- Used the authenticated SOPTOOLS browser session and navigated visible UI routes.
- Inspected visible DOM/accessibility content and same-origin resource names where available.
- Saved masked screenshots under `audit_reports/application_discovery/`.
- Redacted account-bearing API path segments to `{account}` and did not retain account identifiers, table row contents, balances, or credentials in the inventory.
- Screenshots are visual evidence of page layout, not complete DOM/API captures. Magenta areas are masks.

### Screenshot evidence captured

- Dashboard and its tabs: `dashboard.png`, `dashboard_suggested_bots.png`, `dashboard_current_script.png`, `dashboard_open_position.png`
- Current Script strategy tabs: `strategy_scalping_bot.png`, `strategy_option_strategy_bot.png`, `strategy_pattern_bot.png`, `strategy_chartingplatform_bot.png`, `strategy_golden_strategy_bot.png`
- Trading/reporting views: `trade_history.png`, `trade_response.png`, `net_p_l.png`
- Other modules: `strategy_tag.png`, `plans.png`, `panel_track.png`, `tech_pattern.png`, `last_pattern.png`, `option_chain.png`, `description.png`, `tickets.png`, `release_updates.png`
- Backtest simulator: `backtest.png`

The Backtest Strategies, Backtesting Results, and Usage Logs views were observed in the live DOM, but no individually verified screenshots for those subviews are included. Tech Pattern was later verified with a masked screenshot and visible selector/empty-state inspection. Some module content remained in skeleton/loading states.

## Observed application map

### Dashboard and Current Script

Dashboard has Suggested Bots, Current Script (Active), and Open Position tabs. Suggested Bots exposes Scalping, Option Strategy, Pattern, and Golden Strategy tabs, but the cards were still loading. Current Script exposes five strategy tabs: Scalping Bot, Option Strategy Bot, Pattern Bot, ChartingPlatform Bot, and Golden Strategy Bot.

Scalping, Option Strategy, Pattern, and Golden pages displayed Add Script controls. Pattern and Golden showed no records. ChartingPlatform showed Signals and View Signal cards; Add Script was not visible on that tab. The four available Add Script forms were later opened and inspected without entering values or submitting. Current Script table controls and the existing Scalping form are documented in the prior `current_script_scalping_inventory.json` baseline.

### Sidebar module summary

- **Trade History:** Active/Deleted, strategy tabs, search, date fields, Target Type filter, and trade-oriented table headers. Deleted and row Action semantics were not activated.
- **Trade Response:** Active/Deleted, five strategy tabs, date fields, and a No Records Found state. The visible description references live broker order responses/status/API payloads. An SOP AI prompt/file widget was left untouched.
- **Net P&L:** strategy tabs, date filters, and a table with S.NO, UNIQUE NAME, TARGET TYPE, SYMBOL, and PNL columns.
- **Strategy Tag:** heading and description loaded; dynamic card content was partially observed after a loading state. Actions were not used.
- **Plans:** SOP and AddOn tabs with Live and Demo plan cards. Purchase/billing controls were not activated.
- **Panel Track:** From/To dates, Activity dropdown, and activity table headers; rows remained skeletons.
- **Backtest:** Standard Options Simulator with Option Backtesting, Strategies, Backtesting Results, and Usage Logs subviews. Strategies showed No Strategies Found; Results showed no saved results; Usage Logs displayed credit/run summary cards, a filter, Refresh, and an empty execution-log table. The simulator’s FIRE SIMULATOR action was not clicked because it may consume credits and persist results/logs.
- **Tech Pattern:** Technical Pattern heading, selectors, Candlestick/Charting pattern-type options, and an unsubscribed state were observed; dynamic choices remain partial.
- **Last Pattern:** pattern-type/specific-pattern filters and intervals from 1M through 4H; no subscription/record states were visible.
- **Option Chain:** seven custom comboboxes and a CE/PE area were observed. It showed 0 strikes / “Loading contract details…”; selected values were not retained.
- **Description:** Scalping, Option, Pattern, and Indicators tabs and Select Scalping Type; detail cards remained loading.
- **Tickets:** My Tickets and Add Ticket controls; Tickets and Client Strategy tabs; list remained at “Fetching bugs...”. Add Ticket was not opened.
- **Release & Updates:** Check for Updates control and loading skeleton cards. The control was not activated.

### Global navigation and API observations

Observed but unopened header entries include Script Actions, Wallet Balance, Statement Ledger, All Plans, My Purchased Plans, My Profile, My Funds, My Plans, Set API Key, Change Password, API Process, Sign Out, Ticket, and Announcements & Updates. Their destinations and effects remain unknown; financial, account, credential, and script controls are out of scope until specifically approved.

Same-origin resource names included `/backend/Dashboard/{account}`, `/backend/Traderesponse`, `/backend/AdminBroker`, `/backend/ClientStrategyTag/{account}`, `/backend/ChartingPlatformData/{account}`, `/backend/ChartAllotStretegy/{account}`, `/backend/GetLotSize`, `/backend/GetSym`, `/backend/GetIndicatorParams/false`, and `/version.json`. These names do not establish complete API coverage, response semantics, or a reliable endpoint-to-module map; response bodies and statuses were not captured.

## Candidate scenarios and execution status

Most scenarios below remain proposals. Read-only navigation/tab coverage, non-submitting form inspection, and one Current Script no-match search were subsequently exercised; the detailed results are in [READ_ONLY_TEST_EXECUTION_REPORT.md](./READ_ONLY_TEST_EXECUTION_REPORT.md). No state-changing or boundary test was run.

### Safe read-only candidates

1. **Navigation and loading:** verify every visible route and tab reaches the expected panel; loading indicators must resolve to content, a clear empty state, or an actionable error rather than remaining indefinitely.
2. **Filtering:** verify strategy/date/activity/pattern filters update visible data and do not leave stale results from the previous selection.
3. **Empty and negative searches:** use a non-matching term or a valid range with no data; confirm a clear no-results state and no stale rows.
4. **Read-only data consistency:** verify table headers, selected tab, and displayed row strategy agree after navigation or filter changes.
5. **Account-safe repeatability:** run the read-only flow under separately authorized accounts without persisting credentials or account-specific row values in shared artifacts.

### Boundary candidates

- Exercise date endpoints, time ordering, table pagination limits, and numeric min/max only after the live UI or authoritative validation rules expose those constraints.
- Do not guess boundary values, strike/expiry limits, ticket sizes, plan limits, or backtest numeric constraints.
- Verify loading and empty-state behavior at no-results and delayed-response boundaries.

### Gated state-changing candidates (not approved or executed)

- Script Add/Edit/Continue/Discontinue/Delete flows can mutate strategy data or trade state. Keep them out of the read-only suite. If separately approved later, use a dedicated authorized test account, Mock Trade only, preserve `DELETE_SCRIPT_AFTER_RUN = False`, and keep Live Trading disabled.
- `FIRE SIMULATOR` may consume credits and create result/log records. Treat it as state-changing even though it is not itself a live trade; require explicit approval and an agreed test account/credit budget.
- Purchases, plan changes, Add Ticket, account settings, API keys, funds, and password flows can create financial/support/account effects; exclude until separately approved.
- Any table row `Action`, Deleted control, or signal-detail action must first be classified by observed behavior before automation.

## Remaining limitations and follow-up checks

1. **Tech Pattern:** dynamic pattern choices and subscribed result data remain account-dependent and were not exhaustively inspected.
2. **Loading modules:** recheck Strategy Tag, Suggested Bots, Panel Track, Description, Tickets, and Release & Updates to distinguish transient loading from persistent empty/error behavior.
3. **Backtest subviews:** capture verified screenshots and record complete headers/filters for Strategies, Backtesting Results, and Usage Logs. Do not fire the simulator.
4. **Current Script strategy forms:** four available forms were opened without submission. Continue to treat ChartingPlatform as unsupported for Add Script unless the UI changes and the control is observed.
5. **Network mapping:** if approved, capture only sanitized endpoint names/statuses and map them to pages without recording account identifiers, balances, credentials, or broker payload data.
6. **Prior Scalping audit:** the existing read-only baseline reported duplicate `multiSelection` DOM IDs and unlabeled controls. Revalidate those in the current UI before treating counts as current, account-independent findings.

## Approved module-wise testing roadmap (phases 1–3)

Phases 1–3 were approved for read-only coverage. The automated runner and offline regression tests were implemented; live checks were performed in the shared authenticated browser. The runner was not separately executed end-to-end in a new Playwright process. Consult the execution report for this distinction.

### Phase 1 — Read-only navigation and stability

Automate login using existing authorized credentials, dashboard entry, all visible sidebar routes, Dashboard tabs, and Current Script strategy tabs. Assert expected page headings, visible/unique navigation controls, loading completion, and empty/error states. Store sanitized screenshots and diagnostics on navigation/selector failure. No form submission or row action.

**Modules:** Dashboard, Current Script tabs, Trade History, Trade Response, Net P&L, Strategy Tag, Plans (view only), Panel Track, Backtest subviews (view only), Tech Pattern, Last Pattern, Option Chain (view only), Description, Tickets (view only), Release & Updates (view only).

### Phase 2 — Read-only filters, tables, and boundary discovery

Add safe search/date/activity/pattern filters, table headers, pagination where actually present, and no-results checks. Establish min/max and valid date boundaries from observed validation before adding boundary assertions. Avoid data or account-setting changes.

**Modules:** Trade History, Trade Response, Net P&L, Panel Track, Last Pattern, Option Chain, and Backtest result/log filters.

### Phase 3 — Non-submitting form inspection

Inspect Current Script and Backtest forms without submitting. Verify visible labels, control structure, option dependencies, and safe defaults only where observable without committing. Document unsupported/ambiguous controls rather than guessing. The current execution opened four Add Script forms and inspected the Backtest simulator without firing it.

**Modules:** Current Script strategy forms and Standard Options Simulator. No Add, FIRE SIMULATOR, or trade actions.

### Phase 4 — Separately approved mutation workflows

Keep this phase outside the default QA run. Only add a workflow after an explicit safety approval, an authorized isolated account, clear cleanup policy, and a reviewed test case. Script operations must remain Mock Trade-only, Live Trading disabled, and `DELETE_SCRIPT_AFTER_RUN = False`. Simulator runs require a separate credit/persistence approval. Ticket, purchase, profile, funds, API-key, and password changes require their own explicit approval.

## Approval gate

The approved read-only phases do not authorize any state-changing testing. Obtain separate explicit approval before implementing or running script mutations, trade actions, simulator runs, purchases, ticket creation, or account/configuration changes.
