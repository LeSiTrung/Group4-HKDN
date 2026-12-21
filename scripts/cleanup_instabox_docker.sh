#!/usr/bin/env bash
# Safe Docker disk cleanup for the UTH Library Instabox node.
# Defaults to dry-run. Preserves the running container image and the previous rollback tag.
set -euo pipefail

APPLY=0
KEEP_TAGS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --apply) APPLY=1; shift ;;
    --dry-run) APPLY=0; shift ;;
    --keep)
      [[ $# -ge 2 ]] || { echo "Missing value for --keep" >&2; exit 2; }
      KEEP_TAGS+=("$2")
      shift 2
      ;;
    -h|--help)
      cat <<'EOF'
Usage: cleanup_instabox_docker.sh [--dry-run | --apply] [--keep TAG]...

Removes unused historical uth-library:* Docker images and dangling build cache
while always keeping:
  1. Every image currently used by any container (running or stopped)
  2. The 2 most recent uth-library:* tags (current + rollback)
  3. Any extra tags passed via --keep TAG
EOF
      exit 0
      ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

echo "=== Disk usage BEFORE ==="
df -h / /data 2>/dev/null || df -h /
docker system df

declare -A KEEP_IDS=()
declare -A KEEP_REFS=()

# 1. Preserve every image referenced by any existing container.
while IFS= read -r img_id; do
  [[ -n "$img_id" ]] && KEEP_IDS["$img_id"]=1
done < <(docker ps -a --format '{{.Image}}' | xargs -r docker image inspect --format '{{.Id}}' 2>/dev/null || true)

# 2. Preserve explicitly requested tags.
for tag in "${KEEP_TAGS[@]}"; do
  ref="$tag"
  [[ "$ref" == *:* ]] || ref="uth-library:$ref"
  KEEP_REFS["$ref"]=1
  if id=$(docker image inspect --format '{{.Id}}' "$ref" 2>/dev/null); then
    KEEP_IDS["$id"]=1
  fi
done

# 3. Preserve the 2 newest uth-library:* images (current + rollback).
KEPT_RECENT=0
while IFS=$'\t' read -r ref id; do
  [[ -n "$ref" ]] || continue
  if (( KEPT_RECENT < 2 )); then
    KEEP_REFS["$ref"]=1
    KEEP_IDS["$id"]=1
    KEPT_RECENT=$((KEPT_RECENT + 1))
  fi
done < <(docker images uth-library --format '{{.Repository}}:{{.Tag}}\t{{.ID}}' | grep -v '<none>')

REMOVE_REFS=()
while IFS=$'\t' read -r ref id; do
  [[ -n "$ref" ]] || continue
  full_id=$(docker image inspect --format '{{.Id}}' "$ref" 2>/dev/null || echo "$id")
  if [[ -n "${KEEP_REFS[$ref]:-}" || -n "${KEEP_IDS[$full_id]:-}" ]]; then
    echo "KEEP   $ref ($id)"
  else
    echo "REMOVE $ref ($id)"
    REMOVE_REFS+=("$ref")
  fi
done < <(docker images uth-library --format '{{.Repository}}:{{.Tag}}\t{{.ID}}' | grep -v '<none>')

if (( APPLY == 0 )); then
  echo ""
  echo "[DRY-RUN] Would remove ${#REMOVE_REFS[@]} old uth-library image tag(s), dangling images, and Docker build cache."
  echo "[DRY-RUN] Re-run with --apply to reclaim disk space."
  exit 0
fi

if (( ${#REMOVE_REFS[@]} > 0 )); then
  docker rmi "${REMOVE_REFS[@]}"
fi
docker image prune -f
docker builder prune -f

echo ""
echo "=== Disk usage AFTER ==="
df -h / /data 2>/dev/null || df -h /
docker system df
