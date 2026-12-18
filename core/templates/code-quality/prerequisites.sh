set -euo pipefail
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq curl ca-certificates xz-utils
mkdir -p .quality-tools/bin .quality-tools/downloads
curl -fsSL PYTHON_URL -o .quality-tools/downloads/python.tar.gz
printf '%s\n' 'PYTHON_HASH  .quality-tools/downloads/python.tar.gz' | sha256sum -c -
mkdir -p .quality-tools/python
tar -xzf .quality-tools/downloads/python.tar.gz -C .quality-tools/python --strip-components=1
export PATH="$PWD/.quality-tools/python/bin:$PWD/.quality-tools/bin:$PATH"
python3 -m pip install --prefix "$PWD/.quality-tools/python" lizard==LIZARD_VERSION
curl -fsSL NODE_URL -o .quality-tools/downloads/node.tar.xz
printf '%s\n' 'NODE_HASH  .quality-tools/downloads/node.tar.xz' | sha256sum -c -
mkdir -p .quality-tools/node
tar -xJf .quality-tools/downloads/node.tar.xz -C .quality-tools/node --strip-components=1
export PATH="$PWD/.quality-tools/node/bin:$PATH"
node -e 'if (Number(process.versions.node.split(".")[0]) < 18) process.exit(1)'
npm install --prefix .quality-tools/npm --no-audit --no-fund jscpd@JSCPD_VERSION
node -e 'const p = require("./.quality-tools/npm/package-lock.json").packages; const pins = {"node_modules/jscpd": "JSCPD_INTEGRITY", "node_modules/jscpd-linux-x64-gnu": "JSCPD_PLATFORM_INTEGRITY"}; for (const k in pins) { if (!p[k] || p[k].integrity !== pins[k]) { console.error("npm integrity mismatch for " + k); process.exit(1); } }'
export PATH="$PWD/.quality-tools/npm/node_modules/.bin:$PATH"
curl -fsSL SCC_URL -o .quality-tools/downloads/scc.tar.gz
printf '%s\n' 'SCC_HASH  .quality-tools/downloads/scc.tar.gz' | sha256sum -c -
tar -xzf .quality-tools/downloads/scc.tar.gz -C .quality-tools/bin scc
curl -fsSL RCA_URL -o .quality-tools/downloads/rca.tar.gz
printf '%s\n' 'RCA_HASH  .quality-tools/downloads/rca.tar.gz' | sha256sum -c -
tar -xzf .quality-tools/downloads/rca.tar.gz -C .quality-tools/bin
curl -fsSL SC_URL -o .quality-tools/downloads/shellcheck.tar.xz
printf '%s\n' 'SC_HASH  .quality-tools/downloads/shellcheck.tar.xz' | sha256sum -c -
tar -xJf .quality-tools/downloads/shellcheck.tar.xz -C .quality-tools/downloads
cp .quality-tools/downloads/shellcheck-vSC_VERSION/shellcheck .quality-tools/bin/shellcheck
export CODE_QUALITY_PROFILE=linux-bash-5.2.21
