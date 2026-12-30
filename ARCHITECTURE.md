# Noctis architecture

Noctis sits above existing coding harnesses. They already have tools, context handling and your sign-in. Noctis owns what
they lack when used together: the plan, the schedule, shared state, proof that work holds up, and what happens when one
of them fails.

```mermaid
flowchart TD
  you([You: goal, edits to the split, messages]) --> plan
  subgraph manager [Manager]
    plan[Plan<br/>rules, a harness, or a model by API] --> schedule[Schedule<br/>what is ready, CPU allowing]
    accept{Check passes?<br/>Review agrees?<br/>Merges cleanly?}
  end
  schedule --> work[Harness in its own git worktree]
  work --> accept
  accept -- no, with the reason --> work
  accept -- yes --> result[(Result branch)]
  work -. limit, signed out, crash .-> other[Another harness takes over]
  other --> accept
  result --> whole{Check on the whole}
  whole -- fails --> repair[One repair task] --> whole
  whole -- passes --> done([You merge the branch])
  manager <--> board[(Whiteboard: one JSON file)]
  work -- notes --> board
  board --> views[3D office, terminal view, replay]
```

## Parts

| File | Job |
| - | - |
| `noctis/harnesses.py` | One adapter per harness: find it, its skills, its command for a task and for a read-only question, and why it stopped |
| `noctis/workspace.py` | A worktree and branch per task, merging, conflicts, clean-up |
| `noctis/manager.py` | Plan, confirm, schedule, check, review, hand over, repair |
| `noctis/whiteboard.py` | Shared state: tasks, and an ordered log of everything that happened |
| `noctis/cpu.py` | How busy the machine is |
| `noctis/providers.py` | Optional API models for planning and review, under a token cap |
| `noctis/view.py` | Board to desk states; rewinds a board to any point for replay |
| `noctis/session.py` | The `noctis` prompt: goals and slash commands, all of them turned into `noctis run` |
| `noctis/tui.py`, `noctis/browse.py`, `noctis/term.py` | Live to-do list, the full-screen list of tasks and agents, and the small toolkit under it. Control codes in agents' text are removed |
| `noctis/app.py`, `noctis/server.py`, `noctis/web/` | The app. It starts `noctis run` as a separate process, so closing the window can't corrupt a run |
| `models/build.py` | Makes every 3D model and bakes the room's light, in Blender |
| `site/`, `noctis/site.py`, `api/demo.py` | The website, its installer and the hosted demo |

## State and memory

The whiteboard is one JSON file, written atomically after every change, so any process can read it while a run goes on.
Harnesses post notes with `noctis board note`; those land in a side file that the manager takes in, so an agent never
races the manager's writes. An agent's prompt is built from the board: the goal, its task, what the tasks it builds on
delivered, your messages, and on a second try its last summary and the exact reason it was sent back.

While an agent works, its adapter reads the events its command-line app prints and turns them into short steps ("editing
export.py"). For the agents that print none, Noctis watches which files change in their worktree.

Because the log is complete, the state at any moment can be worked out from it. That is how replay works: nothing extra is recorded.

## What happens when things fail

| Failure | Response |
| - | - |
| Git can't make the separate copies | Stop and say so; working in the user's own files takes `--shared` |
| The plan can't be read, or the planner fails | Fall back to the rule-based plan |
| The plan has loops, unknown agents or repeated ids | Tidied before use; tasks may only build on earlier ones |
| The check fails on a task | Back to the agent once with the output, then left for you |
| The check already failed before anyone started | No single task is blamed; the combined result is judged, with one repair task |
| Pieces pass alone and fail together | One repair task on the combined result |
| Two tasks change the same lines | The result stays as it was; the later agent gets both versions marked in its folder |
| Usage limit, signed out, unsupported model, missing program | That agent is out for this run; the best-fitting one left takes over |
| Crash or timeout | One retry with the files as they were left, then another agent |
| No agent left, or a task it builds on failed | Marked failed or not started, with the reason |
| CPU over the limit | Nothing new starts next to a running agent |
| Ctrl+C | Agents and everything they started are ended; unfinished work stays on its own branch |
| An error inside Noctis | That task fails; the run goes on |

## Safety

- **Nothing runs before you confirm the split**, unless you pass `--yes`.
- **Your branch and files are not written to** in a git repository. The result is a branch you choose to merge.
- **Least access by default.** Claude Code may edit files, and run only your check and the note command. Codex stays in its
  workspace sandbox. Planning and review questions run with no tools or read-only. A worktree separates work; the
  sandboxing itself is each harness's own.
- **Sign-ins stay where they are.** Noctis starts the official apps and never reads or stores a token.
- **An agent's text is data.** The reviewer is told to treat summaries and diffs as work to judge, and a persuasive summary
  doesn't help if the check fails.
- **The app listens on this machine only**, refuses other host names, and accepts requests only as JSON, so another website can't post to it.

## Why these choices

- **Harnesses, not raw models.** Rebuilding tools and context handling would be worse than what people have installed.
- **Tests over opinions.** A second model saying "looks good" is weak evidence. An exit code is not.
- **One retry.** Loops that run until success spend someone's plan with no end. After one retry, a person decides.
- **A file, not a service.** Nothing to host, easy to inspect, and a run can be shared or replayed.

## Scaling it

A harness is one small class, so adding one is cheap. The board and workspace sit behind small interfaces, so a team
version could keep the board in a database and run each worktree in a container on a build machine, without changing the
manager. None of that is built yet.
