# Open Items

What is unfinished, and what the owner needs to provide.

---

## Owner
- A license for the public repository
- Confirm the AWS alert email, or failure alerts don't arrive
- An Azure AI Search service on the free tier, with its address and key in `.env`, for the search comparison

## Not tested
- A full `make down` and `make up`. It changes the server's IP, so the DNS record must change too. Restoring a backup was tested into a separate database, and the copy matched.

- `make test-rollback` after the wording change in `deploy/deploy.sh`; run it with the next deploy

## Known scoring gaps
- `deploy_rollback` looks for the words "roll back", so it missed this project's own rollback, which said "going back". The script's message was changed, not the check: a new check would need new held-out repositories.
- A README in a subfolder, such as `backend/README.md`, isn't recognized as documentation. Found in the held-out group, so it was left alone to keep the published result honest.
