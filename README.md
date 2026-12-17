# 🛠️ ASN Toolkit

[![Python Version](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

**ASN Toolkit** é uma ferramenta para engenheiros de rede e NOC: analisa a visibilidade BGP dos seus prefixos, valida RPKI e IRR, gera configuração de sessões BGP e mostra tudo num painel web. Usa só a biblioteca padrão do Python, sem dependências: copie para qualquer servidor de gerência ou *jump host* e rode.

### Funcionalidades
- 🔍 **Análise de prefixo:** origem, AS-PATH, upstreams e visibilidade global via RIPEstat.
- ✅ **Auditoria dos seus blocos:** valida em lote origem, RPKI, objetos route/route6 no IRR e upstreams esperados.
- 🖥️ **Painel web:** visão geral do último check e gerador de configuração no navegador.
- ⚙️ **Gerador de sessão BGP:** Huawei VRP, Juniper Junos, Cisco IOS-XR, MikroTik RouterOS v7, Arista EOS e Nokia SR OS (MD-CLI), com filtros de boas práticas. Nada é aplicado no roteador.
- 📊 **Prometheus:** métricas a partir do snapshot do check.
- 🏢 **PeeringDB, RDAP e IX.br:** consultas rápidas a dados de peering, registros e participantes.

---

## 📋 Sumário
- [Instalação](#-instalação)
- [Uso rápido](#-uso-rápido)
- [Comandos](#-comandos)
- [Auditoria dos seus blocos](#-auditoria-dos-seus-blocos)
- [Painel web](#-painel-web)
- [Gerador de sessão BGP](#-gerador-de-sessão-bgp)
- [Monitoramento com Prometheus](#-monitoramento-com-prometheus)
- [Fontes de dados](#-fontes-de-dados)
- [Testes](#-testes)

---

## 📥 Instalação

### Do repositório (sem instalar nada)
```bash
git clone https://github.com/Pliffisson/bgp-tool-asn.git
cd bgp-tool-asn
python3 src/asn_toolkit/__init__.py --help
```

### Como comando instalado
Com Python 3.10+ e pip, na raiz do repositório:
```bash
python3 -m pip install .
asn-toolkit --help
```
Os exemplos deste README usam `asn-toolkit`. Sem instalar, troque por `python3 src/asn_toolkit/__init__.py`.

### Docker Compose (painel + check agendado)
Sobe o painel web e um verificador que roda o `check-meus-blocos` periodicamente para alimentar o painel. O build da imagem roda os testes: se algum falhar, a imagem não é gerada.
```bash
cp .env.example .env && mkdir -p estado   # porta, intervalo do check, UID/GID e perfil
docker compose up -d --build              # painel em http://localhost:8090
docker compose logs -f verificador
docker compose run --rm asn-toolkit doctor   # CLI avulsa, com o projeto em /data
```
- O verificador lê `meus-blocos.json` da raiz do projeto. Sem ele, só avisa no log e tenta de novo no próximo ciclo.
- Snapshot e cache ficam na pasta local `./estado`, criada antes do primeiro `up`. Os containers rodam com o UID/GID do `.env`, então os arquivos ficam no seu nome.
- O painel escuta em `127.0.0.1` por padrão, porque não tem login. Para abrir de outra máquina, defina `ASN_TOOLKIT_IP` no `.env` com o IP do host, só em rede confiável.
- Cada serviço tem limite de 1 CPU e 256 MiB: a ferramenta usa uma thread e menos de 20 MiB por comando.
- Testar em outra versão do Python: `docker build --target test --build-arg PYTHON_VERSION=3.10 .`

---

## ⚡ Uso rápido

```bash
asn-toolkit prefix 203.0.113.0/24 --origin AS64500   # origem e upstreams de um prefixo
asn-toolkit asn AS64500                              # prefixos anunciados e IXs de um ASN
asn-toolkit doctor                                   # testa o acesso às fontes de dados
```

---

## 📖 Comandos

| Comando | O que faz |
|---|---|
| `prefix PREFIXO` | Origem, AS-PATH e upstreams via RIPEstat. `--origin` confere a origem esperada, `--ixbr sp --community 65000` sugere community para upstreams no mesmo IX, `--cymru` inclui o Team Cymru. |
| `asn ASN` | Prefixos anunciados e IXs (PeeringDB) de um ASN. |
| `discover ASN -o meus-blocos.json` | Gera o arquivo de configuração da auditoria a partir dos prefixos anunciados pelo ASN. |
| `check-meus-blocos` | Auditoria em lote dos prefixos de um JSON. Veja [abaixo](#-auditoria-dos-seus-blocos). |
| `serve` | Painel web. Veja [Painel web](#-painel-web). |
| `gen-config ASN` | Configuração de sessão BGP na linha de comando. Veja [Gerador](#-gerador-de-sessão-bgp). |
| `prometheus` | Métricas Prometheus a partir do snapshot do check. |
| `ixbr CÓDIGO` | ASNs na página pública de participantes do IX.br (ex.: `sp`, `rj`). |
| `rdap RECURSO` | Resposta RDAP bruta de um IP, prefixo ou ASN. |
| `doctor` | Testa a conexão com cada fonte externa. Use em redes com firewall restritivo. |

Opções de todos os comandos: `--json` (saída JSON), `--timeout`, `--no-color`, `--cache-ttl` e `--cache-dir` (cache HTTP). `asn-toolkit COMANDO --help` lista o resto.

---

## ✅ Auditoria dos seus blocos

O `check-meus-blocos` compara o que a internet vê com o que você definiu em `meus-blocos.json`:
- origem esperada (RIPEstat);
- status RPKI (válido, inválido, sem ROA);
- objeto route/route6 no IRR (RADB, TC, LACNIC, REGISTROBR… pelo IRRd da NTT, via HTTPS) e a origem registrada nele;
- upstreams vistos contra os esperados.

```bash
asn-toolkit discover AS64500 -o meus-blocos.json     # ponto de partida
asn-toolkit check-meus-blocos --config meus-blocos.json --report relatorio.md
```

Opções úteis:
- `--report` / `--html-report`: relatório em Markdown ou HTML.
- `--diff-last` / `--only-changes`: compara com a execução anterior. `--only-changes` imprime só o que mudou, bom para cron.
- `--fail-on-alert`: sai com código 2 se houver alerta, para scripts e monitoração.
- `--keep-going`: não para no primeiro prefixo que falhar.
- `--no-irr`: pula a consulta ao IRR.
- `--snapshot`: onde salvar o resultado (padrão `.asn-toolkit-last.json`). O painel e o `prometheus` leem esse arquivo.

Exemplo de `meus-blocos.json`. Os campos da raiz valem para todos os prefixos, e cada prefixo pode sobrescrevê-los:
```json
{
  "asn": "AS64500",
  "ixbr": "sp",
  "community": "65000",
  "expected_upstreams": ["AS64510", "AS64511"],
  "prefixes": [
    { "name": "Bloco IPv4 principal", "prefix": "203.0.113.0/24" },
    {
      "name": "Trânsito via outro AS",
      "prefix": "198.51.100.0/24",
      "origin": "AS64501",
      "expected_upstreams": ["AS64512"]
    }
  ]
}
```

---

## 🖥️ Painel web

```bash
asn-toolkit serve                                        # http://localhost:8080
asn-toolkit serve --snapshot /var/lib/asn-toolkit/last.json --profile perfil.json
```

- **Consultar ASN:** abre com o painel do seu AS (o `local_asn` do perfil; sem perfil, o painel pergunta qual ASN acompanhar). Digite qualquer ASN na busca do topo para ver o mesmo painel daquele AS, em `#/asn/AS64500`; **Meu AS** volta para o seu. O painel mostra:
  - KPIs de anúncios BGP, prefixos IPv4 e IPv6, vizinhos e a parcela de prefixos com ROA válido e IRR.
  - O gráfico no tempo (7D, 30D, 90D ou 12M), com o período anterior tracejado e marcas quando a contagem de prefixos muda.
  - A cobertura dos prefixos (IRR, RPKI e visibilidade) e o peso de cada vizinho no RIS (clique para consultar o vizinho).
  - Os anúncios por dia em 26 semanas e a tabela de prefixos.
  - Um cartão lateral: no seu AS, o perfil do roteador; nos outros, o registro (RDAP e PeeringDB) e o botão **Gerar sessão BGP**, que abre o gerador com o ASN preenchido.
  - O teste das fontes externas.
  - **Detalhes do AS:** listas de vizinhos, prefixos, route objects, AS-SETs com cone e membros, IXs, facilidades, verificações de segurança (bogons, RPKI inválido, anúncio sem objeto no IRR, baixa visibilidade, IRR sem ROA) e registro.

  Os dados vêm do RIPEstat, do IRR, do PeeringDB e do RDAP e ficam 10 min em cache; o botão de atualizar busca de novo. Visibilidade por prefixo e nomes dos vizinhos chegam numa segunda etapa, porque dependem de várias consultas ao RIPEstat. Sequestro e vazamento de rota não aparecem: exigem coletores próprios. No seu AS, se houver snapshot do `check-meus-blocos`, a auditoria dos seus blocos aparece no fim, com filtro por status e download do relatório `.md`.
- **Gerador BGP:** a versão web do `gen-config`.

O painel não tem login e escuta só em `127.0.0.1`. Para expor em outra interface (`--host`), use uma rede confiável ou um proxy com autenticação.

---

## ⚙️ Gerador de sessão BGP

Informe o ASN do vizinho: o toolkit busca AS-SET e prefixos no IRR (IRRd GraphQL via HTTPS) e gera a configuração da sessão com boas práticas (RFC 7454, RFC 8212, MANRS). Tipos de sessão: cliente de trânsito, peering bilateral, upstream e IX/route server.

```bash
asn-toolkit gen-config AS64511 --vendor junos --type customer \
  --local-asn 64496 --neighbor-v4 198.51.100.1 --short-name CLIENTE1 --own-prefix 203.0.113.0/24
```

- **Nada é aplicado no roteador:** o toolkit só gera texto. Revise e teste em laboratório.
- **Cliente de trânsito:** além do filtro de prefixos pelo IRR, o AS-PATH tem que começar com o ASN do cliente e só conter ASNs do AS-SET dele (até 20; acima disso só o primeiro AS é conferido). Rotas com grandes operadoras no caminho (174, 701, 1299, 2914, 3257, 3320, 3356, 3491, 4134, 5511, 6453, 6461, 6762, 6830, 7018, 12956, lista do [NLNOG BGP Filter Guide](https://bgpfilterguide.nlnog.net/)) são recusadas. No Junos o group ganha `enforce-first-as`; no Huawei e no IOS-XR a checagem de first-AS já vem ligada por padrão; no EOS o vizinho ganha `enforce-first-as`; no SR OS, onde ela vem desligada, o group ganha `enforce-first-as true` com `error-handling update-fault-tolerance true` (senão uma rota fora da regra derruba a sessão).
- **Blackhole (RFC 7999):** o cliente marca um IP dos blocos dele com `65535:666` e a rota é descartada na sua rede (Junos/IOS-XR `next-hop discard`, Huawei e EOS next-hop para NULL0/Null0, SR OS next-hop para rota estática `blackhole`, RouterOS `blackhole`), com no-export e sem ir para clientes full table. Não é repassado às operadoras: cada uma tem a sua community de blackhole. `--no-blackhole` (ou a caixa no painel) desliga.
- **Fontes do IRR:** o resumo mostra de qual banco veio cada prefixo (RADB, TC, REGISTROBR, RPKI...). Prefixos que só existem em bancos que não conferem o dono do bloco (RADB, TC, ALTDB...) e não têm ROA geram aviso, mas **continuam aceitos**: nada é bloqueado por causa da fonte. Route objects RPKI inválidos já são descartados pelo IRRd da NTT.
- **Nomes:** uma sessão por família (`BGP-<NOME>-v4`) e `IMPORT-`/`EXPORT-<NOME>-V4`. No Junos, o import é em cadeia: `BGPV4-<TIPO>-IMPORT` → `BGPV4-TAG-<NOME>` → `BGPV4-<TIPO>-FINAL`. Upstream usa as políticas que já existem.
- **Duas partes:** objetos compartilhados (uma vez por roteador; `--no-shared` omite) e a sessão. O cabeçalho traz o comando para conferir se os nomes já existem e o passo a passo com rollback de cada fabricante (`commit trial`, `commit confirmed`, `commit timer` da sessão de configuração do EOS, Safe Mode do RouterOS em blocos de até 80 comandos).
- **Testes:** `--name-prefix LAB` coloca um prefixo em todos os nomes.

**Perfil do roteador (Junos):** `--profile` (ou `ASN_TOOLKIT_PROFILE`) aponta para um JSON com os nomes de listas, communities e políticas que a caixa já usa. Com ele, upstreams e clientes novos encaixam no padrão existente: communities por operadora e por cliente, community genérica de clientes e terms inseridos antes do term final dos EXPORTs. Veja [examples/perfil-exemplo.json](examples/perfil-exemplo.json) e mantenha o seu perfil **fora do repositório**.

`accepted_no_roa` (opcional) lista prefixos seus sem ROA por motivo conhecido, como um bloco alugado cujo dono não emite ROA: `{"prefixo": "motivo"}`. No painel do seu AS, esses prefixos aparecem como "sem ROA · aceito", com o motivo, e não geram alerta. Não entram em nenhuma config gerada.

Em `upstreams`, cada operadora é `"NOME": numero` (community `CM-UP-NOME`, export `EXPORT-NOME-Vx`). Se o export na caixa tiver outro nome, use `"NOME": {"id": numero, "export": "EXPORT-OUTRO-V{v}"}`.

---

## 📈 Monitoramento com Prometheus

Depois de um `check-meus-blocos`, exporte as métricas, por exemplo para o *textfile collector* do Node Exporter:
```bash
asn-toolkit prometheus --snapshot .asn-toolkit-last.json > /var/lib/node_exporter/asn_toolkit.prom
```
Métricas por prefixo: `bgp_prefix_origin_ok`, `bgp_prefix_alerts`, `bgp_prefix_severity` (ok=0, info=1, warning=2, critical=3), `bgp_prefix_upstreams_seen` e `bgp_prefix_rpki_status`.

---

## 📡 Fontes de dados

- [RIPEstat Data API](https://stat.ripe.net/docs/data_api): visibilidade, AS-PATH e RPKI
- [PeeringDB API](https://www.peeringdb.com/apidocs/): redes e IXs
- [NTT IRRd (GraphQL)](https://rr.ntt.net/): AS-SETs e prefixos para o gerador
- [IRRd da NTT](https://rr.ntt.net/): objetos route/route6 de RADB, TC, LACNIC, REGISTROBR e outros, via HTTPS (não precisa da porta 43)
- [rdap.org](https://rdap.org/): registros RDAP
- [IX.br (participantes)](https://ix.br/particip/)
- [Team Cymru (IP to ASN)](https://team-cymru.com/community-services/ip-to-asn-mapping/): opcional, com `prefix --cymru`

---

## 🧪 Testes

Os testes usam só `unittest` e fixtures em [tests/fixtures/](tests/fixtures/), sem chamadas de rede:
```bash
PYTHONPATH=src python3 -m unittest discover -s tests
```

Verificação completa via Docker (Python 3.10 a 3.14 e build da imagem), igual ao CI:
```bash
scripts/ci-local.sh            # todas as versões
scripts/ci-local.sh 3.10 3.14  # só algumas
```

---

## 🤝 Contribuição

1. Faça um fork do projeto.
2. Crie uma branch (`git checkout -b feature/nova-funcionalidade`).
3. Faça commit das mudanças e push para a branch.
4. Abra um pull request.

## 📄 Licença

MIT. Veja [LICENSE](LICENSE).
