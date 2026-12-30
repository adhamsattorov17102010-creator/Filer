#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
set -euo pipefail
cd "$(dirname "$0")"
src="$PWD"
out="${FILER_OUT:-$src/out}"
out="$(cd "$out" && pwd)"
[[ -f "$out/app.jar" && -f "$out/resources.apk" ]] || { echo "Run bash build.sh first."; exit 1; }
dir="${FILER_TEST_DIR:-$out/check}"
mkdir -p "$dir"
cd "$dir"
mkdir -p lib test/com/android/tools pdfbox
while read -r digest file url;do
    if [[ ! -f "$file" ]];then
        curl --retry 3 -fLsS "$url" -o "$file.download"
        printf '%s  %s\n' "$digest" "$file.download" | sha256sum --status -c -
        mv "$file.download" "$file"
    fi
    printf '%s  %s\n' "$digest" "$file" | sha256sum --status -c -
    if [[ "$file" == *.aar ]];then unzip -p "$file" classes.jar > "${file%.aar}.jar";fi
done < "$src/checks.lock"
unzip -oq "$out/lib/pdfbox.aar" classes.jar 'assets/*' -d pdfbox
cat > test/com/android/tools/test_config.properties <<CONFIG
android_resource_apk=$out/resources.apk
android_merged_manifest=$src/AndroidManifest.xml
android_merged_assets=$PWD/pdfbox/assets
android_custom_package=dev.filer.reader
CONFIG
unzip -p "$out/lib/tess.aar" classes.jar >tess-classes.jar
cp="test:tess-classes.jar:$out/app.jar:pdfbox/classes.jar:$out/lib/bcutil.jar:$out/lib/bcpkix.jar:$out/lib/bcprov.jar:lib/*:$PWD/android-all-15-robolectric-12650502.jar"
javac -proc:none -encoding UTF-8 -cp "$cp" -d test "$src/Check.java"
java --add-opens java.base/java.io=ALL-UNNAMED --add-opens java.base/java.lang=ALL-UNNAMED \
    -Xmx1700m -Djava.awt.headless=true -Drobolectric.offline=true \
    -Drobolectric.dependency.dir="$PWD" -Drobolectric.usePreinstrumentedJars=false \
    -cp "$cp" org.junit.runner.JUnitCore dev.filer.reader.Check

