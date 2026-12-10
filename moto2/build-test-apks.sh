#!/usr/bin/env bash
set -euo pipefail
shopt -s nullglob

fail() {
    printf '%s\n' "$*" >&2
    exit 1
}

native_path() {
    if command -v cygpath >/dev/null 2>&1; then
        cygpath -am "$1"
    else
        printf '%s\n' "$1"
    fi
}

export MSYS2_ARG_CONV_EXCL='*'
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
original=$root/../waze-apks
stage=$root/build
out=$root/test-apks
base=$original/waze.apk
[[ -f "$base" ]] || base=$original/base.apk
arm64=$original/split_config.arm64_v8a.apk
[[ -f "$base" && -f "$arm64" ]] || fail 'Place the original base and ARM64 APKs in waze-apks/.'

: "${JAVA_HOME:?Set JAVA_HOME to your JDK installation}"
: "${ANDROID_HOME:?Set ANDROID_HOME to your Android SDK installation}"
if command -v cygpath >/dev/null 2>&1; then
    JAVA_HOME=$(cygpath -u "$JAVA_HOME")
    ANDROID_HOME=$(cygpath -u "$ANDROID_HOME")
fi
java=$JAVA_HOME/bin/java
javac=$JAVA_HOME/bin/javac
keytool=$JAVA_HOME/bin/keytool
python=${PYTHON:-}
if [[ -z "$python" ]]; then
    for candidate in python3 python; do
        if "$candidate" -c 'import sys; sys.exit(sys.version_info.major != 3)' >/dev/null 2>&1; then
            python=$candidate
            break
        fi
    done
fi
[[ -n "$python" ]] || fail 'Python 3 is required. Set PYTHON if it is outside PATH.'
command -v node >/dev/null || fail 'Node.js is required.'

expected_hash=1f750512e91edc28e0eccd9ee939068369aa9e397298296c7bc05687856ac094
base_hash=$("$python" -c 'import hashlib, sys; print(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest())' "$(native_path "$base")")
[[ "$base_hash" == "$expected_hash" ]] || fail "Use the original Waze 5.28.5.0 base APK (SHA-256 $expected_hash)."

apktool_jar=${APKTOOL_JAR:-}
if [[ -z "$apktool_jar" ]]; then
    apktool=$(command -v apktool || command -v apktool.bat || true)
    [[ -z "$apktool" ]] || apktool_jar=$(dirname -- "$apktool")/apktool.jar
fi
[[ -f "$apktool_jar" ]] || fail 'Set APKTOOL_JAR to the Apktool 3.0.3 JAR.'

platform_jars=("$ANDROID_HOME"/platforms/*/android.jar)
build_tools=("$ANDROID_HOME"/build-tools/*/lib/d8.jar)
(("${#platform_jars[@]}" && "${#build_tools[@]}")) || fail 'Install an Android SDK platform and Build Tools.'
android_jar=$(printf '%s\n' "${platform_jars[@]}" | sort -V | tail -n 1)
d8=$(printf '%s\n' "${build_tools[@]}" | sort -V | tail -n 1)
tools=$(dirname -- "$(dirname -- "$d8")")
zipalign=$tools/zipalign

temp_root=$(cd -- "${TMPDIR:-${TEMP:-/tmp}}" && pwd -P)
scratch=$(mktemp -d "$temp_root/moto2-build-XXXXXXXX")
cleanup() {
    local resolved
    resolved=$(cd -- "$scratch" && pwd -P) || return
    if [[ "${resolved%/*}" == "$temp_root" && "${resolved##*/}" == moto2-build-* ]]; then
        find "$resolved" -depth -delete
    fi
}
trap cleanup EXIT

mkdir -p -- "$scratch/classes" "$scratch/d8" "$scratch/signed" "$stage" "$out"
node "$(native_path "$root/tools/compile-locales.js")" \
    "$(native_path "$root/locales")" "$(native_path "$scratch/Moto2Strings.java")"
decoded=$scratch/decoded
"$java" -jar "$(native_path "$apktool_jar")" d -r --no-assets \
    -p "$(native_path "$scratch/framework")" -o "$(native_path "$decoded")" "$(native_path "$base")"
"$python" "$(native_path "$root/patch-waze.py")" "$(native_path "$decoded")"

sources=("$(native_path "$scratch/Moto2Strings.java")")
for source in "$root"/*.java; do
    sources+=("$(native_path "$source")")
done
"$javac" -encoding UTF-8 --release 17 -classpath "$(native_path "$android_jar")" \
    -d "$(native_path "$scratch/classes")" "${sources[@]}"
classes=()
while IFS= read -r -d '' class; do
    classes+=("$(native_path "$class")")
done < <(find "$scratch/classes" -type f -name '*.class' -print0)
"$java" -cp "$(native_path "$d8")" com.android.tools.r8.D8 --lib "$(native_path "$android_jar")" \
    --min-api 33 --output "$(native_path "$scratch/d8")" "${classes[@]}"
for dex in 5 6 7; do
    "$java" -cp "$(native_path "$apktool_jar")" "$(native_path "$root/tools/AssembleSmali.java")" \
        "$(native_path "$decoded/smali_classes$dex")" "$(native_path "$scratch/classes$dex.dex")"
done
"$python" "$(native_path "$root/tools/package-apks.py")" \
    "$(native_path "$base")" "$(native_path "$arm64")" "$(native_path "$scratch")"

key=$root/moto2-test.p12
if [[ ! -f "$key" && -f "$stage/moto2-test.p12" ]]; then
    cp -- "$stage/moto2-test.p12" "$key"
fi
if [[ ! -f "$key" ]]; then
    "$keytool" -genkeypair -keystore "$(native_path "$key")" -storepass android -alias moto2-test \
        -dname 'CN=Moto II Test' -keyalg RSA -keysize 2048 -validity 3650
fi
signer=$(native_path "$tools/lib/apksigner.jar")
for apk in "$scratch/base-unsigned.apk" "$original"/split_config.*.apk; do
    name=${apk##*/}
    input=$apk
    case "$name" in
        base-unsigned.apk) name=base.apk ;;
        split_config.arm64_v8a.apk) input=$scratch/arm64-unsigned.apk ;;
    esac
    aligned=$scratch/aligned-$name
    signed=$scratch/signed/$name
    "$zipalign" -P 16 -f 4 "$(native_path "$input")" "$(native_path "$aligned")"
    "$java" -jar "$signer" sign --ks "$(native_path "$key")" --ks-key-alias moto2-test \
        --ks-pass pass:android --v4-signing-enabled false --out "$(native_path "$signed")" "$(native_path "$aligned")"
    "$java" -jar "$signer" verify --print-certs "$(native_path "$signed")"
done
cp -- "$scratch"/signed/*.apk "$out/"
cp -- "$scratch/d8/classes.dex" "$scratch"/classes{5,6,7}.dex \
    "$scratch/base-unsigned.apk" "$scratch/arm64-unsigned.apk" "$scratch/libwaze-waypoint.so" "$stage/"
