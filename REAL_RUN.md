# First real run: checklist

About 30 to 45 minutes. Do it before recording the video, so the video shows real harnesses.

## 1. Before you start (5 min)
- [ ] `git pull` in your clone of noctis-zyrelyx
- [ ] `python -m unittest discover` passes
- [ ] `claude --version` works and you're signed in (run `claude` once by hand if unsure)
- [ ] A second harness is installed: check `gemini --version`, `codex --version`, `aider --version` or `opencode --version`
- [ ] `python -m noctis detect` lists both
- [ ] Make a scratch repo to work in, so nothing real gets edited:
      `mkdir ~/noctis-scratch && cd ~/noctis-scratch && git init && echo "# scratch" > README.md && git add -A && git commit -m init`

## 2. Claude Code alone (10 min)
```bash
python -m noctis run "Add a hello.py that prints the date, with a test" \
  --harness claude --cwd ~/noctis-scratch --ui --hold
```
- [ ] The split shows; press Enter twice, then `y`
- [ ] Open http://127.0.0.1:8765 and check the desk lights up and the label shows the task
- [ ] Claude Code's result appears on the board (not empty) and the review accepts it
- [ ] `git -C ~/noctis-scratch status` shows the new files
- If the result is empty: run the same `claude -p "..." --output-format json` by hand and see what it prints

## 3. Second harness alone (10 min)
- [ ] `<harness> --help`: confirm the non-interactive flag matches `noctis/harnesses.py`, fix it if not
- [ ] Same command as step 2 with `--harness <name>`
- [ ] Its output lands on the board

## 4. Both together (10 min)
```bash
python -m noctis run "Add a CSV export of members to members.py, with docs" \
  --cwd ~/noctis-scratch --ui --hold --brain claude
```
- [ ] Claude Code plans, each harness gets one task
- [ ] Try moving a task (`t2=<other>`) at the question, to show the edit
- [ ] Both desks work at once; the whiteboard on the wall fills in
- [ ] To show the CPU check: run again with `--cpu-limit 20` and look for "queuing one at a time"

## 5. Write down for the video and Devpost
- [ ] What looked wrong in the 3D office or the terminal view (`python -m noctis watch --board runs/<file>`)
- [ ] One screenshot of the office mid-run, one of the terminal view
- [ ] Keep the board file from the best run in `runs/`
