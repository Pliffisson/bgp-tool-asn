# ASN Toolkit

Painel web + CLI para acompanhar um AS (RIPEstat, IRR, RPKI, PeeringDB, RDAP, IX.br) e gerar configuração de sessão BGP para 6 fabricantes. Uso, variáveis do `.env` e opções da CLI estão no [README.md](README.md); aqui fica o que é preciso para mexer no código.

## Regras do projeto

- **Só biblioteca padrão do Python** (3.10+), inclusive no painel: HTML, CSS e JS puros, sem React, CDN, npm ou build.
- **O gerador só produz texto.** Nunca conectar nem aplicar nada em roteador.
- **Dados de documentação em testes, exemplos e docs**: ASNs 64496-64511, `192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24`, `2001:db8::/32`. O repositório está no GitHub: nada de ASN, cliente ou perfil real.
- `.env`, `meus-blocos.json`, `estado/` e o perfil real do roteador ficam fora do git.
- Testes sem rede.

## Comandos

```bash
PYTHONPATH=src python3 -m unittest discover -s tests       # suíte toda (~6 s)
PYTHONPATH=src python3 -m unittest tests.test_bgpgen       # um módulo
PYTHONPATH=src python3 -c 'from asn_toolkit import main; raise SystemExit(main())' serve --port 8091   # sem instalar
scripts/ci-local.sh 3.10 3.14                              # testes em Docker + imagem; sem argumentos, 3.10 a 3.14
docker compose up -d --build painel verificador            # aplica a mudança nos containers
```

- O painel em Docker roda o pacote dentro da imagem: mudança em `src/` só aparece depois do `--build`. O build roda a suíte e falha se algum teste falhar.
- O workflow do GitHub só roda manualmente; a verificação antes de commit/PR é `scripts/ci-local.sh`.
- `python3 src/asn_toolkit/__init__.py` não funciona (import relativo em `webui.py`), apesar dos fallbacks `except ImportError` nos módulos.

## Mapa do código (`src/asn_toolkit/`)

Os arquivos são grandes: localize a função com `grep -n` e leia só o trecho.

| Arquivo | Conteúdo |
|---|---|
| `__init__.py` | Tudo que acessa a rede, a CLI e o servidor HTTP. Na ordem: fetch/cache, fontes (`get_*`, `irr_*`, `peeringdb_*`, `rdap_*`), `collect_session_data`, análise de prefixo e alertas, snapshot e relatórios, `run_doctor`, `build_spec`, `WebHandler`, `api_*`, caches do painel, `build_parser`, `main`. |
| `bgpgen.py` | Gerador, sem rede. Constantes de política no topo (bogons, `TRANSIT_ASNS`, `LOCAL_PREF`, `MAX_CONE_ASNS`), `SessionSpec`, `Plan`, `build_plan`, checklist e passos de aplicação, um `render_<vendor>` por fabricante, `RENDERERS`, `generate`. |
| `perfil.py` | `Profile` (JSON com os nomes que a caixa já usa) e o renderizador Junos que se encaixa neles. Só Junos, só `customer` e `upstream`. |
| `webui.py` | A página inteira na string `PAGE` (CSS, HTML, JS). Placeholders `__ENW_LOGO__`, `__ENW_FAVICON__` e `__VENDOR_LOGOS__` são trocados no fim. |
| `marca_enw.py`, `logos_fabricantes.py` | Base64 e paths SVG. Não vale a pena ler. |

## Fluxos

**Gerador (CLI e painel usam o mesmo motor):** `collect_session_data` (PeeringDB + IRR) → `build_spec` → `bgpgen.generate` → `build_plan` valida e monta a política neutra → `RENDERERS[vendor]`, ou `perfil.render` se houver perfil. Decisão de política vai no `Plan`; o renderizador só traduz para a sintaxe.
- Só `customer` e `peer` filtram por IRR (`needs_irr`). AS-SET acima de 500 ASNs é recusado (`too_large`).
- A saída tem parte 1 (objetos compartilhados) e parte 2 (sessão), montadas por `compose`.

**Painel:**

| Rota | Função |
|---|---|
| `GET /api/meta` | Fabricantes, tipos, perfil, versão. Também é o healthcheck. |
| `GET /api/dashboard?asn=&refresh=1` | `cached_dashboard` → `api_dashboard` → `api_asn_info`. Sem `asn`, usa o do perfil. |
| `POST /api/asn/detail` | Segunda etapa, lenta: visibilidade por prefixo e nomes dos vizinhos. |
| `POST /api/asn` | `api_asn_info` sozinho; a página não usa. |
| `GET /api/overview`, `GET /api/report.md` | Leem só o snapshot do verificador, sem rede. |
| `POST /api/doctor` | Testa uma fonte (`{"source": ...}`) ou todas. |
| `POST /api/lookup`, `POST /api/generate` | Busca do vizinho e geração. |

No JS, a navegação é por hash: `#/`, `#/asn/AS64500` e `#/gerador` (função `route`).

**Auditoria:** o serviço `verificador` roda `check-meus-blocos` em loop e grava `estado/last.json`; o painel lê esse arquivo.

## Cuidados

- **Rede:** toda consulta passa por `fetch_json`, `fetch_text`, `irr_graphql` ou `whois_query`, que os testes substituem com `patch_sources` (`tests/fakes.py`). Uma saída nova para a rede por outro caminho escapa dos testes.
- **Erros:** `ToolError` (e `bgpgen.SpecError` no gerador) vira mensagem limpa na CLI e HTTP 400 na API. Fonte fora do ar vira aviso no resultado, sem derrubar o resto.
- **RIPEstat** segura quem manda rajada: `api_asn_detail` usa 4 workers de propósito. Resultado parcial não fica no cache cheio (60 s no dashboard, nada no detalhe).
- **IRR** é consultado por GraphQL no IRRd da NTT, via HTTPS, porque a porta 43 costuma estar bloqueada. Fontes fracas (RADB, ALTDB…) sem ROA geram aviso, nunca bloqueiam.
- **XSS/CSP:** texto vindo da API entra na página por `textContent`, nunca como HTML. A CSP só permite `data:` para imagens e nenhum recurso externo.
- **Junos:** community com vários `members` é E lógico, por isso existe a genérica `CM-CLIENTES`. Por padrão (`role_policies=auto`), upstream só referencia as políticas `IMPORT`/`FINAL` da caixa, sem redefini-las: `set` acrescentaria terms à política em produção.
- **RouterOS:** blocos de até 80 comandos (`ROS_SAFE_MODE_BLOCK`), porque o Safe Mode guarda 100 ações e depois disso sai sem desfazer.
- **SR OS:** `enforce-first-as` vai junto com `update-fault-tolerance`, senão uma rota errada derruba a sessão.
- **Painel sem login:** o padrão é escutar em `127.0.0.1`.

**Fabricante novo** mexe em: `VENDORS`, `render_*`, `RENDERERS`, `check_pattern`/`name_check_command`, `activate_commands`, `_apply_steps` e `checklist` em `bgpgen.py`; o path em `logos_fabricantes.py`; `VENDOR_INFO` em `webui.py`; testes e README.

## Convenções

- Interface, mensagens e documentação em português. Comentários e textos do Python geralmente sem acento; a página do painel e o README, com acento.
- Commits em inglês, no imperativo, uma linha, sem prefixo do tipo `feat:`. Branch de trabalho e PR para `main`.
- Mudou comportamento, opção ou variável: atualize o README e os comentários de `compose.yaml` e `.env.example`.
