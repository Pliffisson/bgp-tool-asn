# 🛠️ ASN Toolkit

[![Python Version](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Code Style: Black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](http://makeapullrequest.com)

**ASN Toolkit** é uma ferramenta de linha de comando (CLI) poderosa e leve, desenvolvida para engenheiros de rede e profissionais de NOC. Ela simplifica a análise de visibilidade BGP, validação de IRR/RPKI e monitoramento de prefixos, utilizando exclusivamente a biblioteca padrão do Python.

---

## 🚀 Por que usar o ASN Toolkit?

Diferente de outras ferramentas, o **ASN Toolkit** foi desenhado com a filosofia "Zero Dependências". Isso significa que você pode copiá-lo para qualquer servidor de gerência ou *jump host* e executá-lo imediatamente, sem precisar de `pip install` ou ambientes virtuais.

### Principais Funcionalidades:
- 🔍 **Análise de Prefixo:** Verifique origem, caminhos (AS-PATH) e visibilidade global via RIPEstat.
- ✅ **Auditoria de Blocos:** Validação em lote de prefixos contra o estado desejado (RPKI, IRR, Upstreams).
- 📊 **Monitoramento:** Exportação de métricas nativa para Prometheus.
- 🏢 **PeeringDB & RDAP:** Consulta rápida a dados de peering e registros Whois/RDAP.
- 🇧🇷 **Integração IX.br:** Consulta automática de participantes e comunidades por localidade.

---

## 📋 Sumário
- [Instalação](#-instalação)
- [Uso Rápido](#-uso-rápido)
- [Funcionalidades em Detalhes](#-funcionalidades-em-detalhes)
  - [Análise de Prefixo](#análise-de-prefixo)
  - [Consulta de ASN](#consulta-de-asn)
  - [Auditoria em Lote (Check-Meus-Blocos)](#auditoria-em-lote-check-meus-blocos)
  - [Gerador de Configuração de Sessão BGP](#gerador-de-configuração-de-sessão-bgp)
- [Configuração](#-configuração)
- [Integração com Monitoramento](#-integração-com-monitoramento)
- [Diagnóstico e Saúde](#-diagnóstico-e-saúde)
- [Fontes de Dados](#-fontes-de-dados)
- [Contribuição](#-contribuição)

---

## 📥 Instalação

### Opção 1: Executar do repositório (sem instalar dependências Python)
```bash
git clone https://github.com/Pliffisson/bgp-tool-asn.git
cd bgp-tool-asn
python3 src/asn_toolkit/__init__.py --help
```

Os exemplos abaixo usam esse caminho e devem ser executados na raiz do repositório. O código da ferramenta usa somente a biblioteca padrão do Python; os comandos com `doctor` e consultas de rede precisam de acesso às APIs externas.

### Opção 2: Instalar o comando localmente
Na raiz do repositório, com Python 3.10+ e pip disponíveis:
```bash
python3 -m pip install .
asn-toolkit --help
```
Depois da instalação, você pode trocar `python3 src/asn_toolkit/__init__.py` por `asn-toolkit` nos exemplos.

### Opção 3: Container (Docker)
O build roda a suíte de testes; se algum teste falhar, a imagem não é gerada.
```bash
docker build -t asn-toolkit .
docker run --rm --cpus 1 --memory 256m --memory-swap 256m --pids-limit 64 asn-toolkit doctor
docker run --rm --cpus 1 --memory 256m --memory-swap 256m --pids-limit 64 \
  -v "$PWD:/data" asn-toolkit check-meus-blocos --config meus-blocos.json --report relatorio.md
```
Os limites de CPU e memória acima são os recomendados: a ferramenta usa uma única thread e cada comando consome menos de 20 MiB de RAM. O `compose.yaml` já traz esses limites.

**Projeto completo com Docker Compose:** sobe o painel web e um verificador que roda o `check-meus-blocos` periodicamente para alimentar o painel.
```bash
cp .env.example .env && mkdir -p estado   # porta (padrão 8090), intervalo, UID/GID e perfil
docker compose up -d --build    # painel em http://localhost:8090
docker compose logs -f verificador
docker compose run --rm asn-toolkit doctor   # CLI avulsa, com o projeto em /data
```
- O verificador lê `meus-blocos.json` da raiz do projeto. Sem esse arquivo, ele só avisa no log e tenta de novo no próximo ciclo.
- O snapshot e o cache ficam na pasta local `./estado` (crie com `mkdir -p estado` antes do primeiro `up`). Os containers rodam com o seu UID/GID, definidos no `.env`, então os arquivos ficam no seu nome.
- O painel escuta só em `127.0.0.1` no host, porque não tem login.
Para testar em outra versão do Python: `docker build --target test --build-arg PYTHON_VERSION=3.10 .`

---

## ⚡ Uso Rápido

**Verificar a origem de um prefixo:**
```bash
python3 src/asn_toolkit/__init__.py prefix 203.0.113.0/24 --origin AS64500
```

**Analisar um ASN no PeeringDB e listar seus prefixos:**
```bash
python3 src/asn_toolkit/__init__.py asn AS64500
```

**Testar conectividade com as APIs (Modo Doctor):**
```bash
python3 src/asn_toolkit/__init__.py doctor
```

---

## 🔍 Funcionalidades em Detalhes

### Análise de Prefixo
O subcomando `prefix` consulta o Looking Glass do RIPEstat e apresenta um resumo da visibilidade do seu prefixo na internet global.
```bash
python3 src/asn_toolkit/__init__.py prefix 2001:db8::/32 --ixbr sp --community 65000
```
- Mostra se a origem está correta.
- Lista os upstreams mais frequentes.
- Valida se o prefixo está presente no IX.br através da comunidade informada.

### Auditoria em Lote (Check-Meus-Blocos)
Esta é a ferramenta de "compliance" do toolkit. Ela compara a realidade da internet com o que você configurou no arquivo `meus-blocos.json`.
```bash
python3 src/asn_toolkit/__init__.py check-meus-blocos --config meus-blocos.json --report relatorio.md
```
**O que é validado:**
- [x] Origem esperada (RIPEstat).
- [x] Status RPKI (Válido/Inválido/NotFound).
- [x] Presença de objetos IRR (route/route6) e origem no RADb/TC.
- [x] Upstreams vistos vs. Upstreams esperados.

### Painel web
O `serve` abre um painel no navegador com duas páginas:

- **Visão geral:** mostra o resultado do último `check-meus-blocos` (prefixos, RPKI, IRR, upstreams e alertas), com filtro por status e download do relatório `.md`. Lê só o snapshot salvo em disco e não consulta a rede. Para manter os dados atualizados, agende o check no cron e clique em **Recarregar**. O botão **Testar fontes** roda o `doctor` na hora.
- **Gerador BGP:** o gerador de configuração descrito abaixo.

```bash
python3 src/asn_toolkit/__init__.py check-meus-blocos --config meus-blocos.json
python3 src/asn_toolkit/__init__.py serve                 # http://localhost:8080
python3 src/asn_toolkit/__init__.py serve --snapshot /var/lib/asn-toolkit/last.json
```

O painel não tem login: por padrão escuta só em `127.0.0.1`.

---

### Gerador de Configuração de Sessão BGP
Informe o ASN do vizinho; o toolkit busca AS-SET e prefixos no IRR (IRRd GraphQL via HTTPS) e gera a configuração da sessão com boas práticas (RFC 7454, RFC 8212, MANRS) para **Huawei VRP, Juniper Junos, Cisco IOS-XR e MikroTik RouterOS v7**, nos tipos cliente de trânsito, peering bilateral, upstream e IX/route server.

```bash
# interface web (somente localhost por padrão)
python3 src/asn_toolkit/__init__.py serve
# linha de comando
python3 src/asn_toolkit/__init__.py gen-config AS64511 --vendor junos --type customer \
  --local-asn 64496 --neighbor-v4 198.51.100.1 --short-name CLIENTE1 --own-prefix 203.0.113.0/24
```

- **Nada é aplicado no roteador**: o toolkit só gera texto. Revise e teste em laboratório.
- Uma sessão por família (`BGP-<NOME>-v4`), `IMPORT-`/`EXPORT-<NOME>-V4`; no Junos, import em cadeia `BGPV4-<TIPO>-IMPORT` → `BGPV4-TAG-<NOME>` → `BGPV4-<TIPO>-FINAL` (upstream usa as políticas que já existem).
- A configuração vem em duas partes: objetos compartilhados (uma vez por roteador) e a sessão. O cabeçalho traz o comando para conferir se os nomes já existem e o passo a passo com rollback de cada fabricante (`commit trial`, `commit confirmed`, Safe Mode do RouterOS em blocos de até 80 comandos).
- `--name-prefix LAB` coloca um prefixo em todos os nomes para testes.

**Perfil do roteador (Junos):** `--profile` (ou `ASN_TOOLKIT_PROFILE`) aponta para um JSON com os nomes de listas, communities e políticas que a caixa já usa. Com ele, upstreams e clientes novos encaixam no padrão existente (communities por operadora e por cliente, community genérica de clientes, terms inseridos antes do term final dos EXPORTs). Veja `examples/perfil-exemplo.json` e mantenha o seu perfil **fora do repositório**.

---

## ⚙️ Configuração

O arquivo `meus-blocos.json` é o coração da auditoria. Abaixo um exemplo didático:

```json
{
  "asn": "AS64500",
  "origin": "AS64500",
  "ixbr": "sp",
  "community": "65000",
  "expected_upstreams": ["AS64510", "AS64511"],
  "prefixes": [
    {
      "name": "Bloco IPv4 Principal",
      "prefix": "203.0.113.0/24"
    },
    {
      "name": "Trânsito via Outro AS",
      "prefix": "198.51.100.0/24",
      "origin": "AS64501",
      "expected_upstreams": ["AS64512"]
    }
  ]
}
```

---

## 📈 Integração com Monitoramento

O toolkit permite gerar um snapshot do estado atual da sua rede e exportá-lo para o **Prometheus**.

1. Gere o snapshot durante o check:
   ```bash
   python3 src/asn_toolkit/__init__.py check-meus-blocos --config meus-blocos.json
   ```
2. Exponha as métricas (pode ser via `textfile collector` do Node Exporter):
   ```bash
   python3 src/asn_toolkit/__init__.py prometheus --snapshot .asn-toolkit-last.json > /var/lib/node_exporter/asn_toolkit.prom
   ```

---

## 🩺 Diagnóstico e Saúde

Se você estiver em um ambiente com firewall restritivo, use o comando `doctor` para garantir que o toolkit consegue alcançar as fontes de dados:
```bash
python3 src/asn_toolkit/__init__.py doctor
```

---

## 📡 Fontes de Dados

Agradecimentos às plataformas que fornecem os dados utilizados por esta ferramenta:
- [RIPEstat Data API](https://stat.ripe.net/docs/data_api)
- [PeeringDB API](https://www.peeringdb.com/apidocs/)
- [IX.br (Participantes)](https://ix.br/participantes)
- [Team Cymru (IP to ASN)](https://team-cymru.com/community-services/ip-to-asn-mapping/)
- [RADb (IRR)](https://www.radb.net/)

---

## 🧪 Testes

Os testes usam apenas `unittest` e fixtures em [tests/fixtures/](tests/fixtures/); nenhuma chamada de rede é feita.
```bash
PYTHONPATH=src python3 -m unittest discover -s tests
```

Para rodar a verificação completa (Python 3.10 a 3.14 e build do container) via Docker, igual ao CI:
```bash
scripts/ci-local.sh            # todas as versões
scripts/ci-local.sh 3.10 3.14  # só algumas
```

---

## 🤝 Contribuição

Contribuições são muito bem-vindas!
1. Faça um Fork do projeto.
2. Crie uma Branch para sua feature (`git checkout -b feature/nova-funcionalidade`).
3. Commit suas mudanças (`git commit -m 'Adiciona nova funcionalidade'`).
4. Push para a Branch (`git push origin feature/nova-funcionalidade`).
5. Abra um Pull Request.

---

## 📄 Licença

Este projeto está sob a licença MIT. Veja o arquivo [LICENSE](LICENSE) para mais detalhes.

---
*Desenvolvido com ❤️ para a comunidade de engenharia de redes.*
