#!/usr/bin/env bash
set -euo pipefail
controls=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
target=$1
mkdir -p -- "$target"
cd -- "$target"
apt-get download ngspice=42+ds-3build1 libgomp1=14.2.0-4ubuntu2~24.04.1 \
    libice6=2:1.0.10-1build3 libsm6=2:1.2.3-1build3 libxaw7=2:1.0.14-1build2 \
    libxft2=2.3.6-1build1 libxmu6=2:1.1.3-3build2 libxpm4=1:3.5.17-1ubuntu0.24.04.2 \
    libxrender1=1:0.9.10-1.1ubuntu0.1 libxt6t64=1:1.2.1-1.2build1
sha256sum -c "$controls/ngspice_ubuntu_noble.sha256"
while read -r checksum package; do
    dpkg-deb -x "$package" runtime
done < "$controls/ngspice_ubuntu_noble.sha256"
export LD_LIBRARY_PATH="$PWD/runtime/usr/lib/x86_64-linux-gnu"
runtime/usr/bin/ngspice -v
