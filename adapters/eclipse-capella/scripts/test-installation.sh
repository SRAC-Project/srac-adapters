#!/usr/bin/env bash
set -euo pipefail
adapter_root="$(cd "$(dirname "$0")/.." && pwd)"
test_root="${RUNNER_TEMP}/srac-capella${SRAC_TEST_SUFFIX:-}"
mkdir -p "$test_root/product" "$test_root/sample" "$test_root/results"
mirror=https://ftp2.osuosl.org/pub/eclipse
curl -fL --retry 3 "$mirror/capella/core/products/releases/7.0.1/capella-7.0.1.202503211540-linux-gtk-x86_64.tar.gz" -o "$test_root/capella.tar.gz"
curl -fL --retry 3 "$mirror/capella/samples/7.0.0/InFlightEntertainmentSystem.zip" -o "$test_root/sample.zip"
sha256sum "$test_root/capella.tar.gz" "$test_root/sample.zip" > "$test_root/results/downloads.sha256"
tar -xzf "$test_root/capella.tar.gz" -C "$test_root/product"
unzip -q "$test_root/sample.zip" -d "$test_root/sample"
launcher="$(find "$test_root/product" -type f -name capella -print -quit)"
test -n "$launcher"
chmod +x "$launcher"
product="$(dirname "$launcher")"
xvfb-run -a "$launcher" -vm "$JAVA_HOME/bin/java" -nosplash -application org.eclipse.equinox.p2.director -repository "${SRAC_P2_REPOSITORY:-file:$adapter_root/repository/target/repository}" -installIU org.srac.adapter.capella.feature.feature.group -consoleLog
xvfb-run -a "$launcher" -vm "$JAVA_HOME/bin/java" -nosplash -application org.eclipse.equinox.p2.director -listInstalledRoots -consoleLog > "$test_root/results/installed-roots.txt"
grep org.srac.adapter.capella.feature.feature.group "$test_root/results/installed-roots.txt"
mkdir -p "$product/dropins"
cp "$adapter_root"/smoke/target/org.srac.adapter.capella.smoke-*.jar "$product/dropins/"
model="$(find "$test_root/sample" -type f \( -name '*.capella' -o -name '*.melodymodeller' \) -print -quit)"
test -n "$model"
xvfb-run -a "$launcher" -vm "$JAVA_HOME/bin/java" -clean -nosplash -data "$test_root/workspace" -application org.srac.adapter.capella.smoke.verify -consoleLog -vmargs "-Dsrac.sample=$model" "-Dsrac.results=$test_root/results"
python3 - "$test_root/results" <<'PY'
import hashlib, json, pathlib, sys
folder = pathlib.Path(sys.argv[1])
evidence = folder / "manifest.json"
data = json.loads(evidence.read_text())
manifest = json.loads((folder / "manifest.json.manifest.json").read_text())
assert data["coverage"]["safetyDeterminationPerformed"] is False
assert len(data["objects"]) > 100
assert manifest["files"][0]["sha256"] == hashlib.sha256(evidence.read_bytes()).hexdigest()
assert manifest["files"][0]["sizeBytes"] == evidence.stat().st_size
print("PASS: evidence JSON and manifest verified")
PY
