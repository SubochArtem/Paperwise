#!/bin/sh
# Publishes this build into the volume Caddy serves, without restarting Caddy.
# Routes are code-split, so a tab opened before a deploy still loads chunks of its own build:
# hashed assets are kept while any of the last $KEEP_BUILDS builds references them.
set -eu

src=/dist
site=/srv/site
builds=/srv/builds
keep=${KEEP_BUILDS:-5}

mkdir -p "$site/assets" "$builds"
cp -R "$src/assets/." "$site/assets/"
for f in "$src"/*; do
	name=$(basename "$f")
	[ "$name" = assets ] || [ "$name" = index.html ] || cp -R "$f" "$site/"
done
# index.html goes last and atomically: it must only reference assets that are already there.
cp "$src/index.html" "$site/.index.html.tmp"
mv "$site/.index.html.tmp" "$site/index.html"

manifest="$builds/$(date -u +%Y%m%dT%H%M%S)"
(cd "$src" && find assets -type f) | sort >"$manifest"
# shellcheck disable=SC2012 # manifest names are timestamps
ls -1 "$builds" | sort -r | tail -n +$((keep + 1)) | while read -r old; do
	rm -f "$builds/$old"
done

cat "$builds"/* | sort -u >/tmp/referenced
(cd "$site" && find assets -type f) | sort >/tmp/present
comm -23 /tmp/present /tmp/referenced | while read -r stale; do
	rm -f "$site/$stale"
done
echo "published $(wc -l <"$manifest") assets, $(find "$builds" -type f | wc -l) builds kept"
