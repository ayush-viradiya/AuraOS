// Curated example data. The panel distinguishes executable browser tools from scripted results.
// Each row: source tool name, prompt, sample result OR @interactive handler.
const catalog=[]
function group(kind,rows){
 for(const line of rows.trim().split('\n')){
  const [slug,prompt,out]=line.split('|')
  const name=slug.replace(/[_-]/g,' ').replace(/\b\w/g,c=>c.toUpperCase()).replace(/\b(Ai|Mcp|Pc|Hud|Pdf|Id|Ui)\b/g,c=>c.toUpperCase())
  catalog.push([kind,name,prompt+'|'+out,out.startsWith('@')?out.slice(1):''])
 }
}
group('Plugin',`
screen_agent|Operate a virtual workstation|@desktop
android_control|Send a message on the demo phone|@phone
face_lock|Test owner and visitor samples|@scan
mission_control|Build a briefing from your notes|@mission
knowledge_graph|Connect session memories|@brain
study_coach|Try a three-question quiz|@quiz
live_draft|Edit and export a text file|@draft
focus_timer|Start a focus session|@timer
aura_diagnostics|Check this browser’s capabilities|@health
adaptive_assistant|Adapt my morning briefing|Preference learned in the example: short replies. Today’s brief has three bullets and a focus block.
ai_professor|Review a spaced-repetition card|Front: Which gas do plants absorb? Back: Carbon dioxide. Sample grade: Good. Next review in one day.
ai_router|Pick a route for an offline note|Local model selected for the draft. Cloud fallback disabled in this example.
apex_lab|Review a sample capability report|Sample checks: voice ready, desktop controls ready, phone disconnected. Connect the phone before mirroring.
app_usage|Where did my morning go?|Editor 54 min · Browser 32 min · Meetings 14 min. Most active app: Editor.
autonomous_academy|Review a proposed lesson|Candidate: prepare meeting notes. Needs review before it joins the lesson library.
autopilot|Suggest an action when my battery drops|Battery at 18%. Suggested action: switch to battery saver and pause background scans.
calendar|Show my afternoon agenda|14:00 Orbit review · 15:30 Study group · 17:00 Project handoff.
deep_cortex|Combine my current context|Slides open, meeting in ten minutes, phone muted. Suggested next step: rehearse the project summary.
device_portal|Move a note from phone to PC|Sample phone clipboard → desktop draft. “Bring the Orbit sketches.”
dream_engine|Find a recurring routine|In this sample week, opening the editor often follows project notes. Suggested pair: notes + editor.
eval_lab|Rehearse a tool failure|The example browser timed out. The task stays unverified and is ready for review.
face_memory|Compare two sample profiles|Sample A matches the enrolled profile more closely. A weak second match is left unnamed.
gesture_control|Map a hand gesture|Open palm → pause playback. Closed hand → resume. Camera is off.
git_workspace|Summarize the Orbit branch|Feature branch: ui-refresh. Two modified files and one new test. No commits sent.
gmail|Summarize a demo inbox|Two unread messages: design review moved to Friday, and the prototype is ready for feedback.
holo_desk|Arrange a study workspace|Center: lecture. Left: outline. Right: flashcards. Study layout prepared in the example.
hud_xray|Inspect the active window|Sample window: Notes. Editable area detected with Save and Export controls.
image_studio|Design a reactor wallpaper|@studio
brain_forge|Compare two advisor proposals|Advisor A favors early feedback. Advisor B favors stability. Joint proposal: test a small prototype first.
knowledge_vault|Find the launch decision|Orbit notes · Friday was chosen so the team has time for a final rehearsal.
laptop_rewind|Review recent demo activity|@rewind
live_location|Preview a location card|Example location: a fictional Orbit campus. No GPS request or tracking.
live_operator|Revise a quoted name|@live
living_hud|Switch the reactor palette|@core
macro_recorder|Inspect a recorded sequence|Open Notes → select heading → insert date. Review the three actions before replay.
mcp_bridge|List sample connected tools|Demo server: local workspace. Two example tools: list documents and search notes.
media_alchemist|Plan a media conversion|Sample input: lecture.mov. Output plan: extract audio and create a transcript. No file uploaded.
multi_agent|Compare planning roles|Planner splits the outline. Writer drafts three sections. Critic flags a missing reference.
network_guard|Inspect a network summary|Sample network: home. Two known devices and one unrecognized device pending review.
night_shift|Preview Downloads cleanup|Six PDFs → Documents. Three images → Pictures. One ambiguous file stays for manual review.
pc_doctor|Explain a slow workstation|Sample diagnosis: most memory is held by browser tabs. Save work before closing unused tabs.
planet_watch|Track a sample orbital pass|Illustrative pass: southwest to northeast, peak elevation 48°. No live orbital data.
posture_guard|Preview a posture reminder|Sample reminder: you have leaned forward for a while. Relax your shoulders and take a break.
power_modes|Compare two power profiles|Balanced checks activity regularly. Saver reduces background polling on battery.
pushup_counter|Inspect a sample movement cycle|Start → lower → return. One full repetition counted. A partial cycle is ignored.
quick_timer|Set a one-minute timer|@short
recall_all|Review the current session|@brain
screen_copilot|Explain a demo warning|The sample app has unsaved edits. Save a copy before closing its window.
screen_vision|Read a simulated screenshot|Detected heading: Project Orbit. Two visible buttons: Review and Export.
self_healer|Rehearse a recovery|Example camera worker stopped. Restart requested, health probe passed, cooldown started.
sentry_mode|Test a visitor alert|@scan
shadow_browser|Review a background browsing task|Sample page title: Orbit release notes. Extracted three headings without changing desktop focus.
skill_lab|Review a proposed plugin|Proposal: meeting checklist. Contract check complete. Approval still required before installation.
skill_packs|Browse packaged workflows|@packs
smart_clipboard|Clean sample text|@clean
smart_desk|Preview privacy mode|Demo chat and mail windows minimized. Two handles saved for a later restore.
system_audio_copilot|Summarize a lecture excerpt|Sample notes: orbits curve under gravity. Review the difference between mass and weight.
teach_demo|Preview a reusable routine|Lesson: Start study time. Inputs: topic and duration. Steps: open notes, start timer, show quiz.
telegram_beam|Simulate a document transfer|Orbit briefing queued for the sample chat. No network delivery.
telegram_remote|Try a remote command|Sample /deck reply: PC online · one pending task · phone disconnected.
ui_cloner|Describe a reference layout|Two side panels, a central reactor and a bottom command bar. Layout plan ready for review.
voice_control|Toggle spoken replies|@sound
voice_id|Read a sample voice report|A recent speaker resembles an enrolled voice. This observation does not authorize an action.
war_room|Debate the launch plan|Design wants polish. Engineering wants tests. Operations wants a small rollout. Decision: staged preview.
whatsapp|Try a local conversation|@phone
workspace_director|Open your Orbit workspace|@desktop
workspace_map|Map the sample project|Orbit → Notes, Briefing, Prototype. Most recently edited: Notes.
zero_ai_lessons|Inspect a teach-and-repeat lesson|Saved example: find the Notes control, open it and focus the editor. Replay uses matched controls.
`)
group('Action',`
background_tasks|Prepare a report in steps|@mission
browser_control|Search the demo catalog in Chrome|@chrome
code_helper|Explain a tiny Python expression|sum(range(4)) adds 0, 1, 2 and 3. The result is 6.
computer_control|Open the desktop simulator|@desktop
computer_settings|Preview a brightness adjustment|Sample display brightness: 45% → 65%. No hardware settings changed.
desktop_control|Switch between demo apps|@desktop
dev_agent|Plan a small code change|Example task: add dark mode. Review theme tokens, update the toggle and test both palettes.
file_controller|Explore the virtual drive|@files
file_processor|Turn notes into a brief|@mission
flight_finder|Compare sample routes|Example only: nonstop 2h 15m vs one stop 4h 40m. No live schedules or bookings.
game_updater|Inspect a sample update|Version 1.2 → 1.3. Free space check passed. Awaiting approval in the example.
inspect_desktop|Inspect browser readiness|@health
open_app|Open virtual Chrome|@chrome
reminder|Preview a reminder|Sample reminder: rehearse the demo tomorrow at 10:00. No real notification scheduled.
routines|Run a project workflow|@mission
send_message|Write to a fictional contact|@phone
shell_exec|Preview terminal output|Sample directory listing: Orbit, Notes, Briefings. No shell process is started.
video_player|Inspect playback controls|Demo player: paused at 01:12 of 04:20. Resume point saved in the sample.
weather_report|Read a sample forecast|Orbit City · 24°C · partly cloudy. Illustration only, no live weather data.
web_search|Search local demo examples|@chrome
window_control|Open and close virtual windows|@desktop
youtube_video|Preview a chapter summary|Sample lecture: 00:00 Introduction · 02:10 Orbital motion · 05:40 Review questions.
`)
group('Skill',`
backup-files|Preview a backup plan|Select three example files → create a dated archive → check its contents.
calendar-prep|Prepare for a demo meeting|Orbit review: bring the prototype, list open questions and assign one note taker.
code-lint|Check tabs and trailing spaces|@lint
code-test-gen|Draft a test case|Example for add(a,b): assert add(2,3) == 5. Include zero and negative inputs next.
compare-docs|Compare two lists of lines|@compare
daily-digest|Build a morning summary|Two meetings today. One action due: share the rehearsal notes.
data-analyze|Find the mean and range|@stats
dependency-audit|Inspect a dependency inventory|Example inventory: three direct packages. One entry has no version constraint.
email-draft|Prepare a follow-up|Hi team, thanks for reviewing Orbit. Please add any final comments before Friday.
file-deduplicator|Preview duplicate detection|Two sample copies have matching content. Keep the original and review the other copy.
file-organizer|Group sample files by extension|@sort
knowledge-extract|Extract mentions and hashtags|@extract
lecture-to-flashcards|Preview a lecture card|Topic: gravity. Question: What keeps a satellite in orbit? Answer: gravitational attraction.
meeting-notes|Turn a discussion into action items|Decision: use the cyan theme. Next: compare dark backgrounds at the Friday review.
pdf-summarize|Read a sample document digest|The demo report describes three launch phases: prepare, rehearse and publish.
project-preflight-and-brief|Build a brief from your virtual notes|@mission
search-and-index|Preview a search index|Three project notes indexed. “Orbit” matches the launch plan and meeting summary.
security-scan|Review an example project checklist|Sample findings: check private settings and review file permissions before sharing.
todo-from-notes|Extract numbered tasks from Notes|@mission
topic-research|Preview a research plan|Topic: lunar phases. Compare observations, identify the illumination pattern and record sources.
translate-doc|Translate a sample sentence|“Your project is ready.” → “आपका प्रोजेक्ट तैयार है।”
web-summarize|Preview a page digest|Sample page: the upcoming release adds live editing, mobile controls and a guided tour.
`)
