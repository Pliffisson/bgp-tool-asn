# syntax=docker/dockerfile:1
#
# Build (roda os testes e gera a imagem final):
#   docker build -t asn-toolkit .
# Testar em outra versao do Python:
#   docker build --target test --build-arg PYTHON_VERSION=3.10 .
# Usar (com limites de CPU/memoria; ou "docker compose run --rm asn-toolkit doctor"):
#   docker run --rm --cpus 1 --memory 256m --memory-swap 256m --pids-limit 64 asn-toolkit doctor
#   docker run --rm --cpus 1 --memory 256m --memory-swap 256m --pids-limit 64 -v "$PWD:/data" asn-toolkit check-meus-blocos --config meus-blocos.json

ARG PYTHON_VERSION=3.13

FROM python:${PYTHON_VERSION}-slim AS build
WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip wheel --no-cache-dir --no-deps --wheel-dir /wheels .

FROM python:${PYTHON_VERSION}-slim AS test
COPY --from=build /wheels /wheels
RUN pip install --no-cache-dir /wheels/*.whl
WORKDIR /src
COPY tests ./tests
# Os testes do perfil do roteador usam examples/perfil-exemplo.json.
COPY examples ./examples
# Testes rodam contra o pacote instalado (nao contra src/), validando o empacotamento.
RUN python -m unittest discover -s tests -v && touch /tests-passed

FROM python:${PYTHON_VERSION}-slim AS runtime
COPY --from=build /wheels /wheels
RUN pip install --no-cache-dir /wheels/*.whl && rm -rf /wheels \
    && useradd --create-home --uid 10001 asn \
    && mkdir /estado && chown asn:asn /estado
# /estado guarda snapshot e cache no compose (volume nomeado herda o dono acima).
# Faz a imagem final depender do estagio de testes: sem testes verdes, sem imagem.
COPY --from=test /tests-passed /tmp/tests-passed
USER asn
WORKDIR /data
ENTRYPOINT ["asn-toolkit"]
CMD ["--help"]
