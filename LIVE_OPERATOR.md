# AuraOS Live Operator roadmap

The goal is to keep listening during work, give the user a chance to change
direction, and verify each result before moving on. The first release covers
specific workflows. A correct parser result alone cannot establish desktop accuracy.

## Implemented

1. **Understand revisions.** Parse corrected app, repository and folder names,
   task exclusions, restorations, suggestions and mission controls. Keep quoted
   text literal. Handle supported English, Hindi and Hinglish openings. An
   explicit app correction can refer to the previous open for 25 seconds.
   A project follow-up can reuse the last review for 90 seconds.
2. **Keep listening.** Separate the voice receiver from ordered tool execution.
   Stop stale queued calls after a correction or interruption. Preserve tool
   receipts in local model history. In-flight calls may still finish. The
   active mission can revise an exact pending app or memory search. An
   ambiguous target or a search preceding a message requires review.
3. **Start small actions early.** A 120 ms delay lets the recognizer revise an
   opening command. Three fixed sites and four Windows apps can start on a
   partial transcript. The HUD shows short status hints. Chrome Bridge checks
   the active tab URL when available. A launch request alone cannot prove
   the destination opened. Windows Search checks focus and the selected
   result before pressing Enter, with no automatic second launch after Enter.
4. **Revise a draft.** Keep original item numbers, apply changes during vision
   processing, support named sections, task moves, replacements, diffs and
   one-step undo, and show the result in the HUD. Explicit saving uses a new
   file and verifies the bytes. A later edit during a save stays open.
5. **Read longer checklists.** The Chrome extension checks document identity,
   focus and position between scrolls. It reads up to 100 labeled checkboxes
   over five views. Nested scrolling areas, frames, unlabeled controls and
   virtualized lists can omit tasks. A manual screen read requires visible overlap.
6. **Review before publication.** Resolve corrected names and check exact local
   folder candidates. For a single match, preview the local file list, ignored
   files and sensitive-filename warnings. The scan uses metadata and bounded
   root ignore rules. It cannot certify the contents or reproduce a full Git
   index. The preview is read-only. No credentials are needed.

## How early opens work

The main speech provider continues listening throughout a supported launch.
Local recognition runs before audio enters the network send queue. A stalled
send therefore does not delay the local preview. A partial “Open Git” permits
a matching local result while ruling out a different destination. A steady
low background sound can recalibrate the recognizer between attempts.
When a partial transcript says “Open GitHub”, AuraOS can start opening GitHub
before the rest of the sentence arrives. Repeated requests for the same target
within the turn reuse that result. If a correction arrives after dispatch, the
app or tab may already be open. Sign-in, file writes and uploads never start
from these partial transcripts.

During web, weather and memory lookups a fresh launch can proceed from a
provider transcript. Batches containing desktop actions keep focus until
they finish. The HUD reports recognized project fields as the user speaks.
After the transcript is complete, a named project and folder can start a
read-only review on a worker. A newer correction suppresses stale results.
The voice receiver also handles empty end markers and repeated tool transcripts.

Run the offline receiver and microphone queue regressions with
'python -m pytest tests/test_live_flow.py tests/test_windows_prefix.py'.
They use simulated events and launch receipts. Check the Windows, stream or
final label in the activity log for a real microphone trial.

Windows has an additional local preview for providers that deliver text late.
With early opening and Windows preview enabled, one hidden Windows PowerShell
worker runs the built-in English (US) System.Speech recognizer. It receives
up to the first 2.048 seconds of already-authorized desktop microphone audio
in short overlapping samples. It has no microphone of its own. It returns
only a known launch target or no match. No recordings are written by this
worker. Normal speech still follows the configured provider. Disable the
local preview independently under **Plugin Settings → Live Operator**.

If installed, faster-whisper base.en checks the same gated desktop audio in
parallel. It uses seven growing windows between 0.83 and 4.10 seconds. Each
window retains the first words to preserve negations. A clear continuation
such as “Open GitHub and” can launch on the first match. A bare destination
requires agreement across two samples. The model sees no additional audio
after dispatch. Both local recognizers are disabled by the Windows preview
switch. The primary voice provider remains responsible for the full command.

Run `python -m tools.check_early_open` on a Windows system with English speech
support to replay the same command three times. It feeds synthetic speech at
real-time speed and times a mock launch. No browser, account or live microphone
is used. This measures when AuraOS issues the request, excluding browser startup
and page loading.

## Next milestones

| Milestone | Acceptance check |
| --- | --- |
| Calibrate speech on real hardware | Record time to first useful action, lost opening words, false interruptions and recovery under headphones, speaker echo and fan noise. |
| Verify pointer targets | Compare the active window and accessible control immediately before each click. Stop if multiple matches remain or focus changes. Test multiple displays and scaling factors. |
| Validate more apps | Add one adapter at a time with independent evidence of success, a safe stop point and a repeatable failure case. |

## Measuring the 99% target

Use a disposable workspace and synthetic accounts. Avoid real credentials,
personal screenshots and live uploads. Use a fresh directory for every test
run since some older tests write local data. Keep the speech and desktop
evaluation set separate from the examples used to develop the parser.

- Test at least 1,000 new utterances across English, Hinglish, speech speeds,
  noisy rooms, pauses, repeated prefixes, corrections and ambiguous commands.
  Include users interrupting before dispatch, during work and after completion.
- Score each scenario end to end. A pass needs the right action, final target,
  content, order, requested visibility and accurate receipt. A clarification
  counts as correct only when the scenario calls for one.
- Count unintended clicks, captures, saves, sends and duplicate opens separately.
  Block release on any unintended sensitive action. Report sample count, errors
  and latency percentiles per provider and task type. Track declined attempts too.
- Repeat the offline Python and Chrome suites after each change. Replaying
  known examples checks regression behavior. Measure live accuracy separately.
