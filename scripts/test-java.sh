#!/usr/bin/env bash
set -euo pipefail
task_root="$(cd "$(dirname "$0")/.." && pwd)"
task_classes="$(mktemp -d)"
trap 'rm -rf "$task_classes"' EXIT
javac --release 17 -d "$task_classes" "$task_root/apps/orders-api/src/main/java/com/andrespedes/demo/OrdersService.java" "$task_root/tests/java/OrdersServiceTest.java"
java -ea -cp "$task_classes" OrdersServiceTest
