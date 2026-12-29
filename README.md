# ASN Toolkit

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Painel web para acompanhar um AS na internet e gerar configuração de sessões BGP com boas práticas. Roda em Docker Compose, com a identidade visual da ENW, e usa só a biblioteca padrão do Python.

- **Painel do AS:** anúncios, prefixos, vizinhos, cobertura RPKI/IRR e atividade BGP do seu AS ou de qualquer outro.
- **Auditoria dos seus blocos:** um verificador confere periodicamente origem, RPKI, IRR e upstreams dos seus prefixos.
- **Gerador de sessão BGP:** Huawei VRP, Juniper Junos, Cisco IOS-XR, MikroTik RouterOS v7, Arista EOS e Nokia SR OS. Só gera texto: nada é aplicado no roteador.

## Sumário
- [Subir com Docker Compose](#subir-com-docker-compose)
- [Configuração](#configuração)
- [Painel](#painel)
- [Gerador de sessão BGP](#gerador-de-sessão-bgp)
- [Linha de comando](#linha-de-comando)
- [Fontes de dados](#fontes-de-dados)
- [Desenvolvimento](#desenvolvimento)

---

## Subir com Docker Compose

```bash
git clone https://github.com/Pliffisson/bgp-tool-asn.git
cd bgp-tool-asn
cp .env.example .env          # IP, porta, intervalo, UID/GID e perfil
mkdir -p estado               # snapshot do verificador
docker compose up -d --build  # painel em http://127.0.0.1:8090
```

São dois serviços na mesma imagem:

| Serviço | O que faz |
|---|---|
| `painel` | O painel web (`asn-toolkit serve`). |
| `verificador` | Roda a auditoria dos seus blocos a cada `ASN_TOOLKIT_INTERVALO` segundos e grava o snapshot que o painel mostra. |

Depois de mudar o código, recrie os dois: `docker compose up -d --build painel verificador`. O build roda os testes; se algum falhar, a imagem não é gerada.

Comandos avulsos usam o serviço `asn-toolkit`, com a pasta do projeto em `/data`:
```bash
docker compose run --rm asn-toolkit doctor
```

Cada serviço tem limite de 1 CPU e 256 MiB.

---

## Configuração

### `.env`

| Variável | Padrão | Uso |
|---|---|---|
| `ASN_TOOLKIT_IP` | `127.0.0.1` | IP do host onde o painel escuta. |
| `ASN_TOOLKIT_PORTA` | `8090` | Porta do painel no host. |
| `ASN_TOOLKIT_ESTADO` | `./estado` | Pasta do snapshot. Crie antes do primeiro `up`. |
| `ASN_TOOLKIT_UID` / `ASN_TOOLKIT_GID` | `1000` | Usuário dos containers. Use o seu (`id`) para os arquivos ficarem no seu nome. |
| `ASN_TOOLKIT_INTERVALO` | `3600` | Segundos entre uma auditoria e a próxima. |
| `ASN_TOOLKIT_PERFIL` | vazio | Caminho absoluto do perfil do roteador (opcional). |

O painel não tem login. Só troque `127.0.0.1` pelo IP da máquina em rede confiável, ou ponha um proxy com autenticação na frente.

### `meus-blocos.json`

O verificador lê este arquivo da raiz do projeto. Sem ele, só avisa no log e tenta de novo no próximo ciclo. Para gerar um ponto de partida com os prefixos que o seu ASN anuncia:
```bash
docker compose run --rm asn-toolkit discover AS64500 -o meus-blocos.json
```

Os campos da raiz valem para todos os prefixos, e cada prefixo pode sobrescrevê-los:
```json
{
  "asn": "AS64500",
  "expected_upstreams": ["AS64510", "AS64511"],
  "prefixes": [
    { "name": "Bloco IPv4 principal", "prefix": "203.0.113.0/24" },
    { "name": "Bloco IPv6 principal", "prefix": "2001:db8::/32" }
  ]
}
```
Exemplo completo em [examples/meus-blocos.example.json](examples/meus-blocos.example.json). O arquivo fica fora do git.

### Perfil do roteador (opcional, Junos)

Um JSON com os nomes de listas, communities e políticas que a sua caixa já usa. Com ele, o painel abre no seu AS (`local_asn`) e o gerador encaixa upstreams e clientes novos no padrão existente: communities por operadora e por cliente, community genérica de clientes e terms inseridos antes do term final dos EXPORTs.

- Modelo: [examples/perfil-exemplo.json](examples/perfil-exemplo.json). Guarde o seu **fora do repositório** e aponte `ASN_TOOLKIT_PERFIL` para ele.
- `upstreams`: cada operadora é `"NOME": numero` (community `CM-UP-NOME`, export `EXPORT-NOME-Vx`). Se o export tiver outro nome: `"NOME": {"id": numero, "export": "EXPORT-OUTRO-V{v}"}`.
- `communities.no_announce_base` (opcional, ex.: `3000`): liga o desvio por operadora. Cada operadora ganha `CM-NAO-NOME` = `LOCAL:3000:N`, com o mesmo `N` de `upstreams`, e um term `NAO-NOME` antes do term dos seus blocos no export dela, que recusa a rota marcada. Para tirar um bloco seu da operadora, marque a rota estática dele com essa community. Cliente novo sai com um term `NAO-NOME` por operadora em `BGPVx-TAG-CLIENTE`, desativado: `activate` tira o cliente daquela operadora e `deactivate` devolve. Clientes que já existiam não ganham esse term. O prefixo da community muda com `no_announce_prefix` (padrão `CM-NAO-`).
- `accepted_no_roa`: prefixos seus sem ROA por motivo conhecido, como um bloco alugado cujo dono não emite ROA (`{"prefixo": "motivo"}`). Aparecem como "sem ROA · aceito" e não geram alerta.

---

## Painel

O menu lateral tem duas telas.

**Consultar ASN** abre no seu AS. Sem perfil, o painel pergunta qual ASN acompanhar. A busca do topo abre o mesmo painel para qualquer ASN (`#/asn/AS64500`), e **Meu AS** volta para o seu.
- KPIs de anúncios, prefixos IPv4 e IPv6, vizinhos, ROA válido e IRR.
- Gráfico de prefixos no tempo (7D, 30D, 90D ou 12M), com o período anterior tracejado.
- Cobertura dos prefixos (IRR, RPKI e visibilidade) e peso de cada vizinho no RIS. Clique num vizinho para abrir o AS dele.
- Atividade BGP por dia em 26 semanas.
- **Detalhes do AS:** vizinhos, prefixos, route objects, AS-SETs, IXs, facilidades, verificações de segurança e registro.
- **Fontes externas:** testa ao vivo cada fonte de dados. Cada linha atualiza assim que a sua fonte responde.
- **Auditoria dos meus blocos** (só no seu AS): resultado do verificador, com filtro por status e download do relatório `.md`.

Os dados ficam 10 min em cache. O botão de atualizar busca tudo de novo. Visibilidade por prefixo e nomes dos vizinhos chegam numa segunda etapa, porque dependem de várias consultas ao RIPEstat. Se o RIPEstat não responder, o painel avisa quantos nomes faltaram.

**Gerador de sessão BGP**: escolha o tipo de sessão e o ASN do vizinho, clique no card do fabricante do seu roteador e preencha a sessão. Nos outros AS, o botão **Gerar sessão BGP** abre o gerador com o ASN preenchido.

---

## Gerador de sessão BGP

O gerador busca o AS-SET e os prefixos do vizinho no IRR e monta a configuração. Ele segue as RFC 7454 e 8212 e o MANRS.

| Fabricante | `--vendor` | Aplicação com rollback |
|---|---|---|
| Huawei VRP | `huawei` | `commit trial` |
| Juniper Junos | `junos` | `commit confirmed` |
| Cisco IOS-XR | `iosxr` | `commit confirmed` |
| MikroTik RouterOS v7 | `routeros` | Safe Mode, em blocos de até 80 comandos |
| Arista EOS | `eos` | `configure session` + `commit timer` |
| Nokia SR OS (MD-CLI) | `sros` | `edit-config private` + `commit confirmed` |

Arista EOS e Nokia SR OS ainda não foram testados em equipamento real: valide em laboratório antes de usar em produção.

**Tipos de sessão:** cliente de trânsito, peering bilateral, upstream e IX/route server.

**Filtros em todas as sessões:**
- bogons IPv4/IPv6, prefixos longos demais (/25+ e /49+), ASNs bogon e rejeição por padrão (RFC 8212);
- RPKI inválido descartado;
- max-prefix e senha MD5.

**No cliente de trânsito:**
- prefixos filtrados pelo IRR;
- AS-PATH começando no ASN do cliente e só com ASNs do AS-SET dele (até 20; acima disso só o primeiro AS é conferido);
- recusa de rotas com grandes operadoras no caminho (lista do [NLNOG BGP Filter Guide](https://bgpfilterguide.nlnog.net/)).

**Checagem de first-AS:** no Huawei e no IOS-XR ela já vem ligada; no Junos, no EOS e no SR OS o gerador a liga. No SR OS ela vai junto com `error-handling update-fault-tolerance true`, senão uma rota fora da regra derruba a sessão.

**Blackhole (RFC 7999):** o cliente marca um IP dos blocos dele com `65535:666` e a rota é descartada na sua rede, com no-export. Não é repassada às operadoras. Desligue com `--no-blackhole` ou pela caixa no painel.

**Fontes do IRR:** o resumo mostra de qual banco veio cada prefixo. Prefixos que só estão em bancos sem conferência do dono (RADB, ALTDB…) e não têm ROA geram aviso, mas continuam aceitos.

**Saída em duas partes:**
1. **Objetos compartilhados:** bogons, seus blocos etc. São aplicados uma vez por roteador; `--no-shared` os omite.
2. **Sessão:** uma por família (`BGP-<NOME>-v4`), com `IMPORT-`/`EXPORT-<NOME>-V4`.

O cabeçalho traz o comando para conferir se os nomes já existem no roteador e o passo a passo com rollback.

Outras opções:

| Opção | Uso |
|---|---|
| `--shutdown` | Gera a sessão desativada: tudo configurado, mas a sessão não sobe (ex.: migração). |
| `--name-prefix LAB` | Põe um prefixo em todos os nomes, para testes. |
| `--short-name NOME` | Nome curto do vizinho nos objetos (padrão `AS<número>`). |
| `--export full\|default\|partial` | O que anunciar para o cliente. |

Exemplo:
```bash
asn-toolkit gen-config AS64511 --vendor junos --type customer \
  --local-asn 64496 --neighbor-v4 198.51.100.1 --short-name CLIENTE1 --own-prefix 203.0.113.0/24
```

---

## Linha de comando

O painel cobre o uso do dia a dia. A CLI serve para scripts e para rodar fora do Docker. Ela também não tem dependências: com Python 3.10+, `python3 -m pip install .` instala o comando `asn-toolkit`.

| Comando | O que faz |
|---|---|
| `serve` | Painel web (`--host`, `--port`, `--snapshot`, `--profile`). |
| `check-meus-blocos` | Auditoria dos blocos de `meus-blocos.json`. `--report`/`--html-report` geram relatório; `--fail-on-alert` sai com código 2 se houver alerta. |
| `discover ASN` | Gera o `meus-blocos.json` a partir dos prefixos anunciados pelo ASN. |
| `gen-config ASN` | Gerador de sessão BGP. |
| `doctor` | Testa o acesso a cada fonte de dados. Útil em redes com firewall restritivo. |

`asn-toolkit COMANDO --help` mostra todas as opções.

---

## Fontes de dados

- [RIPEstat Data API](https://stat.ripe.net/docs/data_api): visibilidade, AS-PATH, vizinhos e RPKI.
- [IRRd da NTT](https://rr.ntt.net/) (GraphQL via HTTPS): AS-SETs, prefixos e route objects de RADB, TC, LACNIC, REGISTROBR e outros.
- [PeeringDB](https://www.peeringdb.com/apidocs/): redes, IXs e facilidades.
- [rdap.org](https://rdap.org/): registros.
- [IX.br](https://ix.br/particip/): participantes.

---

## Desenvolvimento

O código fica em [src/asn_toolkit/](src/asn_toolkit/):

| Arquivo | Conteúdo |
|---|---|
| `__init__.py` | Consultas às fontes, CLI e servidor HTTP do painel. |
| `webui.py` | Página do painel: HTML, CSS e JS. |
| `bgpgen.py` | Gerador: plano neutro e um renderizador por fabricante. |
| `perfil.py` | Perfil do roteador (Junos). |
| `marca_enw.py`, `logos_fabricantes.py` | Logo da ENW e logos dos fabricantes, embutidos na página. |

Os testes usam só `unittest` e fixtures em [tests/fixtures/](tests/fixtures/), sem rede:
```bash
PYTHONPATH=src python3 -m unittest discover -s tests
scripts/ci-local.sh            # o mesmo que o CI: Python 3.10 a 3.14 e build da imagem
```

## Licença

MIT. Veja [LICENSE](LICENSE).
