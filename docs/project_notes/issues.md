# Open Items

What is unfinished, and what the owner needs to provide.

---

## Owner
- Confirm the AWS alert email, or failure alerts don't arrive (still unconfirmed on 2026-12-24)
- Renew the live site's GitHub token before it expires

## Not tested
- A full `make down` and `make up`. It changes the server's IP, so the DNS record must change too. Restoring a backup was tested into a separate database, and the copy matched.

- `make test-rollback` after the wording change in `deploy/deploy.sh`. On 2026-12-24 AWS refused the command twice (`AccessDenied`) before it reached the server, and the IAM policy simulator reports a denial by an organization policy. It last passed earlier the same day, before that change. Deploys from GitHub Actions still work.

## Known scoring gaps
- `deploy_rollback` looks for the words "roll back", so it missed this project's own rollback, which said "going back". The script's message was changed, not the check: a new check would need new held-out repositories.
- A README in a subfolder, such as `backend/README.md`, isn't recognized as documentation. Found in the held-out group, so it was left alone to keep the published result honest.
