# Run Bite before each commit

The hook runs the `bite` command from your own environment, so install Bite first (`pipx install bite-check`) in a
place where your project's tests run. Then install [pre-commit](https://pre-commit.com), add this to your project's `.pre-commit-config.yaml`, then run `pre-commit install`:

```yaml
repos:
  - repo: https://github.com/connabyss/bite
    rev: vX.Y.Z  # Use the newest release that includes this hook.
    hooks:
      - id: bite-live
```

The hook checks only the change being committed, not older commits. It runs the project's tests with the change and without it, so each commit takes about twice as long as the test run. Set `free_test_command` in `.bite.ini` to use a faster subset.

If no test notices the change, `bite live` exits with 1 and stops the commit. If Bite couldn't check it at all (no test command, the tests already fail, or pytest isn't installed where the hook runs), it exits with 3 and stops the commit too, saying why. That's never a pass. Skip the hook once with `git commit --no-verify`.

Bite also counts new files that have not been added to Git, because pre-commit does not hide them. Keep scratch files outside the project folder or add them to `.gitignore`.
