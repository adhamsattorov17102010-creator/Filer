#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
set -euo pipefail
cd "$(dirname "$0")"
here="$PWD"
: "${ANDROID_HOME:?Provide ANDROID_HOME or export BT and PLATFORM and use the Android SDK directory}"
BT="${BT:-$ANDROID_HOME/build-tools/35.0.0}"
PLATFORM="${PLATFORM:-$ANDROID_HOME/platforms/android-36}"
sdk="$PLATFORM/android.jar"
out="${FILER_OUT:-$here/out}"
mkdir -p "$out"/{lib,librarydex}
out="$(cd "$out" && pwd)"
work="$(mktemp -d "$out/build.XXXXXXXX")"
trap 'rm -rf -- "$work"' EXIT
fetch() {
    if [[ ! -f "$out/lib/$1" ]]; then
        local url="$2"
        if [[ "$url" != https://* ]];then url="https://repo.maven.apache.org/maven2/$2";fi
        curl -fSL --retry 2 "$url" -o "$work/pending"
        printf '%s  %s\n' "$3" "$work/pending" | sha256sum -c -
        mv "$work/pending" "$out/lib/$1"
    fi
    printf '%s  %s\n' "$3" "$out/lib/$1" | sha256sum -c -
}
fetch pdfbox.aar com/tom-roush/pdfbox-android/2.0.27.0/pdfbox-android-2.0.27.0.aar 30277f879cfd571db2a137582c95516a0d4ea6778e945519bc58ca93d57d88c7
fetch bcprov.jar org/bouncycastle/bcprov-jdk15to18/1.83/bcprov-jdk15to18-1.83.jar 048f19e51557d7c08ae9de683cf5ce2b32fda49304afa968ec3737850e228c54
fetch bcutil.jar org/bouncycastle/bcutil-jdk15to18/1.83/bcutil-jdk15to18-1.83.jar e3463d037577f1639a618c5140e021965fb5b1be5a57091571a519647b5c2d92
fetch bcpkix.jar org/bouncycastle/bcpkix-jdk15to18/1.83/bcpkix-jdk15to18-1.83.jar 2d0b476e7c2fd8e75a622f287bf2e386b793720e4172eecc4274cf0b84e95197
fetch tess.aar https://jitpack.io/cz/adaptech/tesseract4android/tesseract4android/4.9.0/tesseract4android-4.9.0.aar bce5d6413a1a5ae3d7240033fbbc851ba3217d0a08d9769400e17a077f42cb2a
fetch eng.traineddata https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/eng.traineddata 7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2
fetch uzb.traineddata https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/uzb.traineddata 96cb975bd8a7d7fab67ce9ec15791b1f7e64c99184e6fa8dc1f91ba2e4559c2d
mkdir -p "$work"/{res/values,res/drawable,res/mipmap-anydpi-v26,gen,classes,dex,assets/tessdata,ocr}
unzip -q "$out/lib/tess.aar" classes.jar 'jni/*' -d "$work/ocr"
mv "$work/ocr/jni" "$work/lib"
cp "$out/lib/"{eng,uzb}.traineddata "$work/assets/tessdata/"
unzip -q "$out/lib/pdfbox.aar" 'assets/*' classes.jar -d "$work"
cp values.xml "$work/res/values/"
cp brand.xml fold.xml "$work/res/drawable/"
cp adaptive.xml "$work/res/mipmap-anydpi-v26/filer.xml"
cp NOTICE.txt PRIVACY.md "$work/assets/"
"$BT/aapt2" compile --dir "$work/res" -o "$work/res.zip"
"$BT/aapt2" link -o "$work/base.apk" -I "$sdk" --manifest AndroidManifest.xml --java "$work/gen" -A "$work/assets" --min-sdk-version 26 --target-sdk-version 36 "$work/res.zip"
javac -encoding UTF-8 --release 8 -Xlint:-options -cp "$sdk:$work/classes.jar:$work/ocr/classes.jar:$out/lib/*" -d "$work/classes" "$work/gen/dev/filer/reader/R.java" Book.java Icons.java MainActivity.java Paper.java Touch.java ShareProvider.java PdfTools.java Paragraphs.java Workbench.java CertificatePdf.java Scan.java Updates.java Workspace.java Reading.java Output.java Study.java Review.java Drafts.java Proof.java Cards.java
jar cf "$work/app.jar" -C "$work/classes" .
"$BT/d8" --release --min-api 26 --output "$work/dex" --lib "$sdk" --classpath "$work/classes.jar" "$work/app.jar" "$work/ocr/classes.jar"
if [[ "${FILER_REUSE_DEX:-0}" != 1 || ! -s "$out/librarydex/classes.dex" ]]; then
   "$BT/d8" -JXmx2200m --release --min-api 26 --output "$out/librarydex" --lib "$sdk" "$work/classes.jar" "$out"/lib/bc*.jar
fi
cp "$out/librarydex/classes.dex" "$work/dex/classes2.dex"
test ! -f "$out/librarydex/classes2.dex"
cp "$work/base.apk" "$out/resources.apk"
cp "$work/app.jar" "$out/app.jar"
(cd "$work/dex" && zip -q -9 ../base.apk classes*.dex)
(cd "$work" && zip -q -9 -r base.apk lib)
"$BT/zipalign" -f -p 4 "$work/base.apk" "$work/aligned.apk"
if [[ -n "${FILER_KEYSTORE:-}" ]]; then
    : "${FILER_PASSWORD_FILE:?Pass the path of a private password file}"
    "$BT/apksigner" sign --v4-signing-enabled false --ks "$FILER_KEYSTORE" --ks-key-alias filer --ks-pass "file:$FILER_PASSWORD_FILE" --out "$work/signed.apk" "$work/aligned.apk"
    "$BT/apksigner" verify --verbose --print-certs "$work/signed.apk"
    mv "$work/signed.apk" "$out/Filer.apk"
else
    mv "$work/aligned.apk" "$out/Filer-unsigned.apk"
fi
