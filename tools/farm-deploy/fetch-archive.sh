#!/usr/bin/env bash
# Bounded, resumable fallback for hosts with slow connections to GitHub.
set -Eeuo pipefail
umask 077
cd /data/qq-farm-bot
exec 8>state/fetch.lock
flock -w 900 8
read -r revision digest < state/version
[[ $revision =~ ^[a-f0-9]{40}$ && $digest =~ ^[a-f0-9]{64}$ ]]
url="https://github.com/shaopyu/qq-farm-bot-404/releases/download/farm-channel/farm.tar.zst.gpg?revision=$revision"
archive=state/farm.tar.zst.gpg
if [[ -f $archive ]] && echo "$digest  $archive" | sha256sum --check --status; then exit 0; fi
mkdir -p state/parts
fetch() {
    curl -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 10 --max-time 180 \
        --retry 2 --retry-all-errors --limit-rate 512K "$@" "$url"
}
total=$(fetch --max-filesize 1 --range 0-0 -o /dev/null -D - | tr -d '\r' |
        awk -F/ 'tolower($1) ~ /^content-range: bytes 0-0$/ {print $2}')
[[ $total =~ ^[0-9]{1,9}$ ]] && (( total > 0 && total <= 536870912 )) || exit 1
chunk=$((8 * 1024 * 1024))
part() {
    local first=$(($1 * chunk)) last=$((($1 + 1) * chunk - 1)) file
    if (( last >= total )); then last=$((total - 1)); fi
    printf -v file 'state/parts/%03d' "$1"
    if [[ -f "$file" && $(cat "$file.id" 2>/dev/null) == "$digest" &&
          $(stat -c %s "$file") == $((last - first + 1)) ]]; then return; fi
    fetch --range "$first-$last" --max-filesize "$chunk" -o "$file.tmp"
    [[ $(stat -c %s "$file.tmp") == $((last - first + 1)) ]]
    mv "$file.tmp" "$file"
    echo "$digest" > "$file.id"
}
export url total chunk digest
export -f part fetch
count=$(((total + chunk - 1) / chunk))
seq 0 $((count - 1)) | xargs -P 4 -n 1 bash -eu -c 'part "$1"' _
for ((i=0; i<count; i++)); do
    printf -v file 'state/parts/%03d' "$i"
    cat "$file"
done > "$archive.tmp"
if ! echo "$digest  $archive.tmp" | sha256sum -c -; then
    rm -f state/parts/[0-9][0-9][0-9].id
    exit 1
fi
mv "$archive.tmp" "$archive"
rm -f state/parts/[0-9][0-9][0-9]{,.id}
