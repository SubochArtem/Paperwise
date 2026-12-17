#!/usr/bin/env bash
# Deploys IMAGE_TAG (from .env) without downtime; run on the VM from /opt/paperwise by deploy.yml.
# Migrations run while the previous API still serves, so they must stay compatible with it.
set -euo pipefail
cd "$(dirname "$0")"

compose() { docker compose -f docker-compose.prod.yml "$@"; }

compose pull --quiet

# Everything but the API: migrate runs first (worker depends on it), web publishes the frontend
# into the volume Caddy serves, and Caddy is recreated only if its own service definition changed.
mapfile -t services < <(compose config --services | grep -vx api)
compose up -d --wait --remove-orphans "${services[@]}"
compose exec -T caddy caddy reload --config /etc/caddy/Caddyfile

# The API: start a new container next to the old ones, then stop the old ones once it is healthy.
# Caddy resolves `api` per connection and retries failed ones, so requests move over without errors.
mapfile -t old < <(compose ps -q api)
compose up -d --no-deps --no-recreate --scale "api=$((${#old[@]} + 1))" api
new=$(compose ps -q api | grep -vxF -f <(printf '%s\n' "${old[@]}" ""))

for _ in $(seq 60); do
	status=$(docker inspect -f '{{.State.Health.Status}}' "$new")
	[[ $status == healthy || $status == unhealthy ]] && break
	sleep 2
done
if [[ $status != healthy ]]; then
	echo "new API container is $status, keeping the old one" >&2
	docker logs --tail 50 "$new" >&2
	docker rm -f "$new" >/dev/null
	exit 1
fi
if ((${#old[@]})); then
	docker stop "${old[@]}" >/dev/null
	docker rm "${old[@]}" >/dev/null
fi

docker image prune -f >/dev/null
