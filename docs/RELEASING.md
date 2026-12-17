# Releasing

One roadmap step (`docs/IMPLEMENTATION_PLAN.md`, section 0.2) is one branch, one PR and one release. A PR that touches DynamoDB or the instance merges only after its manual test cases pass.

## 1. Run `sentinel` on the laptop

Manual test cases run the branch's `sentinel` with keys from aws-vault. In PowerShell from the repo root, put the venv on `PATH` once per terminal (aws-vault starts `sentinel` as a child process, which looks it up there):

```powershell
$env:Path = "$PWD\.venv\Scripts;$env:Path"
aws-vault exec sentinel-deploy -- sentinel market scan --limit 10 --format telegram
```

## 2. Push and open the PR

Fill the body from `.github/pull_request_template.md` (What and why, Changes, Checked, After merge) in a file outside the repo, then:

```bash
gh pr create --base main --head feat/<short-name> --title "feat: <summary>" --body-file <path-to-body.md>
```

Wait for CI to pass and for the manual test cases named in the PR body.

## 3. Merge and release

In the PR that is being released, bump `__version__` in `sentinel/__init__.py` (so that `sentinel --version` matches the tag) and list what is in the release in the PR body. Versions follow SemVer, still `0.y.z` (in development): `z` for small fixes, `y` for new features or removed commands, and `1.0.0` once the CLI is stable.

Squash-merge on GitHub. Then, once the maintainer agrees, make the release: GitHub tags the merge commit and publishes the notes, so there is no local tag and no tag push:

```bash
gh release create vX.Y.Z --target main --title "vX.Y.Z" --notes-file <path-to-notes.md>
```

The notes can be the "what is in the release" part of the PR body.

## 4. Update the instance

Connect with `aws ssm start-session --target <instance-id>`, then `sudo -iu ubuntu`. `~/sentinel/src` is a shallow clone at a tag (`openclaw/bootstrap.sh`), so fetch the new tag and reinstall:

```bash
git -C ~/sentinel/src fetch --depth 1 origin tag vX.Y.Z
git -C ~/sentinel/src checkout vX.Y.Z
~/sentinel/venv/bin/pip install --quiet -c ~/sentinel/src/constraints.txt -e ~/sentinel/src[ec2]
git -C ~/sentinel/src describe --tags
```

If the PR changed `openclaw/workspace/` files, copy them into `~/.openclaw/workspace/` and send `/new` in Telegram. Copy only the changed files: `USER.md` and `memory/` stay as they are on the instance.

### Update the instance from `main` between releases (no tag)

For a merged change that is not released yet. Connect as in step 4, then:

```bash
git -C ~/sentinel/src fetch --depth 1 origin main
git -C ~/sentinel/src checkout FETCH_HEAD
~/sentinel/venv/bin/pip install --quiet -c ~/sentinel/src/constraints.txt -e ~/sentinel/src[ec2]
git -C ~/sentinel/src log --oneline -1
```

Check that the printed commit is the merge you expect. Only if the change touched `openclaw/workspace/` files, copy them (never over `USER.md` or `memory/`) and send `/new` in Telegram:

```bash
cp ~/sentinel/src/openclaw/workspace/{AGENTS,SOUL,IDENTITY,TOOLS}.md ~/.openclaw/workspace/
cp -r ~/sentinel/src/openclaw/workspace/skills ~/.openclaw/workspace/
```

A rebuilt instance installs the newest tag, which is older than `main` after changes like these: release `main` (step 3) before a rebuild.

## 5. Smoke test

```bash
~/sentinel/venv/bin/sentinel health --format telegram
~/sentinel/venv/bin/sentinel snapshot BTC --format telegram
~/sentinel/venv/bin/sentinel market scan --limit 10 --format telegram
```

Then ask one question in Telegram. Finish with the PR's "After merge" steps and its post-merge test cases.
