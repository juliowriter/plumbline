#!/usr/bin/env bash
# Sends development keys to the container server through stdin, so they never show up in
# a command line. AWS gets one-hour credentials that can only call the embedding model.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH" AWS_PROFILE="${AWS_PROFILE:-plumbline}"

key=$(sed -n 's/^ANTHROPIC_API_KEY=//p' .env | tail -1 | tr -d "\"' \r")
[ -n "$key" ] || { echo "ANTHROPIC_API_KEY is missing in .env" >&2; exit 1; }

arn=$(aws iam get-role --role-name plumbline-embeddings --query Role.Arn --output text)
creds=$(aws sts assume-role --role-arn "$arn" --role-session-name dev --duration-seconds 3600 \
  --query 'Credentials.[AccessKeyId,SecretAccessKey,SessionToken]' --output text)
read -r id secret token <<<"$creds"

printf '[default]\naws_access_key_id=%s\naws_secret_access_key=%s\naws_session_token=%s\n' \
  "$id" "$secret" "$token" |
  ssh "$REMOTE" "umask 077; mkdir -p '$REMOTE_DIR/.aws-dev' && cd '$REMOTE_DIR/.aws-dev' &&
    cat > new && chown -R 10001 . && mv -f new credentials"

# The GitHub token stays here: it can read private repositories
grep -E '^(ANTHROPIC_API_KEY|LANGFUSE_[A-Z_]+)=.' .env |
  ssh "$REMOTE" "umask 077; cd '$REMOTE_DIR' && new=\$(cat) &&
    { grep -vE '^(ANTHROPIC_API_KEY|LANGFUSE_[A-Z_]+)=' .env; echo \"\$new\"; } > .env.new &&
    mv -f .env.new .env"
echo "Keys sent; the embedding credentials last one hour."
