#!/usr/bin/env bash
# Recordings opened three times over, by this checkout and by the one in
# `before/` where there is one, turn about. Then once more each to see why.
here=$PWD out=$PWD/opening ffmpeg=$PWD/ffmpeg-here/ffmpeg.exe
sides=(.)
if [ -d before ]; then
  rm -rf before/tools && cp -r tools before/tools
  sides=(before .)
fi

run() { # side, part, name, more…
  local side=$1 part=$2 name=$3
  shift 3
  (cd "$here/$side" && timeout 120 python -m tools.speed.real --out "$out" \
    --ffmpeg "$ffmpeg" --parts "$part" --name "$name" "$@" >"$out/$name.txt" 2>&1)
  echo "$name: $?"
}

mkdir -p "$out"
for side in "${sides[@]}"; do
  run "$side" film "film-$([ "$side" = . ] && echo now || echo before)"
done
for turn in $(seq 0 "${TURNS:-3}"); do
  for side in "${sides[@]}"; do
    named=$([ "$side" = . ] && echo now || echo before)
    for part in short long; do
      # The first of all makes the recordings and warms the disk: not kept.
      [ $turn = 0 ] && { run "$side" $part "warm-$named-$part"; continue; }
      run "$side" $part "$named-$part-$turn"
      run "$side" $part "$named-$part-$turn-without" --without
    done
  done
done
for side in "${sides[@]}"; do
  named=$([ "$side" = . ] && echo now || echo before)
  for part in short long; do
    SNIPUX_SPEED_WHY=1 run "$side" $part "why-$named-$part"
    SNIPUX_SPEED_WHY=1 run "$side" $part "why-$named-$part-without" --without
  done
done
