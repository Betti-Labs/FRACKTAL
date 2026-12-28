# Fracktal Bug Report Template

```markdown
## Summary
One sentence that describes the bug.

## Steps to reproduce
1.
2.
3.

## Expected behavior
What should happen.

## Actual behavior
What happened instead. Paste the exact error text.

## Environment
- Fracktal version (`fracktal version`):
- OS and version:
- Python version:
- Agent and version:
- Install method:
- Database path (do NOT attach the database or memory content unless you
  choose to; it can contain private project data):

## Diagnostics output
Paste `fracktal diagnostics` and `fracktal doctor` output.
Remove private paths if needed.

## Logs / screenshots
- Hook error: rerun the hook with `--strict` and paste stderr.
- Desktop: open browser developer tools → Console and Network, paste errors.
- Include line numbers if you saw a Python traceback.

## Data loss or integrity impact
- Did a saved memory disappear or fail to load? Yes / No
- Did `fracktal doctor` report a failure? Yes / No
- Is a backup available? Yes / No (path: )

## Anything else
```

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
