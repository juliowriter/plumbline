#!/usr/bin/env bash
# infra.sh plan|up|down|test-rollback: the AWS environment. `down` keeps reports, backups and images.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH" AWS_PROFILE="${AWS_PROFILE:-plumbline}" AWS_REGION=us-east-2
eval "$(aws configure export-credentials --format env)" # Terraform can't read every kind of login
unset AWS_PROFILE
account=$(aws sts get-caller-identity --query Account --output text)
state="plumbline-state-$account"

setting() { sed -n "s/^$1=//p" infra/local.env | tail -1 | tr -d "\"' \r"; }
tf() { terraform "-chdir=infra/$1" "${@:2}"; }
confirm() { read -rp "$1 Type '$2' to go on: " answer; [ "$answer" = "$2" ] || { echo "Stopped"; exit 1; }; }

bootstrap() {
  if ! aws s3api head-bucket --bucket "$state" > /dev/null 2>&1; then
    aws s3api create-bucket --bucket "$state" --create-bucket-configuration "LocationConstraint=$AWS_REGION" > /dev/null
    aws s3api put-public-access-block --bucket "$state" --public-access-block-configuration \
      BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
    aws s3api put-bucket-versioning --bucket "$state" --versioning-configuration Status=Enabled
  fi
  for part in base site; do tf "$part" init -input=false -reconfigure "-backend-config=bucket=$state" > /dev/null; done
}

secrets() { # through stdin, so no value shows up in a command line or in the Terraform state
  local old
  old=$(aws secretsmanager get-secret-value --secret-id plumbline --query SecretString --output text 2> /dev/null || echo '{}')
  { echo "$old"; cat infra/local.env; } | python3 -I -c '
import json, secrets, sys
old = json.loads(sys.stdin.readline())
new = dict(l.strip().split("=", 1) for l in sys.stdin if "=" in l and not l.startswith("#"))
new = {k: v.strip("\"\x27 ") for k, v in new.items() if k != "ALERT_EMAIL"}
for name in ("ANTHROPIC_API_KEY", "GITHUB_TOKEN"):
    if not new.get(name): sys.exit(f"{name} is missing in infra/local.env")
for name in ("POSTGRES_PASSWORD", "VISITOR_SECRET"):
    new[name] = old.get(name) or secrets.token_hex(24)
json.dump(new, sys.stdout)' | aws secretsmanager put-secret-value --secret-id plumbline --secret-string file:///dev/stdin > /dev/null
}

[ -f infra/local.env ] || { echo "Copy infra/local.env.example to infra/local.env first" >&2; exit 1; }
TF_VAR_alert_email=$(setting ALERT_EMAIL); export TF_VAR_alert_email

case "${1:-}" in
  plan) bootstrap; tf base plan; tf site plan ;;
  up)
    # The server must never be able to read private repositories
    private=$(curl -fsS -H @<(printf 'Authorization: Bearer %s' "$(setting GITHUB_TOKEN)") \
      'https://api.github.com/user/repos?visibility=private&per_page=1' | tr -d ' \n')
    [ "$private" = "[]" ] || { echo "GITHUB_TOKEN can see private repositories; use one with public access only" >&2; exit 1; }
    bootstrap
    tf base apply
    tf site apply
    secrets
    echo "The site's address is $(tf site output -raw ip). Point the DNS record there, then run: make deploy"
    ;;
  down)
    bootstrap
    instance=$(tf site output -raw instance)
    confirm "This removes the server, queue and secrets. A database backup is saved first." plumbline
    id=$(aws ssm send-command --instance-ids "$instance" --document-name AWS-RunShellScript \
      --parameters 'commands=["bash /opt/plumbline/current/backup.sh"]' --query Command.CommandId --output text)
    aws ssm wait command-executed --command-id "$id" --instance-id "$instance" || true
    result=$(aws ssm get-command-invocation --command-id "$id" --instance-id "$instance" \
      --query '[Status,StandardOutputContent]' --output text)
    echo "$result"
    grep -q "^Success.*Backup saved" <<< "$(tr '\n' ' ' <<< "$result")" || { echo "No backup, so nothing was removed" >&2; exit 1; }
    tf site destroy
    ;;
  test-rollback)
    bootstrap
    instance=$(tf site output -raw instance)
    params=$(python3 -I -c '
import base64, json
files = {"deploy.sh": "deploy/deploy.sh", "test.sh": "scripts/test-rollback.sh"}
lines = ["d=$(mktemp -d)"]
for name, path in files.items():
    text = base64.b64encode(open(path, "rb").read()).decode()
    lines.append(f"echo {text} | base64 -d > $d/{name}")
print(json.dumps({"commands": [*lines, "bash $d/test.sh $d/deploy.sh"], "executionTimeout": ["900"]}))')
    id=$(aws ssm send-command --instance-ids "$instance" --document-name AWS-RunShellScript \
      --parameters "$params" --query Command.CommandId --output text)
    status=Pending
    while [[ "$status" =~ ^(Pending|InProgress|Delayed)$ ]]; do
      sleep 5
      status=$(aws ssm get-command-invocation --command-id "$id" --instance-id "$instance" --query Status --output text)
    done
    aws ssm get-command-invocation --command-id "$id" --instance-id "$instance" \
      --query '[StandardOutputContent,StandardErrorContent]' --output text
    [ "$status" = "Success" ]
    ;;
  *) echo "usage: $0 plan|up|down|test-rollback" >&2; exit 2 ;;
esac
