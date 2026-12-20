#!/usr/bin/env bash
# PiCast Mesh installer for Raspberry Pi OS Lite (Bookworm, 64-bit).
#
#   curl -sSL https://raw.githubusercontent.com/bsteinmann/PiCast-Mesh/main/install.sh | sudo bash
#
# Environment:
#   PICAST_REF   git tag or branch to install (default: main)
#
# Status: skeleton for milestone M2, not yet tested on a Raspberry Pi.
# Everything runs inside main(), so a cut-off download cannot execute half a script.

set -euo pipefail

REPO="https://github.com/bsteinmann/PiCast-Mesh"
REF="${PICAST_REF:-main}"
PREFIX="/opt/picast"
SERVICE_USER="picast"

require_root() {
    if [ "$(id -u)" -ne 0 ]; then
        echo "Please run as root (sudo)." >&2
        exit 1
    fi
}

install_packages() {
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        python3 python3-venv python3-pip mpv ffmpeg avahi-daemon avahi-utils \
        cec-utils poppler-utils network-manager ca-certificates curl
}

create_user() {
    if ! id "$SERVICE_USER" >/dev/null 2>&1; then
        useradd --system --create-home --home-dir /var/lib/picast \
            --shell /usr/sbin/nologin "$SERVICE_USER"
    fi
    usermod -aG video,render,audio "$SERVICE_USER"
}

install_app() {
    python3 -m venv "$PREFIX/venv"
    local source_dir
    source_dir="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"
    if [ -n "$source_dir" ] && [ -f "$source_dir/pyproject.toml" ]; then
        "$PREFIX/venv/bin/pip" install --upgrade "$source_dir"
        install -d "$PREFIX/mpv-scripts"
        install -m 0644 "$source_dir"/mpv-scripts/*.lua "$PREFIX/mpv-scripts/"
        install -m 0644 "$source_dir/system/picastd.service" /etc/systemd/system/picastd.service
        install -m 0440 "$source_dir/system/picast-sudoers" /etc/sudoers.d/picast
    else
        local tmp
        tmp="$(mktemp -d)"
        trap 'rm -rf "$tmp"' EXIT
        curl -sSL "$REPO/archive/$REF.tar.gz" | tar -xz -C "$tmp" --strip-components=1
        "$PREFIX/venv/bin/pip" install --upgrade "$tmp"
        install -d "$PREFIX/mpv-scripts"
        install -m 0644 "$tmp"/mpv-scripts/*.lua "$PREFIX/mpv-scripts/"
        install -m 0644 "$tmp/system/picastd.service" /etc/systemd/system/picastd.service
        install -m 0440 "$tmp/system/picast-sudoers" /etc/sudoers.d/picast
    fi
    visudo -cf /etc/sudoers.d/picast >/dev/null
}

enable_service() {
    systemctl daemon-reload
    systemctl enable --now avahi-daemon.service
    systemctl enable --now picastd.service
}

main() {
    require_root
    install_packages
    create_user
    install -d -o root -g root "$PREFIX"
    install_app
    enable_service
    echo "PiCast Mesh is running. Open http://$(hostname).local:8080 in a browser."
}

main "$@"
