#!/usr/bin/env bash
# Verificacao completa antes de commit/PR, via Docker. Faz o mesmo que o workflow
# .github/workflows/ci.yml, que hoje so roda quando disparado manualmente:
#   - testes contra o pacote instalado em cada Python suportado (3.10 a 3.14);
#   - build da imagem final (que tambem roda a suite) e smoke test do --help.
# A imagem sai como asn-toolkit:local e nao mexe na asn-toolkit:latest do compose.
#
# Uso: scripts/ci-local.sh [versao ...]    ex: scripts/ci-local.sh 3.10 3.14
set -euo pipefail

cd "$(dirname "$0")/.."

versions=("$@")
if [ ${#versions[@]} -eq 0 ]; then
    versions=(3.10 3.11 3.12 3.13 3.14)
fi

failed=()

for version in "${versions[@]}"; do
    echo "==> Testes (Python ${version})"
    if docker build --quiet --target test --build-arg "PYTHON_VERSION=${version}" . >/dev/null; then
        echo "    OK"
    else
        echo "    FALHOU (rode: docker build --target test --build-arg PYTHON_VERSION=${version} .)"
        failed+=("python-${version}")
    fi
done

echo "==> Build do container"
if docker build --quiet -t asn-toolkit:local . >/dev/null && docker run --rm --cpus 1 --memory 256m --memory-swap 256m --pids-limit 64 asn-toolkit:local --help >/dev/null; then
    echo "    OK (imagem asn-toolkit:local)"
else
    echo "    FALHOU (rode: docker build -t asn-toolkit:local .)"
    failed+=("container")
fi

if [ ${#failed[@]} -gt 0 ]; then
    echo
    echo "Falhas: ${failed[*]}"
    exit 1
fi
echo
echo "Tudo OK."
