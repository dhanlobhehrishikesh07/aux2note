# Rules for new work (M59 onwards)

## Rules
1. Work in one cloned folder: `C:\work\aux2note`.
2. A version is a commit and a tag, not a new zip or folder copy.
3. Each version has one number (M59, M60, ...), one change note, one commit on `main` for the finished work, and one tag.
4. Never force push, rewrite history, or move or reuse a tag. Fix a mistake in a new version.
5. Write "Not tested" unless you really ran it. Say what you ran.
6. The repository is public. Never commit passwords, tokens or private files.
7. Documentation-only changes get a commit, but no M number and no tag.

## Branch names
| Branch | Use |
|---|---|
| `main` | Finished versions |
| `work/M59-short-name` | Work that is not finished |
| `side/short-name` | Experiments that stay off the main line |

Leave the older branches (`quad`, `first-612`, `side/*`, `templates`, `standalone/*`, `original-v0.1`) as they are.

## Set up once (Command Prompt)
```bat
git clone -c core.autocrlf=false https://github.com/dhanlobhehrishikesh07/aux2note.git C:\work\aux2note
cd /d C:\work\aux2note
git config user.name
git config user.email
```
If the last two print nothing, set them with `git config user.name "Your Name"` and `git config user.email "you@example.com"`. The email will be publicly visible in commits.

## Checklist for every version
Replace `M59` and `short-name` each time.

### 1. Before you start
- [ ] Update your folder. `git status` should show nothing to commit.
```bat
cd /d C:\work\aux2note
git status
git switch main
git pull --ff-only
git tag -l M59
```
- [ ] The last command prints nothing (the number is free).
- [ ] Start a work branch.
```bat
git switch -c work/M59-short-name
```

### 2. Work
- [ ] Make the changes in this folder.
- [ ] Test what you can. Note what you ran and what happened.

### 3. Change note
- [ ] Create `docs\versions\M59.md` from `docs\governance\VERSION_TEMPLATE.md`.
- [ ] Add a short `## M59` entry at the top of `CHANGELOG.md` in the top folder (create it if missing).

### 4. Check, then commit
- [ ] Look at every file that will go in.
```bat
git status
git status --ignored --short
git add -A
git diff --cached --stat
git diff --cached
```
- [ ] No private data, logs or large files by accident (GitHub rejects files over 100 MB).
- [ ] No needed file is being ignored. Ignored files show with `!!`. Names such as `lib\`, `build\`, `*.log` and `*.spec` are skipped silently.
```bat
git commit -m "M59: one line saying what changed"
```

### 5. Tag and push
- [ ] Move the work to `main` and tag it.
```bat
git switch main
git pull --ff-only
git merge --ff-only work/M59-short-name
git tag -a M59 -m "M59: one line saying what changed"
git push --atomic origin main M59
```
- [ ] If the work branch has several commits, that is fine. The tag goes on the last one.
- [ ] If any command fails, stop. Do not force anything. Copy the message and ask.

### 6. After the push
```bat
git status -sb
git log -1 --oneline --decorate
git ls-remote origin refs/heads/main refs/tags/M59*
```
- [ ] The log line shows `M59`, `main` and `origin/main` together.
- [ ] The change note opens correctly on GitHub.
