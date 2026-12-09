# Sourced by the installer tests: PATH as on a machine without Antigravity CLI (agy), which would make the installer write
# ~/.gemini. A PATH folder that holds `agy` gives way to a folder linking everything else in it, so the tools beside agy
# (python3, node, git) stay reachable. tests/support/pi.py's path_without_agy does the same for the Python tests.
no_agy_root="$(mktemp -d)"
trap 'rm -rf "$no_agy_root"' EXIT
no_agy_path=""
no_agy_index=0
IFS=: read -r -a no_agy_dirs <<< "$PATH"
for no_agy_dir in "${no_agy_dirs[@]}"; do
  if [[ -x "$no_agy_dir/agy" ]]; then
    no_agy_index=$((no_agy_index + 1))
    no_agy_shadow="$no_agy_root/$no_agy_index"
    mkdir -p "$no_agy_shadow"
    for no_agy_entry in "$no_agy_dir"/*; do
      [[ "$(basename "$no_agy_entry")" == agy ]] || ln -s "$no_agy_entry" "$no_agy_shadow/"
    done
    no_agy_dir="$no_agy_shadow"
  fi
  no_agy_path="${no_agy_path:+$no_agy_path:}$no_agy_dir"
done
PATH="$no_agy_path"
export PATH
unset no_agy_path no_agy_index no_agy_dirs no_agy_dir no_agy_shadow no_agy_entry
