# Plan to Dec 31 (submission closes Dec 31, 8:45 PM IST)

Entry scope: two real harnesses, the CPU check, the whiteboard, the terminal view and the 3D office app.
Everything else waits.

## Dec 27 (done)
- [x] Fresh repo, December-only code
- [x] Harness adapters (Claude Code checked; Codex, Gemini, Aider, OpenCode to check), detection
- [x] Manager: plan by skills, confirm and edit the split, run, review, send back once
- [x] CPU check: drops from side by side to one at a time when the machine is busy
- [x] Whiteboard file; harnesses post notes to it from their own terminal
- [x] Optional API brain (Gemini, OpenRouter, any OpenAI-compatible model) and per-harness models
- [x] Demo mode with stand-in harnesses; tests pass
- [x] Terminal view (`noctis watch`): desks, tasks, CPU, live whiteboard log
- [x] App with 3D office (`noctis run --ui` / `noctis serve`): desks per harness, status lights, handoff animations,
      whiteboard on the wall, CPU bar, post a message to a harness. Not yet looked at in a real browser.
- [ ] Krishna: register on the Devpost page

## Dec 28: connect two real harnesses, one at a time
1. Claude Code alone: `noctis run "..." --harness claude --cwd <test repo>`; check output parsing and file edits
2. Second harness (Gemini CLI or Codex, whichever is installed): check its flags with `--help`, fix the adapter, run alone
3. Both together on one small goal in a scratch repo; check the split and the send-back
4. `--brain claude` so Claude Code plans for both
5. Retry a crashed harness once; mark it failed and keep going if it crashes again

6. Open the 3D office during these runs and note what looks wrong or is hard to read

## Dec 29: polish the views, put it online
- Fix what Dec 28 showed in the 3D office; make the terminal view's colors and layout clearer
- Hosted version runs `--demo` (judges can't use your subscriptions); the video shows the real harnesses
- ARCHITECTURE.md: layers, adapters, scheduler and CPU rule, whiteboard format, brains

## Dec 30: walkthrough video
- 2 to 3 minutes: detect, plan and edit the split, two harnesses side by side, CPU queueing, a send-back, final result
- Fill in the Devpost page text and screenshots

## Dec 31: submit
- Check repo, live demo and video links from a logged-out browser
- Make the repo public or share it with judges (Krishna's call)
- Submit by the afternoon, well before 8:45 PM IST

## Later (after the hackathon; won't fit by Dec 31)
- Terminal view as a full harness of its own: type goals, edit the split and answer questions inside it
- Packaged desktop app (instead of a page on localhost)
- In the 3D office: drag a task to another desk, avatars per harness, a room per project
- Driving each harness's full terminal UI, more harnesses, learned skill profiles, harness-to-harness task requests
