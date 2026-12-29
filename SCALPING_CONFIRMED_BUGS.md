# Confirmed SOPTools Bugs — Scalping Module

Sanitized summary of live-verified defects observed on `https://soptools.tradestreet.in` during Mock Trade-only automated and browser-assisted testing. Account identifiers, passwords, and tokens are intentionally omitted.

## Summary Table

| ID | Severity | Area | Endpoint / Control | Confirmed Behavior |
|---|---|---|---|---|
| **BUG-001** | **HIGH** | Add Script Validation | `POST /backend/ScalpingAddscript` (`#lot`) | Negative lot (`lot = -1`) is accepted with `HTTP 200`, `Status: true`, `"Script Added ! Script has been added successfully"`. |
| **BUG-002** | **HIGH** | Add Script Validation | `POST /backend/ScalpingAddscript` (`#loss`) | Negative Max Loss (`loss = -500`) is accepted with `HTTP 200`, `Status: true`, `"Script Added ! Script has been added successfully"`. |
| **BUG-003** | **HIGH** | Edit Script Persistence | `POST /backend/ScalpUpdatescript` (`#exitday`) | Changing `Exit Day` (`Intraday` <-> `Delivery`) returns `HTTP 200` (`"Script is successfully Updated"`), omits `exitday` from response `Data`, and reverts to the prior value on reopen/reload across `Fixed Target` (Monthly & Next Month), `Entry Wise Target`, `Average Target`, and `Single`. |
| **BUG-004** | **HIGH** | Edit Script Persistence / Cache | `POST /backend/ScalpUpdatescript` | Multiple cases (`Fixed Target` BUY, `Fixed Target` SELL, `Average Target` SELL) returned `HTTP 200` (`"Script is successfully Updated"`), yet reopening Edit displayed all previous values (14/14, 6/6, and 3/3 edited fields unchanged). *Needs re-verification with the 30s post-3:00 PM IST wait timer (observed between 16:59–17:04 IST).* |
| **BUG-005** | **MEDIUM** | Delete / Dashboard Sync | `POST /backend/Squareoff` | After `HTTP 200` (`"Deleted Successfully! This Script will be Deleted"`), the Dashboard table remains stale without reload, and in 3 cases the deleted row was still visible even after 3 quick reloads. *Needs re-verification with the 30s post-3:00 PM IST wait timer (observed between 16:59–17:04 IST).* |
| **BUG-006** | **MEDIUM** | Add / Edit API Contract | `POST /backend/Token` | Fires before Exchange/Symbol are selected and returns `HTTP 200` with `Status: false` (`"Missing required field(s): Exchange, Symbol"` / `"Symbol"`). |
| **BUG-007** | **MEDIUM** | Dashboard API | `GET /backend/TradingStatus/{account}` | Returns `HTTP 200` with `Status: false` and an empty message during Dashboard loads. |
| **BUG-008** | **LOW** | Accessibility / DOM | `#multiSelection`, `react-select` inputs | Duplicate DOM id `multiSelection` (count: 2) and unlabeled visible `react-select` inputs across Scalping Add/Edit forms. |
| **BUG-009** | **LOW** | UX / Wording | Action button & Update modal | Update confirmation modal displays title `"Script Added !"` instead of an update title. On Dashboard, clicking `Continue` calls `/backend/Discontinue` and clicking `Discontinue` calls `/backend/Continue`. |

## Validations Observed Working

- `lot = 0` — rejected client-side (no `ScalpingAddscript` request sent).
- Inverted `First Trade Lower Range > First Trade Higher Range` (`500 > 100`) — rejected client-side.
- `Exit Time < Entry Time` (`14:00:00 < 10:00:00`) — rejected with warning `"Exit Time should be greater than Entry Time"`.
- `Entry Wise SL` requires `Final Target Price *` (`"Please Enter Final Target Price"` inline message).

## Reproduction Tooling

- Scalping dropdown lifecycle + negative validation runner: `scalping_bug_hunter.py`
- Deep Scalping boundary + multi-strategy (`Option Strategy Bot`, `Pattern Bot`, `Golden Strategy Bot`) read-only dropdown/API/DOM auditor: `multi_strategy_bug_hunter.py`
- Run safely with `Mock Trade` only and `Live Trading Off`.
