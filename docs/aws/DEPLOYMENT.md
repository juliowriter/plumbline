# Deployment

How the site runs on AWS, and how to bring it up, deploy, restore and take it down. Read before changing `infra/`, `deploy/` or the Deploy workflow. The account rules in [RULES.md](RULES.md) apply too.

---

## Parts

| Part | Holds | Removed by `make down` |
|---|---|---|
| State bucket | Terraform state; created by `scripts/infra.sh` | No |
| `infra/base` | Data bucket (reports, backups), image repository, GitHub deploy role | No |
| `infra/site` | `t4g.small` server, fixed IP, SQS queue and dead-letter queue, secret, logs, alarms, budget | Yes |

The server runs Caddy (HTTPS), the API, the worker and PostgreSQL with `deploy/compose.yaml`. Only ports 80 and 443 are open. There is no SSH: use Session Manager.

## Commands

| Command | Does |
|---|---|
| `make plan` | Shows changes. Creates the state bucket the first time |
| `make up` | Creates or updates everything, stores the secrets, prints the IP. Terraform asks before each part |
| `make deploy` | Starts the Deploy workflow for the current commit; refuses unless every check passed |
| `make test-rollback` | Runs the local `deploy/deploy.sh` with two broken versions on the live server and checks that both are undone. Run it after changing the deploy |
| `make down` | Saves a backup, confirms it, then removes the site. Stops if the backup fails |

Secrets come from `infra/local.env` (not in git). They go to Secrets Manager through stdin and never reach the Terraform state. After changing one, run `make up` and `make deploy`.

After `make down` and `make up` the site has a new IP, so the DNS record must change. The first deploy restores the newest backup.

## Deploy steps (`deploy/deploy.sh`)

1. Back up the database.
2. Start the new version beside the live one and test it. A failure stops here and visitors notice nothing.
3. Switch. Caddy holds requests while the API restarts. The worker gets four minutes to finish its review.
4. Check the API and the worker. If either is unhealthy, the previous release starts again and the deploy fails.

**The smoke test applies new migrations to the live database** while the old version still runs, and a rollback doesn't undo them. So migrations may only add things, which `tests/unit/test_migrations.py` checks; remove a column one release after the code stops using it.

GitHub's role can only push images and run the `plumbline-deploy` document with a commit id, never a free command.

## Backups

Every night at 07:30 UTC and before each deploy, kept 30 days in `backups/`. To restore an older one, copy it to a newer name in `backups/`, then run `make down` and `make up`.

## Cost

About $18 a month: server $12.26, public IP $3.65, disk $1.60, secret $0.40, and cents for images, storage and logs. The budget alert ignores credits, so it shows the real cost.
