# syntax=docker/dockerfile:1
#
# Imagem do ASN Toolkit: painel web, verificador e CLI. O uso normal e pelo compose
# (veja compose.yaml): docker compose up -d --build
#
# Build avulso (roda os testes; sem testes verdes, sem imagem):
#   docker build -t asn-toolkit .
# Testar em outra versao do Python (o CI usa 3.10 a 3.14, via scripts/ci-local.sh):
#   docker build --target test --build-arg PYTHON_VERSION=3.10 .
# Rodar sem compose, com os mesmos limites:
#   docker run --rm --cpus 1 --memory 256m --memory-swap 256m --pids-limit 64 asn-toolkit doctor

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
# /estado guarda o snapshot. No compose ela e um bind da pasta local e os containers
# rodam com o UID/GID do .env; o usuario asn vale para quem roda a imagem sem compose.
# Faz a imagem final depender do estagio de testes: sem testes verdes, sem imagem.
COPY --from=test /tests-passed /tmp/tests-passed
USER asn
WORKDIR /data
ENTRYPOINT ["asn-toolkit"]
CMD ["--help"]
