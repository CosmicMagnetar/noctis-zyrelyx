"""Where the harnesses work.

In a git repository every task gets its own worktree and branch, so harnesses
running side by side cannot overwrite each other or the user's files. Work that
passes is merged into one result branch (`noctis/<run>/result`). The user's own
branch is never touched; they merge the result when they are happy with it.

A folder that is not a git repository has no such safety net, so there every
harness works in the folder itself (SharedFolder).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading

IDENTITY = ["-c", "user.name=Noctis", "-c", "user.email=noctis@localhost", "-c", "commit.gpgsign=false"]
SKIP = [":(exclude,glob)**/__pycache__/**", ":(exclude,glob)**/node_modules/**", ":(exclude,glob)**/.pytest_cache/**"]


class GitError(RuntimeError):
    pass


def _git(cwd: str, *args: str, ok: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess:
    p = subprocess.run(["git", *IDENTITY, *args], cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
    if p.returncode not in ok:
        raise GitError(f"git {args[0]}: {(p.stderr or p.stdout).strip()[-400:]}")
    return p


class SharedFolder:
    """Every harness works in the same folder. No isolation, nothing to merge."""

    branch = None
    warning = ""

    def __init__(self, cwd: str):
        self.cwd = os.path.abspath(cwd)

    def open(self, task_id: str) -> str:
        return self.cwd

    def save(self, task_id: str, title: str) -> list[str]:
        return []

    def diff(self, task_id: str) -> str:
        return ""

    def merge(self, task_id: str) -> list[str]:
        return []

    def result_dir(self) -> str:
        return self.cwd

    def close(self, keep: set[str] = frozenset()) -> None:
        pass


class GitWorkspace:
    def __init__(self, cwd: str, run_id: str):
        self.repo = _git(cwd, "rev-parse", "--show-toplevel").stdout.strip()
        self.sub = os.path.relpath(os.path.realpath(cwd), os.path.realpath(self.repo))
        self.run_id = run_id
        self.branch = f"noctis/{run_id}/result"
        self.start = _git(self.repo, "rev-parse", "HEAD").stdout.strip()
        dirty = _git(self.repo, "status", "--porcelain").stdout.strip()
        self.warning = ("You have uncommitted changes. Harnesses start from your last commit and won't see them."
                        if dirty else "")
        self.root = tempfile.mkdtemp(prefix="noctis-")
        self._base: dict[str, str] = {}  # task -> commit it started from
        self._lock = threading.RLock()   # git locks the repo itself; keep our calls in line
        _git(self.repo, "worktree", "add", "-q", "-b", self.branch, self._tree("result"), self.start)

    def _tree(self, name: str) -> str:
        return os.path.join(self.root, name)

    def _branch(self, task_id: str) -> str:
        return f"noctis/{self.run_id}/{task_id}"

    def _inside(self, tree: str) -> str:
        path = os.path.normpath(os.path.join(tree, self.sub))
        os.makedirs(path, exist_ok=True)
        return path

    def open(self, task_id: str) -> str:
        """The task's own folder, starting from all work accepted so far."""
        tree = self._tree(task_id)
        with self._lock:
            if task_id not in self._base:
                self._base[task_id] = _git(self._tree("result"), "rev-parse", "HEAD").stdout.strip()
                _git(self.repo, "worktree", "add", "-q", "-b", self._branch(task_id), tree, self.branch)
        return self._inside(tree)

    def save(self, task_id: str, title: str) -> list[str]:
        """Commit what the harness left behind; returns every file the task changed."""
        tree = self._tree(task_id)
        with self._lock:
            _git(tree, "add", "-A", "--", ".", *SKIP)
            if _git(tree, "diff", "--cached", "--quiet", ok=(0, 1)).returncode or self._merging(tree):
                _git(tree, "commit", "-q", "--no-verify", "-m", f"{task_id}: {title}")
            return _git(tree, "diff", "--name-only", self._base[task_id], "HEAD").stdout.split("\n")[:-1]

    def _merging(self, tree: str) -> bool:
        return _git(tree, "rev-parse", "-q", "--verify", "MERGE_HEAD", ok=(0, 1)).returncode == 0

    def diff(self, task_id: str) -> str:
        with self._lock:
            return _git(self._tree(task_id), "diff", self._base[task_id], "HEAD").stdout

    def merge(self, task_id: str) -> list[str]:
        """Merge an accepted task into the result. Returns the files in conflict, if any.

        On a conflict the result stays as it was, and the clash is set up in the
        task's own folder so its harness can sort it out.
        """
        result, tree = self._tree("result"), self._tree(task_id)
        with self._lock:
            p = _git(result, "merge", "--no-ff", "--no-verify", "-q", "-m", f"Accept {task_id}", self._branch(task_id), ok=(0, 1))
            if p.returncode == 0:
                return []
            files = _git(result, "diff", "--name-only", "--diff-filter=U").stdout.split("\n")[:-1]
            _git(result, "merge", "--abort")
            self._base[task_id] = _git(result, "rev-parse", "HEAD").stdout.strip()
            _git(tree, "merge", "--no-commit", "-q", self.branch, ok=(0, 1))
            return files or ["(unknown file)"]

    def result_dir(self) -> str:
        return self._inside(self._tree("result"))

    def summary(self) -> str:
        return _git(self._tree("result"), "diff", "--stat", self.start, "HEAD").stdout.strip()

    def close(self, keep: set[str] = frozenset()) -> None:
        """Remove the temporary folders. Branches of unfinished tasks (`keep`) stay, so no work is lost."""
        with self._lock:
            for task_id in list(self._base):
                if task_id in keep:
                    try:
                        self.save(task_id, "unfinished work")
                    except GitError:
                        continue  # leave the folder in place rather than lose it
                _git(self.repo, "worktree", "remove", "--force", self._tree(task_id), ok=(0, 128))
                if task_id not in keep:
                    _git(self.repo, "branch", "-q", "-D", self._branch(task_id), ok=(0, 1))
            _git(self.repo, "worktree", "remove", "--force", self._tree("result"), ok=(0, 128))
            if not os.listdir(self.root):
                shutil.rmtree(self.root, ignore_errors=True)


def open_workspace(cwd: str, run_id: str, shared: bool = False):
    """A GitWorkspace when `cwd` is in a git repository with a commit, else a SharedFolder.

    Any other git problem is raised: working in the user's own files has to be their choice.
    """
    if shared or not shutil.which("git"):
        return SharedFolder(cwd)
    if _git(cwd, "rev-parse", "-q", "--verify", "HEAD", ok=(0, 1, 128)).returncode:
        return SharedFolder(cwd)
    return GitWorkspace(cwd, run_id)


def merge_result(cwd: str, branch: str) -> tuple[bool, str]:
    """Merge a run's result into the user's branch, or leave everything as it was."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL)

    def merging():
        return git("rev-parse", "-q", "--verify", "MERGE_HEAD").returncode == 0

    if merging():
        return False, "You are in the middle of another merge. Finish that first."
    p = git("merge", "--no-edit", branch)
    if p.returncode == 0:
        return True, "Merged into your branch. To undo it: git reset --merge ORIG_HEAD"
    if merging():
        git("merge", "--abort")
        return False, f"It clashes with your branch, so nothing was merged. To sort it out by hand: git merge {branch}"
    return False, f"Not merged. {(p.stderr or p.stdout).strip()}"
