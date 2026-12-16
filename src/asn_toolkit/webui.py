"""Painel web (asn-toolkit serve): visao geral do ultimo check e gerador de sessao BGP.

Fica num modulo Python para ir junto no pacote sem configurar package-data.
Sem bibliotecas externas: HTML, CSS e JavaScript puros. Todo texto vindo da
API entra na pagina por textContent, nunca como HTML.
"""

PAGE = r"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ASN Toolkit</title>
<style>
  :root {
    --bg: #f6f7f9; --panel: #ffffff; --ink: #1b1f24; --muted: #5b6573; --line: #dde1e6;
    --accent: #1f5fbf; --accent-ink: #ffffff; --accent-soft: #e8effa; --line-strong: #c3cad3; --warn-bg: #fff6e0; --warn-ink: #7a5300; --warn-fill: #d99a00;
    --err-bg: #fdecec; --err-ink: #9b1c1c; --ok: #1d7a46; --ok-bg: #e6f4ec; --code-bg: #0f1720; --code-ink: #e3e9f0;
    --radius: 12px; --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --bg: #11151a; --panel: #181d23; --ink: #e6e9ed; --muted: #9aa4b1; --line: #2a313a;
      --accent: #5b9bff; --accent-ink: #0b0f14; --accent-soft: #1a2a44; --line-strong: #3b4552; --warn-bg: #3a2e12; --warn-ink: #f3d28b; --warn-fill: #e0b040;
      --err-bg: #3d1717; --err-ink: #ffb4b4; --ok: #5fd08f; --ok-bg: #133222; --code-bg: #0b0f14; --code-ink: #dbe3ec;
    }
  }
  * { box-sizing: border-box; }
  body { margin: 0; font: 15px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
         background: var(--bg); color: var(--ink); }
  .app { display: grid; grid-template-columns: 232px minmax(0, 1fr); min-height: 100vh; }
  .sidebar { position: sticky; top: 0; height: 100vh; display: flex; flex-direction: column; gap: 18px;
             padding: 16px 12px; background: var(--panel); border-right: 1px solid var(--line); }
  .brand { display: flex; align-items: center; gap: 10px; padding: 2px 6px; }
  .brand-mark { flex: none; display: grid; place-items: center; width: 32px; height: 32px; border-radius: 8px;
                background: var(--accent); color: var(--accent-ink); }
  .brand-mark svg { width: 18px; height: 18px; }
  .brand-text b { display: block; font-size: 15px; line-height: 1.3; }
  .brand-text span { display: block; color: var(--muted); font-size: 12px; line-height: 1.3; }
  .nav-group { display: flex; flex-direction: column; gap: 2px; }
  .nav-label { margin: 0 0 4px; padding: 0 10px; font-size: 11px; font-weight: 650; letter-spacing: .06em;
               text-transform: uppercase; color: var(--muted); }
  .nav-link { display: flex; align-items: center; gap: 10px; padding: 7px 10px; border-radius: 6px;
              color: var(--muted); text-decoration: none; font-size: 14px; white-space: nowrap; }
  .nav-link svg { flex: none; width: 16px; height: 16px; }
  .nav-link:hover { background: var(--bg); color: var(--ink); }
  .nav-link[aria-current="page"] { background: var(--bg); color: var(--ink); font-weight: 600; }
  .nav-link:focus-visible, a.btn:focus-visible, button:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
  .side-foot { margin-top: auto; padding: 0 10px; color: var(--muted); font-size: 12px; }
  .page { padding: 28px 32px; max-width: 1440px; width: 100%; }
  .page-head { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap;
               margin-bottom: 20px; }
  .page-head h1 { margin: 0; font-size: 22px; font-weight: 650; letter-spacing: -.01em; }
  .page-head p { margin: 2px 0 0; color: var(--muted); font-size: 13px; }
  .actions { display: flex; gap: 8px; flex-wrap: wrap; }
  .gen-grid { display: grid; grid-template-columns: minmax(340px, 440px) minmax(0, 1fr); gap: 20px; align-items: start; }
  .stack { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
  @media (max-width: 900px) {
    .app { grid-template-columns: 1fr; }
    .sidebar { position: static; height: auto; flex-direction: row; align-items: center; gap: 4px;
               overflow-x: auto; padding: 10px 12px; border-right: 0; border-bottom: 1px solid var(--line); }
    .brand { margin-right: 8px; } .brand-text span, .nav-label, .side-foot { display: none; }
    .nav-group { flex-direction: row; }
    .page { padding: 16px; }
    .gen-grid { grid-template-columns: 1fr; }
  }
  section { background: var(--panel); border: 1px solid var(--line); border-radius: 12px; padding: 20px;
            box-shadow: 0 1px 2px rgba(16, 24, 40, .04); }
  h2 { margin: 0 0 12px; font-size: 15px; font-weight: 650; color: var(--ink); }
  label, legend { display: block; font-size: 13px; font-weight: 600; margin: 14px 0 6px; padding: 0; }
  label .hint { font-weight: 400; color: var(--muted); }
  fieldset { border: 0; margin: 0; padding: 0; min-width: 0; }
  input, select, textarea { width: 100%; padding: 9px 12px; border: 1px solid var(--line); border-radius: 8px;
       background: var(--panel); color: var(--ink); font: inherit; font-size: 14px;
       transition: border-color .15s, box-shadow .15s; }
  input::placeholder, textarea::placeholder { color: var(--muted); opacity: .6; }
  input:hover, select:hover, textarea:hover { border-color: var(--line-strong); }
  textarea { min-height: 64px; font-family: var(--mono); font-size: 13px; }
  input:focus, select:focus, textarea:focus { outline: none; border-color: var(--accent);
       box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent) 22%, transparent); }
  .row { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
  .check { display: flex; gap: 10px; align-items: flex-start; font-weight: 500; margin-top: 14px; }
  .check input { width: 16px; height: 16px; margin: 2px 0 0; flex: none; accent-color: var(--accent); }
  .check .hint { display: block; font-size: 12px; font-weight: 400; margin-top: 1px; }
  .group { margin-top: 18px; padding-top: 4px; border-top: 1px solid var(--line); }
  .group:first-child { margin-top: 10px; border-top: 0; padding-top: 0; }
  .group-title { margin: 12px 0 0; font-size: 12px; font-weight: 650; letter-spacing: .05em; text-transform: uppercase;
                 color: var(--muted); }
  .field-hint { margin: 6px 0 0; color: var(--muted); font-size: 12px; }
  .req { color: var(--err-ink); font-weight: 600; }
  .guard { margin-top: 14px; padding: 12px 14px; border: 1px solid var(--line); border-radius: 10px;
           background: var(--accent-soft); }
  .guard-title { display: flex; align-items: center; gap: 8px; margin: 0; font-size: 13px; font-weight: 650; }
  .guard-title svg { width: 16px; height: 16px; color: var(--accent); flex: none; }
  .guard ul { margin: 8px 0 0; padding-left: 18px; font-size: 13px; }
  .guard li + li { margin-top: 4px; }
  .guard .asn-list { font-family: var(--mono); font-size: 12px; overflow-wrap: anywhere; }
  .guard .guard-warn { margin: 8px 0 0; color: var(--warn-ink); font-size: 12px; }
  details.advanced { margin-top: 18px; padding-top: 12px; border-top: 1px solid var(--line); }
  details.advanced summary { color: var(--ink); font-size: 13px; font-weight: 600; }
  button { margin-top: 16px; padding: 10px 16px; border: 0; border-radius: 8px; background: var(--accent);
           color: var(--accent-ink); font: inherit; font-size: 14px; font-weight: 600; cursor: pointer;
           transition: filter .15s, background-color .15s; }
  button:hover:not(:disabled) { filter: brightness(1.08); }
  button.block { width: 100%; }
  button.secondary, a.btn { background: transparent; color: var(--accent); border: 1px solid var(--line); margin-top: 0; }
  a.btn { display: inline-block; padding: 10px 16px; border-radius: 8px; font-weight: 600; font-size: 14px;
          text-decoration: none; }
  a.btn:hover, button.secondary:hover { background: var(--bg); }
  button:disabled { opacity: .55; cursor: progress; }
  .hidden { display: none !important; }
  .msg { padding: 10px 12px; border-radius: 6px; margin-top: 12px; font-size: 14px; }
  .msg.error { background: var(--err-bg); color: var(--err-ink); }
  .msg.warn { background: var(--warn-bg); color: var(--warn-ink); }
  ul.warnings { margin: 0; padding-left: 18px; }
  .stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 10px; margin: 8px 0 4px; }
  .stat { border: 1px solid var(--line); border-radius: 6px; padding: 10px; }
  .stat b { display: block; font-size: 20px; font-variant-numeric: tabular-nums; }
  .stat span { color: var(--muted); font-size: 12px; }
  .peer-name { font-size: 17px; font-weight: 650; margin: 0; }
  .muted { color: var(--muted); font-size: 13px; }
  details { margin-top: 10px; }
  details summary { cursor: pointer; font-size: 13px; color: var(--accent); }
  details pre { max-height: 220px; overflow: auto; background: var(--bg); padding: 8px; border-radius: 6px;
                font-size: 12px; margin: 6px 0 0; }
  .config-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 10px; }
  .config-head h2 { margin: 0; }
  pre.config { margin: 0; background: var(--code-bg); color: var(--code-ink); padding: 14px; border-radius: 6px;
               overflow: auto; max-height: 70vh; font: 12.5px/1.45 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
  ol.checklist { margin: 8px 0 0; padding-left: 20px; font-size: 14px; }
  .copied { color: var(--ok); font-size: 13px; }
  code, .mono { font-family: var(--mono); font-size: 13px; }
  pre.cmd { margin: 8px 0 0; padding: 10px 12px; border-radius: 6px; background: var(--code-bg); color: var(--code-ink);
            font: 13px/1.45 var(--mono); overflow-x: auto; }
  .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 14px; margin-bottom: 16px; }
  .kpi { background: var(--panel); border: 1px solid var(--line); border-radius: var(--radius); padding: 16px; }
  .kpi-label { color: var(--muted); font-size: 13px; }
  .kpi-value { margin: 4px 0 8px; font-size: 26px; font-weight: 650; font-variant-numeric: tabular-nums; line-height: 1.2; }
  .kpi-value small { color: var(--muted); font-size: 15px; font-weight: 500; }
  .ov-grid { display: grid; grid-template-columns: minmax(0, 1fr) 300px; gap: 16px; align-items: start; }
  @media (max-width: 1100px) { .ov-grid { grid-template-columns: 1fr; } }
  .section-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap;
                  margin-bottom: 12px; }
  .section-head h2 { margin: 0; }
  .segmented { display: inline-flex; padding: 2px; gap: 2px; border: 1px solid var(--line); border-radius: 7px;
               background: var(--bg); }
  .segmented button { margin: 0; padding: 4px 10px; background: transparent; color: var(--muted); font-size: 13px;
                      font-weight: 500; border-radius: 5px; }
  .segmented button[aria-pressed="true"] { background: var(--panel); color: var(--ink); font-weight: 600;
                                           box-shadow: 0 0 0 1px var(--line); }
  .segmented button span { margin-left: 4px; font-variant-numeric: tabular-nums; color: var(--muted); }
  .table-wrap { overflow-x: auto; margin: 0 -20px -20px; }
  table { width: 100%; border-collapse: collapse; font-size: 14px; }
  th { text-align: left; font-size: 12px; font-weight: 600; color: var(--muted); padding: 8px 12px;
       border-bottom: 1px solid var(--line); white-space: nowrap; }
  td { padding: 10px 12px; border-top: 1px solid var(--line); vertical-align: top; }
  tbody tr:first-child td { border-top: 0; }
  th:first-child, td:first-child { padding-left: 20px; } th:last-child, td:last-child { padding-right: 20px; }
  td .sub { display: block; color: var(--muted); font-size: 12px; margin-top: 2px; }
  .badge { display: inline-flex; align-items: center; gap: 6px; padding: 2px 8px; border-radius: 999px;
           font-size: 12px; font-weight: 600; white-space: nowrap; }
  .badge::before { content: ""; width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
  .b-ok { background: var(--ok-bg); color: var(--ok); }
  .b-warn { background: var(--warn-bg); color: var(--warn-ink); }
  .b-crit { background: var(--err-bg); color: var(--err-ink); }
  .b-neutral { background: var(--bg); color: var(--muted); box-shadow: inset 0 0 0 1px var(--line); }
  ul.sources { list-style: none; margin: 0; padding: 0; }
  ul.sources li { display: grid; grid-template-columns: 1fr auto auto; gap: 4px 10px; align-items: center;
                  padding: 8px 0; border-top: 1px solid var(--line); font-size: 14px; }
  ul.sources li:first-child { border-top: 0; }
  ul.sources .time { color: var(--muted); font-size: 12px; font-variant-numeric: tabular-nums; }
  ul.sources .detail { grid-column: 1 / -1; color: var(--muted); font-size: 12px; overflow-wrap: anywhere; }
  .no-rows { color: var(--muted); padding: 20px 18px; text-align: center; }
  .card-head { display: flex; align-items: center; gap: 12px; margin-bottom: 4px; }
  .card-head h2 { margin: 0; }
  .card-head p { margin: 1px 0 0; color: var(--muted); font-size: 13px; }
  .step-num { flex: none; display: grid; place-items: center; width: 28px; height: 28px; border-radius: 50%;
              background: var(--accent-soft); color: var(--accent); font-size: 13px; font-weight: 700; }
  .stepper { display: flex; align-items: center; gap: 12px; margin: -4px 0 22px; padding: 14px 18px;
             background: var(--panel); border: 1px solid var(--line); border-radius: 12px; overflow-x: auto; }
  .stepper li { display: flex; align-items: center; gap: 10px; flex: 1; min-width: max-content; list-style: none; }
  .stepper li:not(:last-child)::after { content: ""; flex: 1; min-width: 24px; height: 2px; border-radius: 2px;
                                        background: var(--line); }
  .stepper li.done:not(:last-child)::after { background: var(--accent); }
  .stepper .dot { flex: none; display: grid; place-items: center; width: 26px; height: 26px; border-radius: 50%;
                  border: 2px solid var(--line); color: var(--muted); font-size: 12px; font-weight: 700; }
  .stepper .dot svg { width: 14px; height: 14px; }
  .stepper li.active .dot { border-color: var(--accent); background: var(--accent); color: var(--accent-ink);
                            box-shadow: 0 0 0 4px var(--accent-soft); }
  .stepper li.done .dot { border-color: var(--accent); background: var(--accent-soft); color: var(--accent); }
  .stepper .label b { display: block; font-size: 13px; font-weight: 600; color: var(--muted); }
  .stepper li.active .label b, .stepper li.done .label b { color: var(--ink); }
  .stepper .label span { display: block; font-size: 12px; color: var(--muted); }
  .type-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  .type-card { position: relative; display: flex; gap: 10px; align-items: flex-start; margin: 0; padding: 11px 12px;
               border: 1px solid var(--line); border-radius: 10px; cursor: pointer; font-weight: 400;
               transition: border-color .15s, background-color .15s; }
  .type-card:hover { border-color: var(--line-strong); }
  .type-card input { position: absolute; opacity: 0; pointer-events: none; width: 1px; height: 1px; }
  .type-card .icon { flex: none; display: grid; place-items: center; width: 30px; height: 30px; border-radius: 8px;
                     background: var(--bg); color: var(--muted); }
  .type-card .icon svg { width: 16px; height: 16px; }
  .type-card b { display: block; font-size: 13px; font-weight: 600; line-height: 1.3; }
  .type-card small { display: block; color: var(--muted); font-size: 12px; line-height: 1.35; margin-top: 2px; }
  .type-card:has(input:checked) { border-color: var(--accent); background: var(--accent-soft);
                                  box-shadow: 0 0 0 1px var(--accent); }
  .type-card:has(input:checked) .icon { background: var(--accent); color: var(--accent-ink); }
  .type-card:has(input:focus-visible) { outline: 2px solid var(--accent); outline-offset: 2px; }
  .empty-state { display: flex; flex-direction: column; align-items: center; text-align: center; gap: 6px;
                 padding: 56px 24px; border: 1.5px dashed var(--line-strong); border-radius: 12px;
                 background: transparent; box-shadow: none; }
  .empty-icons { display: flex; margin-bottom: 14px; }
  .empty-icons span { display: grid; place-items: center; width: 46px; height: 46px; border-radius: 12px;
                      background: var(--panel); border: 1px solid var(--line); color: var(--muted);
                      box-shadow: 0 2px 6px rgba(16, 24, 40, .06); }
  .empty-icons span:first-child { transform: rotate(-8deg) translate(6px, 4px); }
  .empty-icons span:nth-child(2) { position: relative; z-index: 1; color: var(--accent); }
  .empty-icons span:last-child { transform: rotate(8deg) translate(-6px, 4px); }
  .empty-icons svg { width: 20px; height: 20px; }
  .empty-state h2 { margin: 0; font-size: 16px; }
  .empty-state p { margin: 0; max-width: 420px; color: var(--muted); font-size: 14px; }
  .chip { display: inline-flex; align-items: center; gap: 6px; margin-top: 14px; padding: 5px 12px;
          border-radius: 999px; background: var(--ok-bg); color: var(--ok); font-size: 12px; font-weight: 600; }
  .chip svg { width: 14px; height: 14px; }
  @media (max-width: 520px) { .type-grid { grid-template-columns: 1fr; } }
  .search-row { display: flex; gap: 8px; margin-top: 14px; }
  .search-row input { flex: 1; font-family: var(--mono); }
  .search-row button { margin: 0; white-space: nowrap; }
  .asn-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }
  .asn-head h2 { margin: 0; font-size: 18px; }
  .asn-head p { margin: 2px 0 0; }
  .tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
  .tag { display: inline-flex; align-items: center; padding: 3px 10px; border-radius: 999px; font-size: 12px;
         font-weight: 600; background: var(--bg); color: var(--ink); box-shadow: inset 0 0 0 1px var(--line);
         text-decoration: none; }
  a.tag { color: var(--accent); }
  .tag.mono { font-family: var(--mono); font-weight: 500; }
  .tabs-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap;
               margin: 18px 0 12px; }
  .tabs-head input { width: 220px; padding: 7px 10px; font-family: var(--mono); font-size: 13px; }
  .segmented { flex-wrap: wrap; }
  button.link { margin: 0; padding: 0; background: none; color: var(--accent); font: inherit; font-family: var(--mono);
                font-size: 13px; font-weight: 500; }
  button.link:hover { text-decoration: underline; filter: none; }
  .table-foot { margin: 0; padding: 10px 20px 14px; color: var(--muted); font-size: 12px; }
  .stats .stat.warn b { color: var(--warn-ink); }
  .as-layout { display: grid; grid-template-columns: 210px minmax(0, 1fr); gap: 22px; margin-top: 18px; }
  .as-nav ul { list-style: none; margin: 0; padding: 0; position: sticky; top: 16px; }
  .as-nav li.group { margin: 12px 0 4px; padding: 0 10px; color: var(--muted); font-size: 11px; font-weight: 650;
                     letter-spacing: .05em; text-transform: uppercase; }
  .as-nav button { display: flex; justify-content: space-between; align-items: center; gap: 8px; width: 100%;
                   margin: 0; padding: 7px 10px; border-radius: 7px; background: transparent; color: var(--ink);
                   font-size: 13px; font-weight: 500; text-align: left; }
  .as-nav button.sub { padding-left: 24px; color: var(--muted); font-size: 12.5px; }
  .as-nav button:hover:not(:disabled) { background: var(--bg); filter: none; }
  .as-nav button[aria-current="true"] { background: var(--accent-soft); color: var(--accent); font-weight: 600; }
  .as-nav .count { font-variant-numeric: tabular-nums; color: var(--muted); font-weight: 500; }
  .as-nav .count.warn { color: var(--warn-ink); font-weight: 650; }
  .as-nav .count.crit { color: var(--err-ink); font-weight: 650; }
  @media (max-width: 900px) {
    .as-layout { grid-template-columns: 1fr; }
    .as-nav ul { position: static; display: flex; gap: 4px; overflow-x: auto; padding-bottom: 4px; }
    .as-nav li.group { display: none; }
    .as-nav button, .as-nav button.sub { white-space: nowrap; padding-left: 10px; }
  }
  .as-main { min-width: 0; }
  .as-main .table-wrap { margin: 0; border: 1px solid var(--line); border-radius: 10px; }
  .as-main .tabs-head { margin: 0 0 12px; align-items: flex-end; }
  .as-h { margin: 0; font-size: 15px; font-weight: 650; }
  .as-main .tabs-head p { margin: 2px 0 0; }
  .conn-title { margin: 0 0 10px; font-size: 15px; font-weight: 650; }
  .conn-grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.5fr); gap: 12px; margin-bottom: 24px; }
  @media (max-width: 1100px) { .conn-grid { grid-template-columns: 1fr; } }
  .conn-col { display: grid; gap: 10px; align-content: start; }
  .conn-item { display: flex; justify-content: space-between; align-items: center; gap: 12px; width: 100%; margin: 0;
               padding: 14px 16px; border: 1px solid var(--line); border-left: 3px solid var(--edge, var(--line-strong));
               border-radius: 10px; background: var(--panel); color: var(--ink); font-size: 14px; font-weight: 600;
               text-align: left; }
  .conn-item:hover:not(:disabled) { background: var(--bg); filter: none; }
  .conn-item small { display: block; margin-top: 2px; color: var(--muted); font-size: 12px; font-weight: 400; }
  .conn-item b, .conn-card .head b { font-size: 22px; font-variant-numeric: tabular-nums; }
  .conn-card { border: 1px solid var(--line); border-radius: 10px; padding: 16px; }
  .conn-card .head { display: flex; justify-content: space-between; align-items: baseline; font-weight: 600; }
  .meter { margin-top: 14px; }
  .meter-label { display: flex; justify-content: space-between; font-size: 13px; font-weight: 600; }
  .meter-label span { color: var(--muted); font-weight: 500; font-size: 12px; }
  .seg { display: flex; height: 8px; margin: 6px 0; border-radius: 999px; overflow: hidden; background: var(--bg);
         box-shadow: inset 0 0 0 1px var(--line); }
  .seg span { min-width: 0; }
  .f-ok { background: var(--ok); } .f-warn { background: var(--warn-fill); } .f-crit { background: var(--err-ink); }
  .f-neutral { background: var(--line-strong); } .f-accent { background: var(--accent); }
  .legend { display: flex; flex-wrap: wrap; gap: 2px 14px; color: var(--muted); font-size: 12px; }
  .legend span { display: inline-flex; align-items: center; gap: 5px; }
  .legend i { width: 7px; height: 7px; border-radius: 50%; }
  .kv { display: flex; justify-content: space-between; align-items: baseline; margin-top: 14px; font-size: 13px;
        font-weight: 600; }
  .kv b { font-size: 18px; font-variant-numeric: tabular-nums; }
  .vis { display: inline-flex; align-items: center; gap: 8px; font-variant-numeric: tabular-nums; }
  .vis-bar { width: 64px; height: 6px; border-radius: 999px; overflow: hidden; background: var(--bg);
             box-shadow: inset 0 0 0 1px var(--line); }
  .vis-bar i { display: block; height: 100%; }
  .pending { color: var(--muted); font-size: 12px; }
  .note { margin: 0 0 18px; padding: 10px 12px; border-radius: 8px; background: var(--bg); color: var(--muted);
          font-size: 12.5px; }
  .b-accent { background: var(--accent-soft); color: var(--accent); }
</style>
</head>
<body>
<div class="app">
<aside class="sidebar">
  <div class="brand">
    <span class="brand-mark" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="5" r="2.5"/><circle cx="5" cy="19" r="2.5"/><circle cx="19" cy="19" r="2.5"/><path d="M10.8 7.2 6.2 16.8M13.2 7.2l4.6 9.6M7.5 19h9"/></svg></span>
    <div class="brand-text"><b>ASN Toolkit</b><span id="brand-sub">Sem perfil do roteador</span></div>
  </div>
  <nav class="nav-group" aria-label="Painel">
    <p class="nav-label">Painel</p>
    <a class="nav-link" href="#/" data-view="overview">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/></svg>
      Visão geral</a>
  </nav>
  <nav class="nav-group" aria-label="Operação">
    <p class="nav-label">Operação</p>
    <a class="nav-link" href="#/gerador" data-view="generator">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/></svg>
      Gerador BGP</a>
  </nav>
  <p class="side-foot" id="version"></p>
</aside>

<main>
<div class="page" id="view-overview">
  <div class="page-head">
    <div><h1>Visão geral</h1><p id="ov-meta" class="hidden"></p></div>
    <div class="actions">
      <button type="button" class="secondary hidden" id="ov-reload">Recarregar</button>
      <a class="btn hidden" id="ov-report" href="/api/report.md" download>Baixar relatório .md</a>
    </div>
  </div>
  <div id="ov-error" class="msg error hidden" role="alert"></div>
  <div id="ov-stale" class="msg warn hidden"></div>

  <div class="stack">
  <section>
    <div class="card-head">
      <span class="step-num" aria-hidden="true"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg></span>
      <div><h2>Consultar ASN</h2><p>IRR, prefixos anunciados, PeeringDB e RDAP de qualquer cliente ou operadora</p></div>
    </div>
    <form id="asn-form" class="search-row" autocomplete="off" role="search">
      <input id="asn-q" placeholder="AS64500" aria-label="ASN para consultar" required inputmode="text">
      <button type="submit" id="asn-btn">Consultar</button>
    </form>
    <div id="asn-error" class="msg error hidden" role="alert"></div>
  </section>

  <section id="asn-result" class="hidden" aria-live="polite">
    <div class="asn-head">
      <div><h2 id="ai-title"></h2><p class="muted" id="ai-sub"></p><div class="tags" id="ai-tags"></div></div>
      <button type="button" class="secondary" id="ai-close">Fechar</button>
    </div>
    <div id="ai-warn" class="msg warn hidden"><ul class="warnings"></ul></div>
    <div class="as-layout">
      <nav class="as-nav" aria-label="Seções da consulta"><ul id="as-nav"></ul></nav>
      <div class="as-main">
        <div id="as-overview"></div>
        <div id="as-table" class="hidden">
          <div class="tabs-head">
            <div><h3 class="as-h" id="ai-panel-title"></h3><p class="muted" id="ai-panel-desc"></p></div>
            <input id="ai-filter" type="search" placeholder="Filtrar" aria-label="Filtrar a lista">
          </div>
          <div class="table-wrap">
            <table><thead><tr id="ai-thead"></tr></thead><tbody id="ai-rows"></tbody></table>
            <p class="table-foot" id="ai-foot"></p>
          </div>
        </div>
      </div>
    </div>
  </section>

  <div id="ov-body" class="hidden">
    <div class="kpis">
      <div class="kpi"><div class="kpi-label">Prefixos monitorados</div>
        <div class="kpi-value" id="k-total">0</div><div id="k-total-sub"></div></div>
      <div class="kpi"><div class="kpi-label">RPKI válido</div>
        <div class="kpi-value" id="k-rpki">0</div><div id="k-rpki-sub"></div></div>
      <div class="kpi"><div class="kpi-label">Objeto route no IRR</div>
        <div class="kpi-value" id="k-irr">0</div><div id="k-irr-sub"></div></div>
      <div class="kpi"><div class="kpi-label">Upstreams vistos</div>
        <div class="kpi-value" id="k-up">0</div><div id="k-up-sub"></div></div>
    </div>

    <div class="ov-grid">
      <section>
        <div class="section-head">
          <h2>Auditoria dos meus blocos</h2>
          <div class="segmented" role="group" aria-label="Filtrar por status" id="ov-filter"></div>
        </div>
        <div class="table-wrap">
          <table>
            <thead><tr><th scope="col">Prefixo</th><th scope="col">Origem</th><th scope="col">RPKI</th>
              <th scope="col">IRR</th><th scope="col">Upstreams</th><th scope="col">Status</th></tr></thead>
            <tbody id="ov-rows"></tbody>
          </table>
        </div>
      </section>

      <section aria-live="polite">
        <div class="section-head">
          <h2>Saúde das fontes</h2>
        </div>
        <p class="muted" id="src-hint">Testa RIPEstat, PeeringDB, RDAP, IX.br e IRR agora. Leva alguns segundos.</p>
        <ul class="sources" id="src-list"></ul>
        <button type="button" class="secondary" id="src-btn" style="margin-top:12px">Testar fontes</button>
      </section>
    </div>
  </div>
  </div>
</div>

<div class="page hidden" id="view-generator">
  <div class="page-head">
    <div><h1>Gerador de sessão BGP</h1>
      <p>Busca o AS-SET e os prefixos do vizinho no PeeringDB e no IRR e gera a configuração com filtros de boas práticas.</p></div>
  </div>
  <ol class="stepper" id="stepper" aria-label="Etapas">
    <li data-step="1"><span class="dot">1</span><span class="label"><b>Vizinho</b><span>ASN e AS-SET</span></span></li>
    <li data-step="2"><span class="dot">2</span><span class="label"><b>Sessão</b><span>Fabricante, IPs e filtros</span></span></li>
    <li data-step="3"><span class="dot">3</span><span class="label"><b>Configuração</b><span>Revisar e aplicar</span></span></li>
  </ol>
<div class="gen-grid">
  <div class="stack">
    <section>
      <div class="card-head"><span class="step-num" aria-hidden="true">1</span>
        <div><h2>Vizinho</h2><p>Quem é o vizinho e que tipo de sessão</p></div></div>
      <form id="lookup-form" autocomplete="off">
        <fieldset>
          <legend>Tipo de sessão</legend>
          <div class="type-grid" id="type-grid"></div>
        </fieldset>
        <select id="session_type" name="session_type" class="hidden" aria-hidden="true" tabindex="-1"></select>
        <label for="asn">ASN do vizinho</label>
        <input id="asn" name="asn" placeholder="AS64500" required inputmode="text">
        <label for="as_set">AS-SET <span class="hint">(opcional: vazio usa o do PeeringDB ou os route objects do ASN)</span></label>
        <input id="as_set" name="as_set" placeholder="AS-EXEMPLO">
        <button type="submit" id="lookup-btn" class="block">Buscar no IRR</button>
      </form>
      <div id="lookup-error" class="msg error hidden" role="alert"></div>
    </section>

    <section id="session-section" class="hidden">
      <div class="card-head"><span class="step-num" aria-hidden="true">2</span>
        <div><h2>Sessão</h2><p>Seu roteador, IPs e filtros</p></div></div>
      <form id="gen-form" autocomplete="off">
        <fieldset class="group">
          <legend class="group-title">Seu roteador</legend>
          <div class="row">
            <div>
              <label for="vendor">Fabricante</label>
              <select id="vendor" name="vendor"></select>
            </div>
            <div>
              <label for="local_asn">Seu ASN</label>
              <input id="local_asn" name="local_asn" placeholder="AS64496" required>
            </div>
          </div>
          <div id="profile-wrap" class="hidden">
            <label class="check"><input type="checkbox" id="use_profile" checked>
              <span><span id="profile-label">Usar perfil do roteador</span>
                <span class="hint">Reaproveita listas, communities e políticas que já existem na caixa</span></span></label>
          </div>
          <div id="own-wrap">
            <label for="own_prefixes">Seus blocos <span class="hint">(IPv4 e IPv6, um por linha)</span></label>
            <textarea id="own_prefixes" name="own_prefixes" placeholder="203.0.113.0/24&#10;2001:db8::/32"></textarea>
          </div>
        </fieldset>

        <fieldset class="group">
          <legend class="group-title">Vizinho</legend>
          <div class="row">
            <div>
              <label for="short_name">Nome curto</label>
              <input id="short_name" name="short_name" placeholder="CLIENTE" maxlength="24" pattern="[A-Za-z0-9][A-Za-z0-9_ -]*"
                     aria-describedby="short-hint">
            </div>
            <div>
              <label for="peer_name">Descrição</label>
              <input id="peer_name" name="peer_name" maxlength="60">
            </div>
          </div>
          <p class="field-hint" id="short-hint">Vira os nomes dos objetos: BGP-&lt;NOME&gt;-v4, EXPORT-&lt;NOME&gt;-V4.</p>
          <div id="community-wrap" class="hidden">
            <label for="community_id" id="community-label">Número da community do vizinho</label>
            <input id="community_id" name="community_id" type="number" min="1">
          </div>
          <div class="row">
            <div>
              <label for="neighbor_v4">IP IPv4 do vizinho</label>
              <input id="neighbor_v4" name="neighbor_v4" placeholder="198.51.100.1" inputmode="decimal">
            </div>
            <div>
              <label for="neighbor_v6">IP IPv6 do vizinho</label>
              <input id="neighbor_v6" name="neighbor_v6" placeholder="2001:db8::1">
            </div>
          </div>
          <p class="field-hint">Informe pelo menos um. Cada família vira uma sessão.</p>
          <label for="md5">Senha MD5 <span class="hint">(opcional; não fica salva)</span></label>
          <input id="md5" name="md5" type="password" autocomplete="new-password">
        </fieldset>

        <fieldset class="group">
          <legend class="group-title">Filtros e anúncio</legend>
          <div id="export-wrap">
            <label for="export_mode">O que anunciar para o cliente</label>
            <select id="export_mode" name="export_mode"></select>
          </div>
          <div class="row">
            <div>
              <label for="max_prefix_v4">Max-prefix IPv4</label>
              <input id="max_prefix_v4" name="max_prefix_v4" type="number" min="1">
            </div>
            <div>
              <label for="max_prefix_v6">Max-prefix IPv6</label>
              <input id="max_prefix_v6" name="max_prefix_v6" type="number" min="1">
            </div>
          </div>
          <p class="field-hint" id="mp-hint">A sessão cai se o vizinho passar do limite; alerta em 90%.</p>
          <label class="check"><input type="checkbox" id="rpki" name="rpki" checked>
            <span>Descartar rotas RPKI inválidas <span class="hint">Recomendado (RFC 6811, MANRS)</span></span></label>
          <div class="guard hidden" id="guard-wrap" role="note" aria-labelledby="guard-title">
            <p class="guard-title" id="guard-title">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"
                   stroke-linejoin="round" aria-hidden="true"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>
              Proteções do cliente <span class="hint">sempre aplicadas</span></p>
            <ul id="guard-list"></ul>
            <p class="guard-warn hidden" id="guard-warn"></p>
          </div>
          <label class="check hidden" id="blackhole-wrap"><input type="checkbox" id="blackhole" name="blackhole" checked>
            <span>Aceitar blackhole do cliente (community 65535:666)
              <span class="hint">RFC 7999: descarta na sua rede o IP atacado, só dentro dos blocos dele; não repassa (no-export)</span></span></label>
          <label class="check hidden" id="default-wrap"><input type="checkbox" id="accept_default" name="accept_default">
            <span>Aceitar rota default do upstream</span></label>
        </fieldset>

        <details class="advanced">
          <summary>Opções avançadas</summary>
          <div id="role-wrap">
            <label for="role_policies">Junos: políticas BGPVx-&lt;TIPO&gt;-IMPORT/FINAL</label>
            <select id="role_policies" name="role_policies">
              <option value="auto">Automático (upstream usa as existentes)</option>
              <option value="reuse">Usar as que já existem no roteador</option>
              <option value="create">Criar</option>
            </select>
          </div>
          <label for="name_prefix">Prefixo nos nomes <span class="hint">(opcional, ex.: LAB para testar)</span></label>
          <input id="name_prefix" name="name_prefix" maxlength="16" pattern="[A-Za-z][A-Za-z0-9_]*">
          <label class="check"><input type="checkbox" id="include_shared" name="include_shared" checked>
            <span>Incluir objetos compartilhados (bogons, seus blocos)
              <span class="hint">Desmarque se já aplicou em outra sessão neste roteador</span></span></label>
        </details>
        <button type="submit" id="gen-btn" class="block">Gerar configuração</button>
      </form>
      <div id="gen-error" class="msg error hidden" role="alert"></div>
    </section>
  </div>

  <div class="stack">
    <section id="summary" class="hidden" aria-live="polite">
      <h2>Dados encontrados</h2>
      <p class="peer-name" id="sum-name"></p>
      <p class="muted" id="sum-source"></p>
      <p class="muted hidden" id="sum-irr"></p>
      <div class="stats">
        <div class="stat"><b id="sum-asns">0</b><span>ASNs no cone</span></div>
        <div class="stat"><b id="sum-v4">0</b><span>prefixos IPv4 no IRR</span></div>
        <div class="stat"><b id="sum-v6">0</b><span>prefixos IPv6 no IRR</span></div>
        <div class="stat"><b id="sum-pdb">–</b><span>PeeringDB v4 / v6</span></div>
      </div>
      <div id="sum-warn" class="msg warn hidden"><ul class="warnings"></ul></div>
      <details id="sum-details"><summary>Ver ASNs e prefixos</summary><pre id="sum-lists"></pre></details>
    </section>

    <section id="result" class="hidden">
      <div class="config-head">
        <h2 id="result-title">Configuração</h2>
        <div><span id="copied" class="copied hidden">Copiado</span>
          <button type="button" class="secondary" id="copy-btn">Copiar</button>
          <button type="button" class="secondary" id="download-btn">Baixar</button></div>
      </div>
      <div id="gen-warn" class="msg warn hidden"><ul class="warnings"></ul></div>
      <pre class="config" id="config"></pre>
      <h2 style="margin-top:16px">Antes de aplicar</h2>
      <ol class="checklist" id="checklist"></ol>
      <h2 style="margin-top:16px">Como aplicar com rollback</h2>
      <ol class="checklist" id="apply-steps"></ol>
    </section>

    <section id="placeholder" class="empty-state">
      <div class="empty-icons" aria-hidden="true">
        <span><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg></span>
        <span><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="5" r="2.5"/><circle cx="5" cy="19" r="2.5"/><circle cx="19" cy="19" r="2.5"/><path d="M10.8 7.2 6.2 16.8M13.2 7.2l4.6 9.6M7.5 19h9"/></svg></span>
        <span><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M10 13l-2 2 2 2M14 13l2 2-2 2"/></svg></span>
      </div>
      <h2>Nenhum vizinho carregado</h2>
      <p>Escolha o tipo de sessão, informe o ASN e clique em <b>Buscar no IRR</b>. Aqui aparecem o AS-SET, os prefixos encontrados e depois a configuração pronta para revisar.</p>
      <span class="chip"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3 4 6v6c0 4.5 3.4 8.3 8 9 4.6-.7 8-4.5 8-9V6z"/><path d="m9 12 2 2 4-4"/></svg>Nada é aplicado no roteador</span>
    </section>
  </div>
</div>
</div>
</main>
</div>

<script>
(() => {
  const $ = (id) => document.getElementById(id);
  const STORE = "asn-toolkit-defaults";
  let meta = null, lookup = null;

  function fillSelect(el, options, value) {
    el.replaceChildren();
    for (const [key, label] of Object.entries(options)) {
      const opt = document.createElement("option");
      opt.value = key; opt.textContent = label;
      el.appendChild(opt);
    }
    if (value && options[value]) el.value = value;
  }
  function show(el, on) { el.classList.toggle("hidden", !on); }
  function setList(box, items) {
    const ul = box.querySelector("ul");
    ul.replaceChildren(...items.map((t) => { const li = document.createElement("li"); li.textContent = t; return li; }));
    show(box, items.length > 0);
  }
  function error(box, text) { box.textContent = text || ""; show(box, !!text); }
  async function api(path, body) {
    const res = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" },
                                          body: JSON.stringify(body) } : {});
    const data = await res.json().catch(() => ({ error: "Resposta inválida do servidor" }));
    if (!res.ok) throw new Error(data.error || ("HTTP " + res.status));
    return data;
  }
  function saved() { try { return JSON.parse(localStorage.getItem(STORE)) || {}; } catch { return {}; } }
  function remember() {
    localStorage.setItem(STORE, JSON.stringify({
      vendor: $("vendor").value, local_asn: $("local_asn").value, own_prefixes: $("own_prefixes").value,
      session_type: $("session_type").value, name_prefix: $("name_prefix").value,
    }));
  }
  function sessionType() { return $("session_type").value; }
  function suggestShortName(name) {
    // "PROCURADORIA GERAL ... - MPAM" -> MPAM; cliente ja conhecido no perfil tem prioridade.
    const up = name.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toUpperCase();
    const words = up.match(/[A-Z0-9]+/g) || [];
    const known = ((meta && meta.profile && meta.profile.customers) || []).find((c) => words.includes(c));
    if (known) return known;
    const tail = up.match(/\s[-–]\s*([A-Z0-9]{2,12})\s*$/);
    if (tail) return tail[1];
    return (words[0] || "").slice(0, 24);
  }

  const ICON = (d) => '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + d + "</svg>";
  const TYPE_INFO = {
    customer: ["Cliente de trânsito", "Recebe os prefixos do cliente",
               ICON('<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8"/>')],
    peer: ["Peering bilateral", "Troca de rotas próprias e de clientes",
           ICON('<path d="M7 7h11l-3-3M17 17H6l3 3"/>')],
    upstream: ["Upstream", "Operadora de trânsito: full table ou default",
               ICON('<path d="M17.5 19a4.5 4.5 0 0 0 0-9h-1.3A7 7 0 1 0 4 15.3"/><path d="M12 12v9M8 17l4 4 4-4"/>')],
    ixrs: ["IX / Route Server", "Sessão com o route server do PTT",
           ICON('<rect x="3" y="4" width="18" height="6" rx="1.5"/><rect x="3" y="14" width="18" height="6" rx="1.5"/><path d="M7 7h.01M7 17h.01"/>')],
  };
  function renderTypes() {  // cards no lugar do select; o select escondido continua guardando o valor
    $("type-grid").replaceChildren(...Object.entries(meta.session_types).map(([key, fallback]) => {
      const [title, desc, icon] = TYPE_INFO[key] || [fallback, "", ICON('<circle cx="12" cy="12" r="8"/>')];
      const card = document.createElement("label");
      card.className = "type-card";
      const input = document.createElement("input");
      input.type = "radio"; input.name = "session_type_card"; input.value = key;
      input.checked = sessionType() === key;
      input.addEventListener("change", () => {
        $("session_type").value = key;
        $("session_type").dispatchEvent(new Event("change"));
      });
      const ic = document.createElement("span"); ic.className = "icon"; ic.innerHTML = icon;  // SVG fixo, sem dado externo
      const text = document.createElement("span");
      const b = document.createElement("b"); b.textContent = title;
      const small = document.createElement("small"); small.textContent = desc;
      text.append(b, small);
      card.append(input, ic, text);
      return card;
    }));
  }
  const CHECK = ICON('<path d="M20 6 9 17l-5-5"/>');
  function setStep(n) {
    document.querySelectorAll("#stepper li").forEach((li) => {
      const step = Number(li.dataset.step);
      li.classList.toggle("done", step < n);
      li.classList.toggle("active", step === n);
      if (step === n) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
      li.querySelector(".dot").innerHTML = step < n ? CHECK : String(step);
    });
  }
  function syncVendorFields() {
    const junos = $("vendor").value === "junos";
    const useProfile = junos && meta && meta.profile && $("use_profile").checked;
    show($("profile-wrap"), junos && !!(meta && meta.profile));
    show($("role-wrap"), junos && !useProfile);
    show($("own-wrap"), !useProfile);  // com perfil, a lista dos seus blocos ja existe no roteador
    show($("community-wrap"), !!useProfile);
    if (meta && meta.profile) {
      const vlan = meta.profile.customer_id === "vlan" && sessionType() === "customer";
      const label = $("community-label");
      label.replaceChildren(vlan ? "VLAN do cliente " : "Número da community do vizinho ");
      const hint = document.createElement("span");
      hint.className = vlan ? "req" : "hint";
      hint.textContent = vlan ? "* obrigatório — vira a community " + meta.profile.customer_base + ":<VLAN>"
                              : "(opcional; vazio = automático)";
      label.append(hint);
      $("community_id").required = vlan && useProfile;
      $("community_id").max = vlan ? 4094 : "";
      $("community_id").placeholder = vlan ? "456" : "";
    }
    renderGuard();
  }
  function renderGuard() {
    const customer = sessionType() === "customer" && !!lookup && !!meta;
    show($("guard-wrap"), customer);
    if (!customer) return;
    const peer = String(lookup.asn || "").toUpperCase().replace(/^AS/, "");
    const cone = [...new Set([peer, ...(lookup.members || []).map((m) => String(m).toUpperCase().replace(/^AS/, ""))])]
      .filter((x) => /^\d+$/.test(x));
    const transit = (meta.transit_asns || []).map(String);
    const limit = meta.max_cone_asns || 20;
    const leaked = cone.filter((a) => transit.includes(a));
    const vendor = $("vendor").value;
    const li = (...parts) => {
      const item = document.createElement("li");
      for (const part of parts) item.append(part);
      return item;
    };
    const mono = (text) => { const s = document.createElement("span"); s.className = "asn-list"; s.textContent = text; return s; };
    const items = [];
    if (cone.length <= limit) {
      items.push(li("AS-path só com ASNs do cone (" + cone.length + "): ", mono(cone.join(" "))));
    } else {
      items.push(li("Cone com " + cone.length.toLocaleString("pt-BR") + " ASNs (limite " + limit
        + "): o AS-path só é conferido no primeiro AS"));
    }
    const first = vendor === "junos" ? "enforce-first-as no group"
      : vendor === "routeros" ? "conferido no filtro de entrada"
      : "checagem padrão do roteador";
    items.push(li("Primeiro AS do caminho tem que ser AS" + peer + " (" + first + ")"));
    if (!leaked.length) {
      items.push(li("Recusa rotas com operadoras grandes no caminho: ", mono(transit.join(" "))));
    }
    if ($("blackhole").checked) {
      items.push(li("Blackhole: rota com ", mono("65535:666"), " dentro dos blocos do cliente é descartada na sua rede e não é repassada"));
    }
    $("guard-list").replaceChildren(...items);
    const warn = $("guard-warn");
    warn.textContent = leaked.length
      ? "Operadora grande no cone (AS" + leaked.join(", AS") + "): o filtro de operadoras não vale para esta sessão."
      : "Cliente novo do seu cliente, fora do AS-SET, terá as rotas recusadas: peça para atualizar o AS-SET.";
    show(warn, true);
  }
  function syncTypeFields() {
    const t = sessionType();
    show($("export-wrap"), t === "customer");
    show($("default-wrap"), t === "upstream");
    show($("blackhole-wrap"), t === "customer");
    syncVendorFields();
    if (lookup && lookup.suggested_max_prefix) {
      const s = lookup.suggested_max_prefix[t];
      $("max_prefix_v4").value = s.ipv4; $("max_prefix_v6").value = s.ipv6;
      const irr = t === "customer" || t === "peer";
      $("mp-hint").textContent = (irr
        ? "Sugerido a partir de " + lookup.prefixes_v4.length + " IPv4 / " + lookup.prefixes_v6.length + " IPv6 no IRR, com folga. "
        : "Sugerido para " + (t === "upstream" ? "upstream" : "IX / route server") + ". ")
        + "A sessão cai se o vizinho passar do limite; alerta em 90%.";
    }
  }

  async function init() {
    meta = await api("/api/meta");
    const d = saved();
    fillSelect($("session_type"), meta.session_types, d.session_type);
    renderTypes();
    setStep(1);
    fillSelect($("vendor"), meta.vendors, d.vendor);
    fillSelect($("export_mode"), meta.export_modes, "full");
    const EXPORT_LABELS = { full: "Full table (tabela completa)", default: "Só a rota default",
                            partial: "Parcial: seus blocos + rotas de clientes" };
    for (const opt of $("export_mode").options) if (EXPORT_LABELS[opt.value]) opt.textContent = EXPORT_LABELS[opt.value];
    $("local_asn").value = d.local_asn || "";
    if (meta.version) $("version").textContent = "v" + meta.version;
    if (meta.profile) {
      $("brand-sub").textContent = meta.profile.name + " · AS" + meta.profile.local_asn;
      $("profile-label").textContent = "Usar perfil " + meta.profile.name + " (AS" + meta.profile.local_asn + ")";
      if (!$("local_asn").value) $("local_asn").value = meta.profile.local_asn;
    }
    $("own_prefixes").value = d.own_prefixes || "";
    if (typeof d.name_prefix === "string") $("name_prefix").value = d.name_prefix;
    syncTypeFields();
  }

  $("session_type").addEventListener("change", () => {
    syncTypeFields();
    if (lookup) {  // tipo muda se precisa de prefixos do IRR: refaz a busca
      const needs = (t) => t === "customer" || t === "peer";
      if (needs(sessionType()) && !lookup.prefixes_v4.length && !lookup.prefixes_v6.length && lookup.source.startsWith("nenhuma")) {
        $("lookup-form").requestSubmit();
      }
    }
  });

  $("lookup-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const btn = $("lookup-btn");
    btn.disabled = true; btn.textContent = "Buscando… (AS-SETs grandes levam até 1 min)";
    error($("lookup-error"), "");
    try {
      lookup = await api("/api/lookup", { asn: $("asn").value, as_set: $("as_set").value, session_type: sessionType() });
      renderSummary();
      setStep(2);
      show($("session-section"), true);
      show($("placeholder"), false);
      show($("result"), false);
      if (!$("peer_name").value || $("peer_name").dataset.auto === "1") {
        $("peer_name").value = (lookup.name || lookup.asn).replace(/[^A-Za-z0-9 ._-]/g, "").slice(0, 60);
        $("peer_name").dataset.auto = "1";
      }
      if (!$("short_name").value || $("short_name").dataset.auto === "1") {  // 1ª palavra do nome
        $("short_name").value = suggestShortName(lookup.name || "");
        $("short_name").dataset.auto = "1";
      }
      syncTypeFields();
    } catch (e) {
      error($("lookup-error"), e.message);
    } finally {
      btn.disabled = false; btn.textContent = "Buscar no IRR";
    }
  });
  $("peer_name").addEventListener("input", () => { $("peer_name").dataset.auto = "0"; });
  $("short_name").addEventListener("input", () => { $("short_name").dataset.auto = "0"; });
  $("vendor").addEventListener("change", syncVendorFields);
  $("blackhole").addEventListener("change", renderGuard);
  $("use_profile").addEventListener("change", syncVendorFields);

  function withSource(p) {
    const src = (lookup.prefix_sources || {})[p];
    if (!src) return p;
    const weak = (lookup.weak_prefixes || []).includes(p) ? "  (sem ROA)" : "";
    return p.padEnd(20) + " " + src.join(" ") + weak;
  }
  function renderSummary() {
    show($("summary"), true);
    $("sum-name").textContent = lookup.asn + (lookup.name ? " · " + lookup.name : "");
    $("sum-source").textContent = "Fonte: " + lookup.source;
    const counts = Object.entries(lookup.source_counts || {});
    $("sum-irr").textContent = counts.length
      ? "Bancos IRR: " + counts.map(([name, n]) => name + " " + n).join(" · ")
        + ((lookup.weak_prefixes || []).length ? " · " + lookup.weak_prefixes.length + " sem ROA fora de RIR/Registro.br" : "")
      : "";
    show($("sum-irr"), counts.length > 0);
    $("sum-asns").textContent = lookup.members.length.toLocaleString("pt-BR");
    $("sum-v4").textContent = lookup.prefixes_v4.length.toLocaleString("pt-BR");
    $("sum-v6").textContent = lookup.prefixes_v6.length.toLocaleString("pt-BR");
    const p = lookup.peeringdb || {};
    $("sum-pdb").textContent = (p.info_prefixes4 ?? "–") + " / " + (p.info_prefixes6 ?? "–");
    setList($("sum-warn"), lookup.warnings || []);
    const lists = ["ASNs (" + lookup.members.length + "):", lookup.members.join(" "), "",
                   "IPv4 (" + lookup.prefixes_v4.length + "):", ...lookup.prefixes_v4.map(withSource), "",
                   "IPv6 (" + lookup.prefixes_v6.length + "):", ...lookup.prefixes_v6.map(withSource)];
    $("sum-lists").textContent = lists.join("\n");
  }

  $("gen-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (!lookup) return;
    const btn = $("gen-btn");
    btn.disabled = true;
    error($("gen-error"), "");
    remember();
    const f = (id) => $(id).value.trim();
    try {
      const r = await api("/api/generate", {
        lookup, session_type: sessionType(), vendor: f("vendor"), local_asn: f("local_asn"),
        peer_name: f("peer_name"), neighbor_v4: f("neighbor_v4"), neighbor_v6: f("neighbor_v6"), md5: $("md5").value,
        export_mode: f("export_mode"), own_prefixes: f("own_prefixes"), max_prefix_v4: f("max_prefix_v4"),
        max_prefix_v6: f("max_prefix_v6"), rpki: $("rpki").checked, accept_default: $("accept_default").checked,
        name_prefix: f("name_prefix"), include_shared: $("include_shared").checked,
        short_name: f("short_name"), role_policies: f("role_policies"),
        use_profile: $("use_profile").checked, community_id: f("community_id"),
        blackhole: $("blackhole").checked,
      });
      $("result-title").textContent = r.session_name + " · " + r.vendor_name;
      $("config").textContent = r.config;
      setList($("gen-warn"), r.warnings || []);
      const items = (list) => (list || []).map((t) => { const li = document.createElement("li"); li.textContent = t; return li; });
      $("checklist").replaceChildren(...items(r.checklist));
      $("apply-steps").replaceChildren(...items(r.apply_steps));
      show($("result"), true);
      setStep(3);
      $("result").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (e) {
      error($("gen-error"), e.message);
    } finally {
      btn.disabled = false;
    }
  });

  $("copy-btn").addEventListener("click", async () => {
    const text = $("config").textContent;
    try { await navigator.clipboard.writeText(text); }
    catch {  // http sem localhost: clipboard API indisponivel
      const r = document.createRange(); r.selectNodeContents($("config"));
      const s = getSelection(); s.removeAllRanges(); s.addRange(r); document.execCommand("copy"); s.removeAllRanges();
    }
    show($("copied"), true); setTimeout(() => show($("copied"), false), 1800);
  });
  $("download-btn").addEventListener("click", () => {
    const blob = new Blob([$("config").textContent], { type: "text/plain" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = (lookup ? lookup.asn : "bgp") + "-" + $("vendor").value + ".txt";
    a.click(); URL.revokeObjectURL(a.href);
  });

  init().catch((e) => error($("lookup-error"), "Falha ao carregar: " + e.message));

  // ---- Visão geral: lê o snapshot do último check, não consulta a rede ----
  const FILTERS = [["all", "Todos"], ["ok", "OK"], ["warn", "Alerta"], ["crit", "Crítico"]];
  const GROUP = { ok: "ok", info: "warn", warning: "warn", critical: "crit", error: "crit" };
  const SEVERITY = { ok: ["OK", "ok"], info: ["info", "neutral"], warning: ["alerta", "warn"],
                     critical: ["crítico", "crit"], error: ["erro", "crit"] };
  const RPKI = { valid: ["válido", "ok"], not_found: ["sem ROA", "neutral"], unknown: ["desconhecido", "neutral"] };
  const IRR = { found: ["com objeto", "ok"], not_found: ["ausente", "warn"], skipped: ["não checado", "neutral"],
                unknown: ["desconhecido", "neutral"] };
  let overview = null, filter = "all", loaded = false;
  const nf = (n) => n.toLocaleString("pt-BR");

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = text;
    return e;
  }
  function badge(pair) { return el("span", "badge b-" + pair[1], pair[0]); }
  function rpkiBadge(s) { return badge(RPKI[s] || (s.startsWith("invalid") ? ["inválido", "crit"] : [s, "neutral"])); }
  function kpi(id, value, total, sub) {
    const v = $(id); v.replaceChildren(nf(value));
    if (total !== null) v.append(" ", el("small", null, "/ " + nf(total)));
    $(id + "-sub").replaceChildren(sub);
  }
  function ago(date) {
    const mins = Math.round((Date.now() - date.getTime()) / 60000);
    const rtf = new Intl.RelativeTimeFormat("pt-BR", { numeric: "auto" });
    if (Math.abs(mins) < 60) return rtf.format(-mins, "minute");
    if (Math.abs(mins) < 48 * 60) return rtf.format(-Math.round(mins / 60), "hour");
    return rtf.format(-Math.round(mins / 1440), "day");
  }

  async function loadOverview() {
    const btn = $("ov-reload");
    btn.disabled = true;
    error($("ov-error"), "");
    try {
      overview = await api("/api/overview");
      renderOverview();
    } catch (e) {
      error($("ov-error"), "Não foi possível ler o snapshot: " + e.message);
    } finally {
      btn.disabled = false;
    }
  }

  function renderOverview() {
    const o = overview;
    // Sem snapshot a Visão geral mostra só a consulta de ASN.
    for (const id of ["ov-body", "ov-report", "ov-reload", "ov-meta"]) show($(id), o.available);
    if (!o.available) {
      show($("ov-stale"), false);
      return;
    }
    const when = o.generated_at ? new Date(o.generated_at) : null;
    const valid = when && !isNaN(when);
    $("ov-meta").textContent = (valid ? "Último check " + ago(when) + " (" + when.toLocaleString("pt-BR") + ")" : "Último check")
      + (o.config ? " · " + o.config : "");
    const stale = valid && Date.now() - when.getTime() > 24 * 3600 * 1000;
    show($("ov-stale"), stale);
    if (stale) $("ov-stale").textContent = "Este check tem mais de 24 h. Rode o check-meus-blocos de novo (ou agende no cron) para ver o estado atual.";

    const rows = o.results, checked = rows.filter((r) => r.severity !== "error");
    const total = rows.length;
    const count = (f) => checked.filter(f).length;
    const sub = (cls, text) => badge([text, cls]);

    kpi("k-total", total, null, el("span", "muted", nf(o.ipv4) + " IPv4 · " + nf(o.ipv6) + " IPv6"
      + (total - checked.length ? " · " + nf(total - checked.length) + " com erro" : "")));
    const invalid = count((r) => r.rpki.startsWith("invalid"));
    kpi("k-rpki", count((r) => r.rpki === "valid"), total,
        invalid ? sub("crit", nf(invalid) + (invalid > 1 ? " inválidos" : " inválido")) : sub("ok", "nenhum inválido"));
    const irrChecked = count((r) => r.irr !== "skipped");
    const irrMissing = count((r) => r.irr === "not_found");
    kpi("k-irr", count((r) => r.irr === "found"), total,
        !irrChecked ? sub("neutral", "não checado (--no-irr)")
        : irrMissing ? sub("warn", nf(irrMissing) + " sem objeto") : sub("ok", "todos com objeto"));
    const upAlerts = count((r) => r.upstream_alert);
    kpi("k-up", o.upstreams.length, null,
        upAlerts ? sub("warn", nf(upAlerts) + (upAlerts > 1 ? " prefixos" : " prefixo") + " com alerta")
                 : sub("ok", "sem alertas de upstream"));
    renderFilter();
    renderRows();
  }

  function renderFilter() {
    const counts = { all: overview.results.length, ok: 0, warn: 0, crit: 0 };
    for (const r of overview.results) counts[GROUP[r.severity] || "warn"]++;
    $("ov-filter").replaceChildren(...FILTERS.map(([key, label]) => {
      const b = el("button", null, label);
      b.type = "button";
      b.setAttribute("aria-pressed", String(filter === key));
      b.append(el("span", null, nf(counts[key])));
      b.addEventListener("click", () => { filter = key; renderFilter(); renderRows(); });
      return b;
    }));
  }

  function renderRows() {
    const rows = overview.results.filter((r) => filter === "all" || (GROUP[r.severity] || "warn") === filter);
    if (!rows.length) {
      const td = el("td", "no-rows", "Nenhum prefixo neste filtro.");
      td.colSpan = 6;
      const tr = el("tr"); tr.append(td);
      $("ov-rows").replaceChildren(tr);
      return;
    }
    $("ov-rows").replaceChildren(...rows.map((r) => {
      const tr = el("tr");
      const p = el("td"); p.append(el("span", "mono", r.prefix));
      if (r.name) p.append(el("span", "sub", r.name));
      tr.append(p);
      if (r.severity === "error") {
        const err = el("td"); err.colSpan = 4; err.append(el("span", "muted", "Não foi possível checar este prefixo."));
        const st = el("td"); st.append(badge(SEVERITY.error), el("span", "sub", r.error));
        tr.append(err, st);
        return tr;
      }
      const origin = el("td"); origin.append(el("span", "mono", r.origin || "–"));
      const seen = r.origins.filter((a) => a !== r.origin);
      if (seen.length) origin.append(el("span", "sub", "visto: " + seen.join(", ")));
      const rpki = el("td"); rpki.append(rpkiBadge(r.rpki));
      const irr = el("td"); irr.append(badge(IRR[r.irr] || [r.irr, "neutral"]));
      const up = el("td");
      const top = r.upstreams.slice(0, 3).map(([asn, n]) => asn + " (" + n + ")").join(", ");
      up.append(el("span", "mono", top || "–"));
      if (r.upstreams.length > 3) up.append(el("span", "sub", "+" + (r.upstreams.length - 3) + " outros"));
      const st = el("td"); st.append(badge(SEVERITY[r.severity] || [r.severity, "neutral"]));
      if (r.alerts.length) st.append(el("span", "sub", r.alerts.join("; ")));
      tr.append(origin, rpki, irr, up, st);
      return tr;
    }));
  }

  $("ov-reload").addEventListener("click", loadOverview);

  $("src-btn").addEventListener("click", async () => {
    const btn = $("src-btn");
    btn.disabled = true; btn.textContent = "Testando…";
    try {
      const r = await api("/api/doctor", {});
      $("src-hint").textContent = "Testado às " + new Date().toLocaleTimeString("pt-BR") + ".";
      $("src-list").replaceChildren(...r.checks.map((c) => {
        const li = el("li");
        li.append(el("span", null, c.name), badge(c.ok ? ["OK", "ok"] : ["falha", "crit"]), el("span", "time", c.time));
        if (!c.ok && c.detail) li.append(el("span", "detail", c.detail));
        return li;
      }));
    } catch (e) {
      $("src-hint").textContent = "Falha ao testar: " + e.message;
    } finally {
      btn.disabled = false; btn.textContent = "Testar fontes";
    }
  });

  // ---- Consulta de ASN: página do AS (IRR, RIPEstat, PeeringDB, RDAP) ----
  const ROW_LIMIT = 500;
  let asnInfo = null, asnPanel = "overview", detailToken = 0;
  const speed = (m) => m >= 1000 ? (m / 1000).toLocaleString("pt-BR") + "G" : m + "M";
  const pct = (v) => v.toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + "%";
  const fam = (p, v) => p.includes(":") === (v === 6);
  const REL = { provider: ["operadora", "accent"], customer: ["cliente", "ok"], uncertain: ["indefinido", "neutral"] };

  function visBucket(v) {
    if (v === undefined) return "pending";
    if (v === null) return "";
    const t = asnInfo.thresholds;
    return v >= t.global ? "global" : v >= t.low ? "partial" : "low";
  }
  function detailPending() { return asnInfo && asnInfo.detail_state === "loading"; }
  function asnLink(asn) {
    const b = el("button", "link", asn); b.type = "button"; b.title = "Consultar " + asn;
    b.addEventListener("click", () => consultAsn(asn));
    return b;
  }
  function visCell(r) {
    if (r.visibility === undefined) return el("span", "pending", detailPending() ? "carregando…" : "–");
    if (r.visibility === null) return el("span", "pending", "sem dado");
    const box = el("span", "vis"), bar = el("span", "vis-bar"), fill = el("i");
    const b = visBucket(r.visibility);
    fill.className = b === "global" ? "f-ok" : b === "partial" ? "f-warn" : "f-crit";
    fill.style.width = Math.max(2, r.visibility) + "%";
    bar.append(fill);
    box.append(bar, pct(r.visibility));
    return box;
  }
  const RPKI_BADGE = { valid: ["válido", "ok"], invalid: ["inválido", "crit"], unknown: ["sem ROA", "neutral"], "": ["–", "neutral"] };
  const prefixList = (list) => list.map((p) => ({ prefix: p }));
  const prefixCells = (r) => [el("span", "mono", r.prefix)];

  const PANELS = {
    neighbours: { title: "Vizinhos BGP", desc: "Vistos nos coletores do RIS (RIPEstat). Operadora fica entre o AS e o coletor; cliente fica atrás dele.",
      head: ["ASN", "Nome", "Relação", "IPv4", "IPv6"], rows: (d) => d.neighbours, filter: null },
    provider: { title: "Operadoras (upstreams)", desc: "Vizinhos vistos acima deste AS no caminho.",
      head: ["ASN", "Nome", "Relação", "IPv4", "IPv6"], rows: (d) => d.neighbours, filter: "provider" },
    customer: { title: "Clientes (downstreams)", desc: "Vizinhos vistos abaixo deste AS no caminho.",
      head: ["ASN", "Nome", "Relação", "IPv4", "IPv6"], rows: (d) => d.neighbours, filter: "customer" },
    uncertain: { title: "Relação indefinida", desc: "Vistos dos dois lados: peering ou relação que o RIS não consegue separar.",
      head: ["ASN", "Nome", "Relação", "IPv4", "IPv6"], rows: (d) => d.neighbours, filter: "uncertain" },
    prefixes: { title: "Prefixos anunciados", desc: "Anunciados nas últimas 2 semanas (RIPEstat). Visibilidade = pares full table do RIS que veem o prefixo.",
      head: ["Prefixo", "Visibilidade", "RPKI", "Route object", "No IRR"], rows: (d) => d.prefix_rows,
      key: (r) => r.prefix, cells: (r) => [el("span", "mono", r.prefix), visCell(r), badge(RPKI_BADGE[r.rpki] || RPKI_BADGE[""]),
        badge(r.route_object ? ["com objeto", "ok"] : ["sem objeto", "warn"]),
        badge(r.in_irr ? ["sim", "ok"] : ["não", "warn"])],
      empty: "Nenhum prefixo anunciado nas últimas 2 semanas (RIPEstat)." },
    routes: { title: "Route objects", desc: "route/route6 no IRR com este ASN como origem.",
      head: ["Prefixo", "Fontes", "RPKI", "Anúncio"], rows: (d) => d.route_objects,
      key: (r) => r.prefix + " " + (r.sources || []).join(" "), cells: (r) => [el("span", "mono", r.prefix),
        el("span", "mono", (r.sources || []).join(" ") || "–"),
        badge(r.rpki === "valid" ? ["com ROA", "ok"] : r.weak ? ["sem ROA", "warn"] : [r.rpki ? "sem ROA" : "–", "neutral"]),
        badge(r.announced ? ["anunciado", "ok"] : ["não anunciado", "neutral"])],
      empty: "Nenhum route/route6 com este ASN como origem no IRR." },
    assets: { title: "AS-SETs", desc: "AS-SETs do ASN no IRR e o declarado no PeeringDB.",
      head: ["AS-SET", "Fonte", "ASNs", "PeeringDB"], rows: (d) => d.as_set_rows || d.as_sets.map((name) => ({ name })),
      key: (r) => r.name, cells: (r) => [el("span", "mono", r.name), el("span", "mono", (r.sources || []).join(" ") || "–"),
        el("span", null, r.members_total != null ? nf(r.members_total) : "–"),
        badge(r.peeringdb ? ["declarado", "ok"] : ["não", "neutral"])],
      empty: "Nenhum AS-SET no IRR nem no PeeringDB." },
    cone: { title: "Cone dos AS-SETs", desc: "Prefixos registrados no IRR para todos os ASNs dos AS-SETs.",
      head: ["Prefixo"], rows: (d) => prefixList(d.cone), key: (r) => r.prefix, cells: prefixCells,
      empty: (d) => d.too_large ? "AS-SET de operadora (" + nf(d.members_total) + " ASNs): o cone não é expandido."
                                : d.as_sets.length ? "Os AS-SETs não têm prefixos no IRR." : "Sem AS-SET." },
    members: { title: "ASNs dos AS-SETs", desc: "Clique no ASN para consultá-lo.",
      head: ["ASN", "AS-SETs"], rows: (d) => d.member_rows || d.members.map((a) => ({ asn: a, sets: [] })),
      key: (r) => r.asn + " " + (r.sets || []).join(" "),
      cells: (r) => [asnLink(r.asn), el("span", "mono", (r.sets || []).join(" ") || "–")], empty: "Sem AS-SET." },
    ixs: { title: "IXs", desc: "Pontos de troca de tráfego cadastrados no PeeringDB.",
      head: ["IX", "IPv4", "IPv6", "Porta", "Route server"], rows: (d) => d.ixs,
      key: (r) => r.name + " " + r.ipv4 + " " + r.ipv6,
      cells: (r) => [el("span", null, r.name), el("span", "mono", r.ipv4 || "–"), el("span", "mono", r.ipv6 || "–"),
        el("span", "mono", r.speed ? speed(r.speed) : "–"), badge(r.rs_peer ? ["sim", "ok"] : ["não", "neutral"])],
      empty: "Sem IXs no PeeringDB." },
    facilities: { title: "Facilidades", desc: "Data centers cadastrados no PeeringDB.",
      head: ["Facilidade", "Cidade", "País"], rows: (d) => d.facilities || [],
      key: (r) => r.name + " " + r.city, cells: (r) => [el("span", null, r.name), el("span", null, r.city || "–"),
        el("span", null, r.country || "–")], empty: "Sem facilidades no PeeringDB." },
    security: { title: "Segurança", desc: "O que dá para ver com dados públicos. Sequestro e vazamento de rota exigem coletores próprios e não aparecem aqui.",
      head: ["Verificação", "Prefixos", "Situação"], rows: (d) => SECURITY.map((s) => ({ ...s, list: s.list(d) })),
      key: (r) => r.label, cells: (r) => {
        const b = el("button", "link", r.label); b.type = "button"; b.style.fontFamily = "inherit";
        b.addEventListener("click", () => selectPanel(r.key));
        const pending = r.key === "low_vis" && detailPending();
        return [b, el("span", null, pending ? "…" : nf(r.list.length)),
          badge(pending ? ["carregando", "neutral"] : r.list.length ? [r.bad, r.level] : ["ok", "ok"])];
      } },
    registry: { title: "Registro", desc: "RDAP (registro do ASN) e PeeringDB.", head: ["Campo", "Valor"],
      rows: (d) => registryRows(d), key: (r) => r[0] + " " + r[1],
      cells: (r) => [el("span", "muted", r[0]), el("span", r[2] ? "mono" : null, r[1])], empty: "Sem dados de registro." },
  };
  const SECURITY = [
    { key: "bogons", nav: "Bogons", label: "Prefixos bogon anunciados", bad: "anunciando bogon", level: "crit",
      desc: "Faixas reservadas que nunca deveriam estar na Internet.", list: (d) => d.prefix_rows.filter((r) => r.bogon).map((r) => r.prefix) },
    { key: "rpki_invalid", nav: "RPKI inválido", label: "RPKI inválido", bad: "inválido", level: "crit",
      desc: "A ROA não autoriza este ASN ou o tamanho do prefixo: quem filtra RPKI descarta.",
      list: (d) => d.prefix_rows.filter((r) => r.rpki === "invalid").map((r) => r.prefix) },
    { key: "no_irr", nav: "Sem objeto no IRR", label: "Anunciados sem objeto no IRR", bad: "sem objeto", level: "warn",
      desc: "Operadora que filtra pelo IRR descarta.", list: (d) => d.prefix_rows.filter((r) => !r.in_irr).map((r) => r.prefix) },
    { key: "low_vis", nav: "Baixa visibilidade", label: "Baixa visibilidade", bad: "pouco visto", level: "warn",
      desc: "Vistos por menos de 10% dos pares full table do RIS.",
      list: (d) => d.prefix_rows.filter((r) => visBucket(r.visibility) === "low").map((r) => r.prefix) },
    { key: "weak_irr", nav: "IRR sem ROA", label: "IRR sem ROA (RADB/TC)", bad: "fonte fraca", level: "warn",
      desc: "Prefixos do cone só em bancos que não conferem o dono e sem ROA.", list: (d) => d.weak_irr || [] },
  ];
  for (const s of SECURITY) {
    PANELS[s.key] = { title: s.label, desc: s.desc, head: ["Prefixo"], rows: (d) => prefixList(s.list(d)),
                      key: (r) => r.prefix, cells: prefixCells, empty: "Nenhum prefixo." };
  }
  for (const k of ["neighbours", "provider", "customer", "uncertain"]) {
    Object.assign(PANELS[k], {
      key: (r) => r.asn + " " + (r.name || ""),
      cells: (r) => [asnLink(r.asn), el("span", null, r.name || (detailPending() ? "carregando…" : "–")),
        badge(REL[r.type] || REL.uncertain),
        el("span", "mono", r.v4 ? nf(r.v4) + " pares" : "–"), el("span", "mono", r.v6 ? nf(r.v6) + " pares" : "–")],
      empty: "Nenhum vizinho visto no RIS.",
    });
    const base = PANELS[k].rows, filter = PANELS[k].filter;
    PANELS[k].rows = (d) => filter ? base(d).filter((n) => n.type === filter) : base(d);
  }

  function registryRows(d) {
    const r = d.rdap || {}, p = d.peeringdb || {}, rs = d.routing || {};
    return [
      ["Titular", r.owner || "", false], ["Nome (RDAP)", r.name || "", false], ["Handle", r.handle || "", true],
      ["País", r.country || "", false], ["Registrado em", r.registered || "", false], ["Alterado em", r.changed || "", false],
      ["Visto no BGP desde", rs.first_seen || "", false],
      ["Tipo (PeeringDB)", p.info_type || "", false], ["Política de peering", p.policy_general || "", false],
      ["Prefixos declarados v4 / v6", p.info_prefixes4 != null ? (p.info_prefixes4 ?? "–") + " / " + (p.info_prefixes6 ?? "–") : "", false],
      ["Site", p.website || "", false],
    ].filter((x) => x[1] !== "");
  }

  function summary(d, v) {
    const rows = d.prefix_rows.filter((r) => fam(r.prefix, v));
    const seen = d.neighbours.filter((n) => n["v" + v] > 0);
    const n = (f) => rows.filter(f).length;
    return {
      providers: seen.filter((x) => x.type === "provider").length,
      customers: seen.filter((x) => x.type === "customer").length,
      uncertain: seen.filter((x) => x.type === "uncertain").length,
      prefixes: rows.length,
      vis: { global: n((r) => visBucket(r.visibility) === "global"), partial: n((r) => visBucket(r.visibility) === "partial"),
             low: n((r) => visBucket(r.visibility) === "low"),
             none: n((r) => ["pending", ""].includes(visBucket(r.visibility))) },
      rpki: { valid: n((r) => r.rpki === "valid"), invalid: n((r) => r.rpki === "invalid"),
              unknown: n((r) => r.rpki === "unknown"), none: n((r) => !r.rpki) },
      ro: { with: n((r) => r.route_object), without: n((r) => !r.route_object) },
    };
  }

  function meter(label, side, parts) {
    const box = el("div", "meter"), head = el("div", "meter-label", label);
    if (side) head.append(el("span", null, side));
    const bar = el("div", "seg"), legend = el("div", "legend");
    for (const [count, cls, text] of parts) {
      if (count > 0) { const s = el("span", cls); s.style.flexGrow = String(count); bar.append(s); }
      if (count > 0 || cls !== "f-neutral") {
        const item = el("span"), dot = el("i", cls);
        item.append(dot, nf(count) + " " + text);
        legend.append(item);
      }
    }
    box.append(head, bar, legend);
    return box;
  }

  function connItem(label, sub, value, edge, panel) {
    const b = el("button", "conn-item"); b.type = "button";
    b.style.setProperty("--edge", edge);
    const text = el("span", null, label); text.append(el("small", null, sub));
    b.append(text, el("b", null, nf(value)));
    b.addEventListener("click", () => selectPanel(panel));
    return b;
  }

  function renderAsOverview() {
    const d = asnInfo, rs = d.routing || {}, out = [];
    const t = d.thresholds;
    for (const v of [4, 6]) {
      const s = summary(d, v);
      out.push(el("h3", "conn-title", "Conectividade IPv" + v));
      const grid = el("div", "conn-grid"), col = el("div", "conn-col"), card = el("div", "conn-card");
      col.append(connItem("Operadoras", "upstreams vistos no RIS", s.providers, "var(--accent)", "provider"),
                 connItem("Clientes", "downstreams vistos no RIS", s.customers, "var(--ok)", "customer"),
                 connItem("Indefinidos", "peering ou relação incerta", s.uncertain, "var(--line-strong)", "uncertain"));
      const head = el("div", "head", "Prefixos"); head.append(el("b", null, nf(s.prefixes)));
      card.append(head);
      card.append(meter("Visibilidade", rs["visibility_v" + v] != null ? "AS visto por " + pct(rs["visibility_v" + v]) + " do RIS" : "", [
        [s.vis.global, "f-ok", "global (≥" + t.global + "%)"], [s.vis.partial, "f-warn", "parcial"],
        [s.vis.low, "f-crit", "baixa (<" + t.low + "%)"], [s.vis.none, "f-neutral", detailPending() ? "carregando" : "sem dado"]]));
      card.append(meter("RPKI ROA", "", [[s.rpki.valid, "f-ok", "válido"], [s.rpki.invalid, "f-crit", "inválido"],
        [s.rpki.unknown, "f-neutral", "sem ROA"], [s.rpki.none, "f-neutral", "sem dado"]]));
      card.append(meter("Route object", "", [[s.ro.with, "f-ok", "com objeto"], [s.ro.without, "f-warn", "sem objeto"]]));
      const space = v === 4 ? rs.ips_v4 : rs.s48_v6;
      if (space != null) {
        const kv = el("div", "kv", v === 4 ? "Endereços IPv4" : "Blocos /48");
        kv.append(el("b", null, space >= 10000 ? (space / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + " mil" : nf(space)));
        card.append(kv);
      }
      grid.append(col, card);
      out.push(grid);
    }
    out.push(el("p", "note", "Fontes: RIPEstat (anúncios, vizinhos e visibilidade nos coletores RIS), IRR da NTT (route objects, AS-SETs e ROAs), "
      + "PeeringDB e RDAP. A relação operadora/cliente é a que o RIS infere pelos caminhos."));
    $("as-overview").replaceChildren(...out);
  }

  function navItems(d) {
    const s4 = summary(d, 4), s6 = summary(d, 6);
    const kind = (t) => d.neighbours.filter((n) => n.type === t).length;
    const issues = (k) => SECURITY.find((s) => s.key === k);
    const secCount = (k) => issues(k).list(d).length;
    const level = (k) => secCount(k) ? issues(k).level : "";
    const totalIssues = SECURITY.reduce((a, s) => a + s.list(d).length, 0);
    return [
      ["overview", "Visão geral"],
      ["group", "Conectividade"],
      ["neighbours", "Vizinhos BGP", d.neighbours.length],
      ["provider", "Operadoras", kind("provider"), "sub"],
      ["customer", "Clientes", kind("customer"), "sub"],
      ["uncertain", "Indefinidos", kind("uncertain"), "sub"],
      ["prefixes", "Prefixos", s4.prefixes + s6.prefixes],
      ["group", "IRR"],
      ["routes", "Route objects", d.own_v4 + d.own_v6],
      ["assets", "AS-SETs", (d.as_set_rows || d.as_sets).length],
      ["cone", "Cone", d.too_large ? "—" : d.cone_v4 + d.cone_v6, "sub"],
      ["members", "ASNs", d.members_total, "sub"],
      ["group", "Presença"],
      ["ixs", "IXs", d.ixs.length],
      ["facilities", "Facilidades", (d.facilities || []).length],
      ["group", "Segurança"],
      ["security", "Verificações", totalIssues, "", totalIssues ? "warn" : ""],
      ...SECURITY.map((s) => [s.key, s.nav,
                              s.key === "low_vis" && detailPending() ? "…" : secCount(s.key), "sub", level(s.key)]),
      ["group", "Registro"],
      ["registry", "RDAP e PeeringDB"],
    ];
  }

  function renderNav() {
    $("as-nav").replaceChildren(...navItems(asnInfo).map(([key, label, count, sub, lvl]) => {
      const li = el("li");
      if (key === "group") { li.className = "group"; li.textContent = label; return li; }
      const b = el("button", sub || null); b.type = "button";
      b.append(el("span", null, label));
      if (count !== undefined) b.append(el("span", "count" + (lvl ? " " + lvl : ""), typeof count === "number" ? nf(count) : count));
      if (key === asnPanel) b.setAttribute("aria-current", "true");
      b.addEventListener("click", () => selectPanel(key));
      li.append(b);
      return li;
    }));
  }

  function selectPanel(key) {
    if (asnPanel !== key) $("ai-filter").value = "";
    asnPanel = key;
    renderPanel();
  }

  function renderPanel() {
    renderNav();
    const overview = asnPanel === "overview";
    show($("as-overview"), overview);
    show($("as-table"), !overview);
    if (overview) { renderAsOverview(); return; }
    const t = PANELS[asnPanel];
    $("ai-panel-title").textContent = t.title;
    $("ai-panel-desc").textContent = t.desc || "";
    const all = t.rows(asnInfo);
    const q = $("ai-filter").value.trim().toLowerCase();
    const rows = q ? all.filter((r) => t.key(r).toLowerCase().includes(q)) : all;
    $("ai-thead").replaceChildren(...t.head.map((h) => { const th = el("th", null, h); th.scope = "col"; return th; }));
    if (!rows.length) {
      const msg = q ? "Nada encontrado para o filtro." : (typeof t.empty === "function" ? t.empty(asnInfo) : t.empty);
      const td = el("td", "no-rows", msg); td.colSpan = t.head.length;
      const tr = el("tr"); tr.append(td);
      $("ai-rows").replaceChildren(tr);
    } else {
      $("ai-rows").replaceChildren(...rows.slice(0, ROW_LIMIT).map((r) => {
        const tr = el("tr");
        for (const c of t.cells(r)) { const td = el("td"); td.append(c); tr.append(td); }
        return tr;
      }));
    }
    const notes = [];
    if (rows.length > ROW_LIMIT) notes.push("Mostrando " + nf(ROW_LIMIT) + " de " + nf(rows.length) + ". Use o filtro.");
    if (asnPanel === "cone" && asnInfo.cone_v4 + asnInfo.cone_v6 > all.length)
      notes.push("Lista limitada a " + nf(asnInfo.max_list) + " itens de " + nf(asnInfo.cone_v4 + asnInfo.cone_v6) + ".");
    if (asnPanel === "prefixes" && all.length > asnInfo.detail_limit)
      notes.push("RPKI e visibilidade só dos primeiros " + nf(asnInfo.detail_limit) + " prefixos.");
    $("ai-foot").textContent = notes.join(" ");
    show($("ai-foot"), notes.length > 0);
  }

  async function consultAsn(value) {
    $("asn-q").value = value;
    const btn = $("asn-btn");
    btn.disabled = true; btn.textContent = "Consultando…";
    error($("asn-error"), "");
    try {
      asnInfo = await api("/api/asn", { asn: value });
      asnInfo.detail_state = "loading";
      asnPanel = "overview"; $("ai-filter").value = "";
      renderAsn();
      $("asn-result").scrollIntoView({ behavior: "smooth", block: "start" });
      loadDetail(asnInfo);
    } catch (e) {
      error($("asn-error"), e.message);
    } finally {
      btn.disabled = false; btn.textContent = "Consultar";
    }
  }

  // Segunda etapa: visibilidade por prefixo e nomes dos vizinhos (muitas consultas ao RIPEstat).
  async function loadDetail(d) {
    const token = ++detailToken;
    try {
      const x = await api("/api/asn/detail", { asn: d.asn,
        prefixes: d.prefix_rows.slice(0, d.detail_limit).map((r) => r.prefix),
        asns: d.neighbours.slice(0, 60).map((n) => n.asn) });
      if (token !== detailToken || asnInfo !== d) return;  // outra consulta começou
      for (const r of d.prefix_rows) if (r.prefix in x.visibility) r.visibility = x.visibility[r.prefix];
      for (const n of d.neighbours) n.name = x.names[n.asn] || "";
      d.detail_state = "done";
      if (x.failed.visibility) d.warnings.push("RIPEstat: sem visibilidade para " + x.failed.visibility + " prefixo(s)");
    } catch (e) {
      if (token !== detailToken || asnInfo !== d) return;
      d.detail_state = "error";
      d.warnings.push("Visibilidade e nomes indisponíveis: " + e.message);
    }
    setList($("ai-warn"), d.warnings || []);
    renderPanel();
  }

  function renderAsn() {
    const d = asnInfo, r = d.rdap || {}, p = d.peeringdb || {};
    show($("asn-result"), true);
    $("ai-title").textContent = d.asn + (d.name ? " · " + d.name : "");
    $("ai-sub").textContent = [r.owner, r.country, r.registered && "registrado em " + r.registered,
                               d.routing && d.routing.first_seen && "no BGP desde " + d.routing.first_seen]
                              .filter(Boolean).join(" · ") || "Sem dados de registro (RDAP)";
    const tags = [];
    for (const s of d.as_set_rows || d.as_sets.map((name) => ({ name }))) {
      const extra = [s.sources && s.sources.length ? s.sources.join("/") : "",
                     s.members_total != null ? nf(s.members_total) + (s.members_total === 1 ? " ASN" : " ASNs") : "",
                     s.peeringdb ? "PeeringDB" : ""].filter(Boolean).join(" · ");
      const tag = el("span", "tag mono", s.name + (extra ? " · " + extra : ""));
      tag.title = s.peeringdb ? "AS-SET declarado no PeeringDB" : "AS-SET encontrado no IRR";
      tags.push(tag);
    }
    if (p.info_type) tags.push(el("span", "tag", p.info_type));
    if (p.policy_general) tags.push(el("span", "tag", "Política: " + p.policy_general));
    if (p.website && /^https?:\/\//i.test(p.website)) {
      const a = el("a", "tag", "Site"); a.href = p.website; a.target = "_blank"; a.rel = "noopener noreferrer";
      tags.push(a);
    }
    $("ai-tags").replaceChildren(...tags);
    setList($("ai-warn"), d.warnings || []);
    renderPanel();
  }

  $("asn-form").addEventListener("submit", (ev) => { ev.preventDefault(); consultAsn($("asn-q").value.trim()); });
  $("ai-filter").addEventListener("input", renderPanel);
  $("ai-close").addEventListener("click", () => { show($("asn-result"), false); asnInfo = null; detailToken++; });

  // ---- Navegação por hash: #/ (visão geral) e #/gerador ----
  const VIEWS = { "": ["overview", "Visão geral"], "gerador": ["generator", "Gerador BGP"] };
  function route() {
    const key = location.hash.replace(/^#\/?/, "");
    const [view, title] = VIEWS[key] || VIEWS[""];
    show($("view-overview"), view === "overview");
    show($("view-generator"), view === "generator");
    document.querySelectorAll(".nav-link").forEach((a) => {
      if (a.dataset.view === view) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
    document.title = title + " · ASN Toolkit";
    if (view === "overview" && !loaded) { loaded = true; loadOverview(); }
  }
  window.addEventListener("hashchange", route);
  route();
})();
</script>
</body>
</html>
"""
