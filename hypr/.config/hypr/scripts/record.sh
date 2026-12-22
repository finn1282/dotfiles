#!/usr/bin/env bash
# record.sh region|screen — press the same bind again to stop
state="${XDG_RUNTIME_DIR:-/tmp}/record.path"

if pgrep -x wf-recorder >/dev/null; then
    pkill -INT -x wf-recorder
    file="$(cat "$state" 2>/dev/null)"; rm -f "$state"
    sleep 0.5
    notify-send "Recording saved" "$(basename "$file")"
    exit
fi

dir="$HOME/Videos/Recordings"; mkdir -p "$dir"
file="$dir/$(date +%Y-%m-%d_%H-%M-%S).mp4"

case "$1" in
    region) geom="$(slurp)" || exit 0; args=(-g "$geom") ;;
    screen) args=(-o "$(hyprctl monitors -j | jq -r '.[] | select(.focused) | .name')") ;;
    *) echo "usage: $0 region|screen" >&2; exit 1 ;;
esac

echo "$file" > "$state"
notify-send "Recording started" "Press the same shortcut again to stop"
exec wf-recorder "${args[@]}" -f "$file"
