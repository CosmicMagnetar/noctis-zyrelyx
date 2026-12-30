# Real runs, December 30, 2026

Seven runs with real agents, in order, on a three-member Python project with one test. Each used Claude Code (Sonnet) as
planner and reviewer and `--check "python3 -m unittest -q"`. One Mac, one afternoon: enough to find faults, not to
measure anything.

| # | Agents | Accepted | Time | What happened |
| - | - | - | - | - |
| 1 | Claude Code, Codex | 0 of 1 | - | Claude Code wasn't allowed to run the tests and said so. The reviewer didn't know the manager's check had passed, and rejected good work twice. **Fixed:** agents may run your check command, and the reviewer sees its result. |
| 2 | Claude Code, Codex | 2 of 2 | 2:03 | Codex was set to a model its account can't use and stopped twice. Claude Code took over. **Fixed:** this is recognised the first time, and the log shows the reason instead of a page of output. |
| 3 | Claude Code, Codex | 2 of 2 | 2:50 | Codex built, Claude Code reviewed and added tests. Nothing ran side by side. **Fixed:** the planner is told to separate independent parts. |
| 4 | Claude Code, Codex, Gemini | 1 of 4 | 2:01 | The reviewer found a real fault that the tests missed (`--role ""` exported every member). Then it rejected the corrected code because Codex's *report* had a wrong line in it. **Fixed:** the reviewer judges the files. |
| 5 | Claude Code, Codex, Gemini | 5 of 5 | 2:48 | See below. |
| 6 | Claude Code, Codex | 3 of 3 | 1:33 | A smaller goal, given at the `noctis` prompt. Codex and Claude Code worked side by side, Claude Code reviewed and added a test, and `/merge` took the result. |
| 7 | Claude Code, Codex | 3 of 3 | 2:19 | The goal of run 5, with live steps recorded. See below. |

## Run 5

Its whiteboard is [examples/real-run.json](examples/real-run.json), with local folder names shortened and nothing else changed.

1. Codex built `export.py` while Claude Code built `stats.py`.
2. They reviewed each other's work, again at the same time. Claude Code found that `export.py` would write a blank line after
   every row on Windows, fixed it and added tests. All earlier tests had passed.
3. Gemini CLI was to write the README. Google refused the account (error 403), so after one retry Claude Code took it over.
   Noctis now treats a 403 like being signed out and skips the retry.
4. The combined result passed its check, with 16 tests. The project's own branch had not changed.

## Run 7

[examples/real-run-steps.json](examples/real-run-steps.json) is the first recording with every step the agents took, 44 of
them. Temporary folder names are shortened and nothing else is changed.

1. Codex built `export.py` and `stats.py` at the same time, in two worktrees.
2. Claude Code read both, added tests, broke the code on purpose to see the tests fail, restored it and wrote the README.
3. It reported its task as "partly done": it was not allowed to run the two scripts themselves, only the tests. The
   README says so. The reviewer accepted the files, and all 13 tests passed on the combined result.

## Not tried

OpenCode and Aider in a real run, Gemini CLI doing work (the account above has no access), Windows and Linux, and any
large project.
