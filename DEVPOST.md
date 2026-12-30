# Devpost submission text

Paste each part into the matching box. The video link marked TODO needs filling in.

**Name:** Noctis

**Tagline:** One goal, all the coding agents you already have, and nothing accepted until your own tests pass.

**Try it:** https://noctis-zyrelyx.vercel.app (video, one-line install) · https://noctis-zyrelyx.vercel.app/app/ (in the browser) · https://github.com/CosmicMagnetar/noctis-zyrelyx · TODO video

**Built with:** Python (standard library only), git worktrees, three.js, Blender, Claude Code, Codex CLI, Vercel

## Inspiration

I use more than one coding agent. They are good alone and awkward together: I copy work between terminals, two agents edit
the same file, one hits its limit halfway, and "all tests pass" sometimes means nobody ran them. The missing piece wasn't
another model. It was a manager.

## What it does

You give Noctis one goal and the command that proves the work, such as `npm test`.

1. It finds the coding agents installed on your machine and splits the goal by what each is good at. You can change the split.
2. Each agent works in its own git worktree, side by side while your CPU allows it.
3. Noctis runs your check itself. A failure goes back to the agent with the real output, once.
4. When an agent hits a limit, is signed out or is badly set up, another one takes its task.
5. Accepted work is merged into a separate branch and checked again as a whole. Your own branch is never touched.

One line installs it, as a terminal command and as an app. In both you approve the plan, follow a to-do list that shows
what each agent is doing right now, write to one while it works, then look at the change and merge it. Agents you haven't
connected show the commands that connect them. The app has a plain board and a 3D office, where agents work at their
desks and walk what they made to the manager. You can walk in and go up to one. Any run can be replayed.

## How we built it

Every part shares one whiteboard: a JSON file holding the tasks and an ordered log. Agents post notes to it from their own
terminals. Agent prompts, both views and the replay are all built from that log. Adapters drive each official
command-line app on the user's own sign-in and read its progress as it works; Noctis has no model and never sees a token. Planning and review can be done by
rules, by one of the agents, or by an API model under a token cap. It is plain Python with no packages to install. The 3D
models are built by a Blender script in the repository.

## Challenges

Running real agents broke my assumptions quickly:

- Codex was set to a model the account couldn't use. Handing its task to Claude Code saved that run, and Noctis now
  recognises the problem at once instead of retrying.
- Claude Code wasn't allowed to run the tests, so it said honestly that it hadn't, and the reviewer rejected good work.
  Now agents may run exactly the command you chose, and the reviewer sees the result of the manager's own check.
- A reviewer once turned down correct code because the *report* about it was sloppy, which stopped the whole run. It now
  judges the files, not the prose.

## Accomplishments

In one unscripted run on December 30, Codex and Claude Code each built a tool at the same time, then reviewed each other's.
Claude Code found a real fault in Codex's file that every test had passed: on Windows the CSV would have had a blank line
after every row. Google refused Gemini's account, and Claude Code took over its README task. All five tasks were accepted
in 2 minutes 48 seconds, with 16 tests passing on the combined result. Both this recording and a later one,
with every step the agents took, play on the demo page.

## What we learned

A second model's opinion is useful, but an exit code settles things. The two find different faults, so Noctis uses both. And
most of the work in orchestration is not the happy path. It is what to do when an agent stops, lies by accident, or
collides with another.

## What's next

Runs on larger projects with measured time and cost against a single agent; giving tasks to agents by how they did before;
running each worktree in a container so a team can share one queue.

## Third-party code and tools

three.js 0.160 (MIT). Claude was used as a coding assistant, and Google Gemini for concept images of the logo, which was
then redrawn as SVG. The voice in the video is AI-generated (Microsoft's Andrew voice, through edge-tts). Claude Code, Codex, Gemini CLI, Aider and OpenCode are run
unmodified; Noctis is not affiliated with their makers. All project code was written in December 2026.
