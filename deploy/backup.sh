#!/usr/bin/env bash
# Sends a database dump to S3. Runs every night, before each deploy and before `make down`.
set -euo pipefail
cd /opt/plumbline/current
. ./settings
name="backups/$(date -u +%Y-%m-%dT%H%M%SZ).dump"
docker compose exec -T db pg_dump -U plumbline -Fc plumbline > /var/tmp/plumbline.dump
# A dump that can't be listed can't be restored
docker compose exec -T db pg_restore -l < /var/tmp/plumbline.dump | grep -q "TABLE DATA public runs"
aws s3 cp --only-show-errors /var/tmp/plumbline.dump "s3://$BUCKET/$name"
rm -f /var/tmp/plumbline.dump
echo "Backup saved: $name"
