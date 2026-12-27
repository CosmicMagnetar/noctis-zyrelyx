# Plan to Dec 31 (submission closes Dec 31, 8:45 PM IST)

## Dec 27: first run (done)
- [x] Fresh repo, December-only code
- [x] Manager plans, two workers run in parallel, manager reviews and sends back once, final answer
- [x] Shared board event log, token cap, swappable providers (mock, Gemini, OpenRouter)
- [ ] Krishna: register on the Devpost page
- [ ] Krishna: get a free Gemini or OpenRouter key and do one real run

## Dec 28: show each handoff, handle errors
- Small web page (FastAPI or stdlib server + one HTML file) that streams board events live: lanes for manager and each worker, arrows for assign/result/review/revise
- Retry a failed model call once, then mark that subtask as failed and carry on
- Handle bad planner JSON (ask once more, then fall back to one subtask per worker)
- Show tokens used against the cap on the page

## Dec 29: put it online, write the summary
- Deploy (Render or Vercel) with the mock provider as default and a key field or server-side key with a low cap
- ARCHITECTURE.md: design, agent roles, board events, provider layer, limits
- Setup section checked from a clean clone

## Dec 30: walkthrough video
- 2 to 3 minute screen recording: goal in, live board, a revise round, final answer, token cap
- Fill in the Devpost page text and screenshots

## Dec 31: submit
- Check every link (repo, live demo, video) from a logged-out browser
- Repo must be public or shared with judges before submitting (Krishna's call)
- Submit by the afternoon, well before 8:45 PM IST
