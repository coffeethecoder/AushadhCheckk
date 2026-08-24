# Parked deploy pipeline

`deploy.yml.parked` is a complete, working GitHub Actions deploy workflow. It
lives here rather than in `.github/workflows/` **on purpose**: GitHub only reads
workflows from that directory, so while the file sits here it cannot run, cannot
be triggered by anyone with repository write access, and cannot appear in the
Actions tab. It is inert by location rather than by a commented-out trigger,
which is a much harder thing to undo by accident.

It is version-controlled so it cannot be lost and the team can review it before
it ever has the power to do anything.

## Activating it

Do this only once the EC2 host exists and its `.env` is in place.

```bash
git mv infra/deploy/deploy.yml.parked .github/workflows/deploy.yml
```

Then, in **Settings → Secrets and variables → Actions**, add the four secrets
the workflow checks for on its first step:

| Secret | What it is |
|---|---|
| `DEPLOY_HOST` | Public DNS or IP of the instance |
| `DEPLOY_USER` | SSH user, typically `ubuntu` or `ec2-user` |
| `DEPLOY_SSH_KEY` | Private key in PEM form, including the header and footer lines |
| `DEPLOY_PATH` | Absolute path to the checkout on the host |

Application secrets — `JWT_SECRET`, the database password, `ADMIN_EMAILS` —
deliberately do **not** go into GitHub Actions. They live in `.env` on the host
at mode 600, so a compromised workflow run cannot read them (CLAUDE.md §3.8).

## Before the first real deploy

- **Require approval.** The job declares `environment: production`; add required
  reviewers under Settings → Environments so a deploy needs a second person.
  Worth doing before the secrets exist, not after.
- **Keep it manual.** There is no `push` trigger, and that is the right default
  for a project whose most important day is a live demo. Enable one only after
  several manual deploys have been boring.
- **`.env` must already exist on the host.** The workflow refuses to deploy
  without it rather than starting a stack that comes up misconfigured and fails
  as confusing 500s.

## What it does

Builds on the host over SSH instead of pushing to a registry, which keeps a
registry credential out of the pipeline entirely. Then: fetch the requested ref,
build, run `alembic upgrade head` *before* starting the new backend so the schema
is never behind the code, start the stack, and gate success on `/ready`
returning 200. It prunes old images but never volumes — those hold the database
and the model weights.
