#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
: "${TEAM_ID:?Apple Team ID gerekli}"
: "${BUNDLE_ID:?Apple hesabınıza kayıtlı Bundle ID gerekli}"
[[ "$TEAM_ID" =~ ^[A-Z0-9]{10}$ && "$BUNDLE_ID" =~ ^[a-zA-Z0-9.-]+$ ]] || exit 2
output=$(mktemp -d "$PWD/build.XXXXXX")
archive="$output/JarvisMobile.xcarchive"
xcodebuild -project JarvisMobile.xcodeproj -scheme JarvisMobile -configuration Release \
  -destination 'generic/platform=iOS' -archivePath "$archive" \
  DEVELOPMENT_TEAM="$TEAM_ID" PRODUCT_BUNDLE_IDENTIFIER="$BUNDLE_ID" archive
cat > "$output/ExportOptions.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>teamID</key><string>$TEAM_ID</string>
<key>method</key><string>debugging</string>
<key>signingStyle</key><string>automatic</string>
<key>destination</key><string>export</string>
</dict></plist>
EOF
xcodebuild -exportArchive -archivePath "$archive" -exportOptionsPlist "$output/ExportOptions.plist" -exportPath "$output/ipa"
echo "$output/ipa"
