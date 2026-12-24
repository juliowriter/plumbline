#!/bin/bash
# First boot: Docker, Compose, swap and the nightly backup. Deploys do the rest.
set -euxo pipefail
dnf install -y docker
plugins=/usr/local/lib/docker/cli-plugins
mkdir -p $plugins /opt/plumbline/releases
curl -fsSL --retry 5 -o $plugins/docker-compose \
  https://github.com/docker/compose/releases/download/v5.8.1/docker-compose-linux-aarch64
echo "e169103deb35aa6633a78eca0a2a0658275d573dd689a33c839c71badfa00cce  $plugins/docker-compose" | sha256sum -c
chmod +x $plugins/docker-compose
fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab && swapon -a
cat > /etc/systemd/system/plumbline-backup.service <<'UNIT'
[Unit]
Description=Plumbline database backup
[Service]
Type=oneshot
ExecStart=/bin/bash /opt/plumbline/current/backup.sh
UNIT
cat > /etc/systemd/system/plumbline-backup.timer <<'UNIT'
[Unit]
Description=Nightly Plumbline database backup
[Timer]
OnCalendar=*-*-* 07:30:00 UTC
Persistent=true
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now docker plumbline-backup.timer
