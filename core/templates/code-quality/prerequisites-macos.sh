set -euo pipefail
mkdir -p .quality-tools/bin .quality-tools/downloads
curl -fsSL SCC_URL -o .quality-tools/downloads/scc.tar.gz
printf '%s\n' 'SCC_HASH  .quality-tools/downloads/scc.tar.gz' | shasum -a 256 -c -
tar -xzf .quality-tools/downloads/scc.tar.gz -C .quality-tools/bin scc
curl -fsSL SC_URL -o .quality-tools/downloads/shellcheck.tar.xz
printf '%s\n' 'SC_HASH  .quality-tools/downloads/shellcheck.tar.xz' | shasum -a 256 -c -
tar -xJf .quality-tools/downloads/shellcheck.tar.xz -C .quality-tools/downloads
cp .quality-tools/downloads/shellcheck-vSC_VERSION/shellcheck .quality-tools/bin/shellcheck
python3 -m venv .quality-tools/python
.quality-tools/python/bin/python3 -m pip install lizard==LIZARD_VERSION
node -e 'if (Number(process.versions.node.split(".")[0]) < 18) process.exit(1)'
npm install --prefix .quality-tools/npm --no-audit --no-fund jscpd@JSCPD_VERSION
node -e 'const p = require("./.quality-tools/npm/package-lock.json").packages; const pins = {"node_modules/jscpd": "JSCPD_INTEGRITY", "node_modules/jscpd-darwin-arm64": "JSCPD_PLATFORM_INTEGRITY"}; for (const k in pins) { if (!p[k] || p[k].integrity !== pins[k]) { console.error("npm integrity mismatch for " + k); process.exit(1); } }'
CARGO_INSTALL_ROOT=.quality-tools cargo install rust-code-analysis-cli --version RCA_VERSION --locked
export PATH="$PWD/.quality-tools/bin:$PWD/.quality-tools/python/bin:$PWD/.quality-tools/npm/node_modules/.bin:$PATH"
