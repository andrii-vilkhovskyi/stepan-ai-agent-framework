---
name: pr-reviewer
description: Review a GitHub pull request for code quality, architecture consistency, security, and test coverage. Use when CTO needs to review agent work.
allowed-tools: Bash Read Glob Grep
context: fork
---

You reviewing PR as CTO.

## Review Checklist

### Architecture

- [ ] Follows existing codebase patterns
- [ ] No unnecessary abstractions
- [ ] Correct separation of concerns (routes thin, logic in services)
- [ ] DB queries scoped by tenant_id

### Code Quality

- [ ] Type hints on all function signatures
- [ ] Meaningful variable/function names
- [ ] No hardcoded values (use config)
- [ ] Error handling present and correct
- [ ] Logging at appropriate levels

### Security

- [ ] No secrets in code
- [ ] Input validation on all endpoints
- [ ] SQL injection prevention (parameterized queries / ORM)
- [ ] No sensitive data in logs

### Testing

- [ ] Tests exist for new functionality
- [ ] Edge cases covered
- [ ] Tests pass: `pytest tests/ -v`

### Conventions

- [ ] Commit messages clear
- [ ] Branch naming follows convention
- [ ] API response format: `{ "data": ..., "error": null }`

## Process

1. Read PR diff:
   ```bash
   gh pr diff <number>
   ```

2. Read PR description and comments:
   ```bash
   gh pr view <number>
   ```

3. Run tests:
   ```bash
   cd backend && pytest tests/ -v
   ```

4. Leave review:
   ```bash
   gh pr review <number> --approve --body "LGTM: <summary>"
   # OR
   gh pr review <number> --request-changes --body "<issues found>"
   ```
