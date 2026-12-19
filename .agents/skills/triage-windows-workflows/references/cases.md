# Case cards · Windows

## Helper failed with ShellExecuteExW 1223

`workflow-win-shellexecuteexw-1223-proxy-7897`

- Suspect an inherited local proxy only when the failure coincides with that environment. A stored port of 7897 and an empty desired list are useful clues.
- Ask whether the effective helper settings mention a loopback proxy on that port. A shell and an already-running application can have different environments. Never request a full environment dump.
- No matching proxy and no port mismatch weaken this explanation. Check whether the launch was cancelled or denied independently.
- Verification means the same helper action succeeds in the affected client and the mismatch no longer recurs. A successful terminal command alone cannot establish this.

## Task selection freezes the Windows sidebar

`workflow-win-codex-plugin-list-ui-hang`

- Compare one click timestamp to the start and duration of a plugin/list call in the current session. Do not share the raw log.
- A long call outside the unresponsive interval does not explain that interval. If there is no overlap, retain native UI or crash handling as alternatives.
- Repeat the original task-switch action under comparable conditions. Record latency, whether the UI accepted input and whether the feature set stayed available.

## Stutter with a high refresh display or animated wallpaper

`workflow-win-codex-stutter-wallpaper-240hz`

- An open wallpaper application alone proves nothing. Compare a brief sample of process CPU and graphics engine use during and outside a stutter, if already available.
- A quiet wallpaper process during slow frames weakens the background-load explanation. The foreground application and desktop compositor can contribute separately.
- Verify using the same display, refresh setting and interaction. Record what changed between observations. If several factors changed together, report the improvement without attributing it to one cause.

