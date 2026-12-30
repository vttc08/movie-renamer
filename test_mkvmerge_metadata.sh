#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
tmp_dir=$(mktemp -d)
trap 'rm -rf "$tmp_dir"' EXIT

mkdir -p "$tmp_dir/bin" "$tmp_dir/script" "$tmp_dir/work"
cp "$repo_dir/mkvmerge.sh" "$tmp_dir/script/mkvmerge.sh"
touch "$tmp_dir/script/.env" "$tmp_dir/work/test.mkv"

cat >"$tmp_dir/fixture.json" <<'JSON'
{
  "tracks": [
    {"id": 0, "type": "video", "properties": {"language_ietf": "", "language": ""}},
    {"id": 1, "type": "audio", "codec": "A", "properties": {"language_ietf": "", "language": "", "track_name": ""}},
    {"id": 2, "type": "audio", "codec": "A", "properties": {"language_ietf": null, "language": null, "track_name": null}},
    {"id": 3, "type": "audio", "codec": "A", "properties": {"language_ietf": "und", "language": "eng", "track_name": null}},
    {"id": 7, "type": "audio", "codec": "A", "properties": {"language": "eng", "track_name": null}},
    {"id": 4, "type": "subtitles", "codec": "S", "properties": {"language_ietf": "zh-Hans", "language": "chi", "track_name": null}},
    {"id": 5, "type": "subtitles", "codec": "S", "properties": {"language_ietf": "ja-JP", "language": "jpn", "track_name": null}},
    {"id": 6, "type": "subtitles", "codec": "S", "properties": {"language_ietf": "en-US", "language": "eng", "track_name": null}}
  ]
}
JSON

cat >"$tmp_dir/bin/docker" <<'DOCKER'
#!/usr/bin/env bash
cat "$MKVINFO_FIXTURE"
DOCKER
cat >"$tmp_dir/bin/df" <<'DF'
#!/usr/bin/env bash
printf '/mnt/data/mock 10G\n'
DF
cat >"$tmp_dir/bin/fzf" <<'FZF'
#!/usr/bin/env bash
cat
FZF
chmod +x "$tmp_dir/bin/"*

output=$(
  cd "$tmp_dir/work"
  PATH="$tmp_dir/bin:$PATH" \
  MKVINFO_FIXTURE="$tmp_dir/fixture.json" \
  DRY_RUN=1 "$tmp_dir/script/mkvmerge.sh" "$tmp_dir/work"
)

assert_contains() {
  if [[ $output != *"$1"* ]]; then
    printf 'Expected output to contain: %s\n%s\n' "$1" "$output" >&2
    exit 1
  fi
}

assert_contains '--language 0:und'
assert_contains '--language 1:und'
assert_contains '--language 2:und'
assert_contains '--language 3:en'
assert_contains '--language 7:en'
assert_contains '--language 4:zh-Hans'
assert_contains '--language 5:ja-JP'
assert_contains '--language 6:en-US'
assert_contains 'Audio\ -\ Unknown'
assert_contains 'Audio\ -\ English'
assert_contains 'Subtitle\ -\ Chinese'
assert_contains 'Subtitle\ -\ ja-JP'
assert_contains 'Subtitle\ -\ English'

echo "mkvmerge metadata regression tests passed"
