# SOPTOOLS Module Coverage

This inventory records the read-only UI surfaces observed in the authenticated session. The execution details and validation limits are in [READ_ONLY_TEST_EXECUTION_REPORT.md](./READ_ONLY_TEST_EXECUTION_REPORT.md). No forms were submitted, no scripts were changed, no trade was triggered, and no purchase or ticket was created.

| Module / surface | Navigation | Coverage | Observed controls/data | Safety classification | Evidence |
|---|---|---|---|---|---|
| Dashboard | Login > Dashboard | Three tabs verified; some cards/data loading | Suggested Bots, Current Script (Active), Open Position; 4 suggested strategy tabs, 5 open-position tabs, Current Script table | Viewing is read-only; Add Script and Live Trading are gated | `dashboard*.png` |
| Current Script | Dashboard > Current Script (Active) | Five strategy tabs and four available forms inspected; forms not submitted | Scalping, Option Strategy, Pattern, ChartingPlatform, Golden; Add Script absent on ChartingPlatform; no-match search showed “Sorry, no matching records found” | Tab/list viewing is read-only; Add Script, row actions, Continue/Discontinue, and Live Trade are gated | `strategy_*.png`; `current_script_scalping_inventory.json` |
| Trade History | Sidebar > Trade History | Route and controls verified; no-match filter result not confirmed | Active/Deleted, strategy tabs, search, date filters, Target Type, trade table headers | Filters/list view are read-only; Deleted and row Action semantics unverified | `trade_history.png` |
| Trade Response | Sidebar > Trade Response | Route and controls verified; dynamic results partial | Active/Deleted, strategy tabs, dates; “No Records Found”; SOP AI prompt/file controls visible | Viewing is read-only; row actions and payload upload were not activated | `trade_response.png` |
| Net P&L | Sidebar > Net P&L | Route, filters, and table structure verified; dynamic data partial | Strategy tabs, date filters, S.NO, UNIQUE NAME, TARGET TYPE, SYMBOL, PNL | Read-only | `net_p_l.png` |
| Strategy Tag | Sidebar > Strategy Tag | Route verified; dynamic card loading partial | Page heading/description; later UI content showed strategy-card content, while screenshot evidence remained partially skeletal | Unknown; do not edit tags | `strategy_tag.png` |
| Plans | Sidebar > Plans | Tabs/cards verified; actions not tested | SOP and AddOn tabs; Live and Demo plan cards | Viewing is read-only; purchase/billing/activation is gated | `plans.png` |
| Panel Track | Sidebar > Panel Track | Filters/table headers verified; body remained loading | From/To dates, Activity dropdown, S.NO, ACTIVITY, MESSAGE, TIME, INITIATED BY, SYSTEM IP | Read-only | `panel_track.png` |
| Backtest | Sidebar > Backtest | Four subviews and simulator controls inspected; simulator not run | Option Backtesting, Strategies, Backtesting Results, Usage Logs; 18 base strategy options; empty strategy/results/log states | Views are read-only; FIRE SIMULATOR may consume credits and persist results/logs | `backtest.png`; subviews inspected live |
| Tech Pattern | Sidebar > Tech Pattern | Page and selectors verified | Technical Pattern heading; Candlestick/Charting pattern types; selectors; unsubscribed state | Selectors were inspected only; no result-affecting actions executed | `tech_pattern.png` |
| Last Pattern | Sidebar > Last Pattern | Filters and empty state verified | Pattern type, specific pattern, intervals 1M–4H; No Pattern Script Subscribed / No Record Found | Read-only | `last_pattern.png` |
| Option Chain | Sidebar > Option Chain | Selectors and CE/PE area verified; chain remained loading | Seven custom comboboxes; 0 strikes / “Loading contract details…”; selected values not retained | Read-only display observed; any hidden trade/plan assignment action is unverified | `option_chain.png` |
| Description | Sidebar > Description | Tabs and selector verified; details loading | Scalping, Option, Pattern, Indicators; Select Scalping Type | Read-only | `description.png` |
| Tickets | Sidebar > Tickets | Tabs verified; content remained loading | My Tickets, Add Ticket; Tickets and Client Strategy; “Fetching bugs...” | Viewing is read-only; Add Ticket is data-changing and gated | `tickets.png` |
| Release & Updates | Sidebar > Release & Updates | Route and control verified; update content incomplete | Check for Updates; “No Records Found” state observed | Viewing is read-only; button was not activated | `release_updates.png` |
| Global header menus | Dashboard header | Labels observed only; destinations not opened | Wallet Balance, Statement Ledger, plans, profile/funds, API key, password, API Process, Ticket, Announcements, Sign Out, Script Actions | Financial/account/configuration and script actions are gated | Captured only in DOM; not individually evidenced |

## Coverage states

- **Verified** means the named visible UI content and controls were observed in the live session. It does not mean every option, pagination state, API result, or error state was tested.
- **Partial** means the route was found but dynamic content remained loading, options were incomplete, or consequential actions were intentionally not activated.
- **Unverified** means the route label was observed, but page content could not be confirmed.
- Screenshot masks obscure the header, selected inputs, and/or table bodies. Magenta regions are evidence masking, not application styling.

## Not found in observed navigation

- **JoinTrade:** not present in the inspected sidebar/dashboard navigation.
- **Dedicated Reports:** not present as a sidebar route; Net P&L is a reporting-style view.
- **Client Management:** not present as a sidebar route; Client Strategy is a Tickets tab and does not establish a full client-management module.

The complete inventory, candidate scenarios, network observations, and unknowns are in [application_inventory.json](./application_inventory.json).
