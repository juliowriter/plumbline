# AWS Findings

What was checked on the account on 2026-12-23, before designing the deployment.

---

| Question | Result | How |
|---|---|---|
| Do Titan embeddings work? | Yes: `amazon.titan-embed-text-v2:0`, 1024 dimensions, in `us-east-2` | Real call |
| Can GitHub Actions sign in through OIDC? | Allowed by policy; the provider was created later the same day | Policy simulation |
| Are EC2, ECR, SQS, S3, Secrets Manager, Systems Manager, Logs and Budgets allowed? | Yes, in `us-east-2` | Policy simulation |
| Is `t4g.small` available and on the Free plan list? | Yes | Real call |

A simulation shows what policies allow, not that a service will work. Milestone 4 has to confirm it.

When simulating policies, always pass `aws:RequestedRegion`. Without it, the Region policy denies services that really are allowed.

GitHub puts numeric ids in the sign-in subject of new repositories (`repo:owner@id/name@id:...`). A trust policy with only the names never matches.

## Resources created

| Resource | Purpose |
|---|---|
| IAM role `plumbline-embeddings` | Development only. May invoke Titan embeddings and nothing else; assumed for one hour by `scripts/remote-keys.sh` |
| IAM OIDC provider for GitHub Actions | Lets workflows sign in without stored AWS keys |
| IAM role `plumbline-ci` | The evaluation workflow. Same single permission; only this repository's `main` branch and pull requests can assume it |
