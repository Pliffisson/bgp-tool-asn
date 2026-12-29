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
<title>ASN Toolkit · ENW</title>
<meta name="theme-color" content="#1b2636">
<link rel="icon" type="image/png" sizes="32x32" href="data:image/png;base64,__ENW_FAVICON__">
<style>
  :root {
    /* Paleta da ENW (enw.com.br, assets/css/site.css): navy #1b2636/#26354a, laranja #ff8a00. */
    --bg: #f3f6fb; --panel: #ffffff; --card2: #f2f6fb; --ink: #1b2636; --muted: #4a5568; --tx3: #64748b;
    --line: #e4eaf2; --line-strong: #cbd5e1; --hv: rgba(27, 38, 54, .04); --grid: rgba(27, 38, 54, .07);
    --accent: #ff8a00; --accent-ink: #1b2636; --accent-text: #b85a00; --accent-soft: #fff1e0; --cyan: #febe73;
    --warn-bg: #fff6e0; --warn-ink: #7a5300; --warn-fill: #d99a00;
    --err-bg: #fdecec; --err-ink: #c62828; --ok: #1a8a3e; --ok-bg: #e3f4e8; --good: #1a8a3e; --bad: #c62828;
    --code-bg: #1b2636; --code-ink: #e4eaf2;
    --side-bg: #1b2636; --side-ink: #ffffff; --side-muted: #a9b6c8; --side-hv: rgba(255, 255, 255, .07);
    --side-line: #26354a;
    --shadow: 0 1px 2px rgba(27, 38, 54, .04), 0 8px 24px -12px rgba(27, 38, 54, .14);
    --radius: 12px; --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --bg: #111925; --panel: #1b2636; --card2: #212e41; --ink: #f3f6fb; --muted: #b4c0d0; --tx3: #8392a8;
      --line: #2a3950; --line-strong: #3a4b64; --hv: rgba(255, 255, 255, .04); --grid: rgba(255, 255, 255, .07);
      --accent: #ff8a00; --accent-ink: #1b2636; --accent-text: #ffa53d; --accent-soft: #3a2a17;
      --side-bg: #0d141e; --side-line: #1f2b3d;
      --warn-bg: #33270f; --warn-ink: #f3d28b; --warn-fill: #e0b040;
      --err-bg: #3a1a1d; --err-ink: #ff9b9b; --ok: #4ade80; --ok-bg: #12301f; --good: #4ade80; --bad: #ff7b7b;
      --code-bg: #0d141e; --code-ink: #e4eaf2;
      --shadow: 0 1px 0 rgba(255, 255, 255, .03) inset, 0 10px 30px -12px rgba(0, 0, 0, .6);
    }
  }
  * { box-sizing: border-box; }
  body { margin: 0; font: 15px/1.5 Inter, Poppins, ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
         background: var(--bg); color: var(--ink); }
  .app { display: grid; grid-template-columns: 232px minmax(0, 1fr); min-height: 100vh; }
  .sidebar { position: sticky; top: 0; height: 100vh; display: flex; flex-direction: column; gap: 18px;
             padding: 18px 12px; background: var(--side-bg); color: var(--side-ink);
             border-right: 1px solid var(--side-line); }
  .brand { display: flex; flex-direction: column; align-items: flex-start; gap: 10px; padding: 2px 8px 14px;
           border-bottom: 1px solid var(--side-line); }
  .brand-logo { display: block; width: 112px; height: auto; }
  .brand-text b { display: block; font-size: 14px; line-height: 1.3; color: var(--side-ink); }
  .brand-text span { display: block; color: var(--side-muted); font-size: 12px; line-height: 1.3; }
  .nav-group { display: flex; flex-direction: column; gap: 2px; }
  .nav-label { margin: 0 0 4px; padding: 0 10px; font-size: 11px; font-weight: 650; letter-spacing: .06em;
               text-transform: uppercase; color: var(--side-muted); }
  .nav-link { display: flex; align-items: center; gap: 10px; padding: 7px 10px; border-radius: 6px;
              color: var(--side-muted); text-decoration: none; font-size: 14px; white-space: nowrap; }
  .nav-link svg { flex: none; width: 16px; height: 16px; }
  .nav-link:hover { background: var(--side-hv); color: var(--side-ink); }
  .nav-link[aria-current="page"] { background: color-mix(in srgb, var(--accent) 16%, transparent); color: var(--side-ink);
                                   font-weight: 600; box-shadow: inset 3px 0 0 var(--accent); }
  .nav-link[aria-current="page"] svg { color: var(--accent); }
  .nav-link:focus-visible, a.btn:focus-visible, button:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
  .side-foot { margin-top: auto; padding: 0 10px; color: var(--side-muted); font-size: 12px; }
  .page { padding: 28px 32px; max-width: 1440px; width: 100%; }
  .page-head { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap;
               margin-bottom: 20px; }
  .page-head h1 { margin: 0; font-size: 22px; font-weight: 650; letter-spacing: -.01em; }
  .page-head p { margin: 2px 0 0; color: var(--muted); font-size: 13px; }
  .actions { display: flex; gap: 8px; flex-wrap: wrap; }
  .gen-grid { display: grid; grid-template-columns: minmax(340px, 440px) minmax(0, 1fr); gap: 20px; align-items: stretch; }
  .gen-grid > section { min-width: 0; }
  .g-side { grid-column: 2; grid-row: 1; }
  .g-wide { grid-column: 1 / -1; }
  .session-cols { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0 28px; }
  .session-cols > .group { margin-top: 10px; padding-top: 0; border-top: 0; }
  @media (max-width: 1200px) {
    .session-cols { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .session-cols > .group:last-child { grid-column: 1 / -1; }
  }
  @media (max-width: 900px) {
    .app { grid-template-columns: 1fr; }
    .sidebar { position: static; height: auto; flex-direction: row; align-items: center; gap: 4px;
               overflow-x: auto; padding: 10px 12px; border-right: 0; border-bottom: 1px solid var(--side-line); }
    .brand { flex-direction: row; align-items: center; margin-right: 8px; padding: 2px 6px; border-bottom: 0; }
    .brand-logo { width: 80px; } .brand-text span, .nav-label, .side-foot { display: none; }
    .nav-group { flex-direction: row; }
    .page { padding: 16px; }
    .gen-grid { grid-template-columns: 1fr; }
    .g-side { grid-column: auto; grid-row: auto; }
    .session-cols { grid-template-columns: 1fr; }
    .session-cols > .group:not(:first-child) { margin-top: 18px; padding-top: 4px; border-top: 1px solid var(--line); }
  }
  section { background: var(--panel); border: 1px solid var(--line); border-radius: 16px; padding: 20px;
            box-shadow: var(--shadow); }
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
  .guard-title svg { width: 16px; height: 16px; color: var(--accent-text); flex: none; }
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
  #gen-btn { display: block; width: auto; min-width: 240px; margin-left: auto; }
  @media (max-width: 900px) { #gen-btn { width: 100%; } }
  button.secondary, a.btn { background: transparent; color: var(--accent-text); border: 1px solid var(--line); margin-top: 0; }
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
  details summary { cursor: pointer; font-size: 13px; color: var(--accent-text); }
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
  .no-rows { color: var(--muted); padding: 20px 18px; text-align: center; }
  .card-head { display: flex; align-items: center; gap: 12px; margin-bottom: 4px; }
  .card-head h2 { margin: 0; }
  .card-head p { margin: 1px 0 0; color: var(--muted); font-size: 13px; }
  .step-num { flex: none; display: grid; place-items: center; width: 28px; height: 28px; border-radius: 50%;
              background: var(--accent-soft); color: var(--accent-text); font-size: 13px; font-weight: 700; }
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
  .stepper li.done .dot { border-color: var(--accent); background: var(--accent-soft); color: var(--accent-text); }
  .stepper .label b { display: block; font-size: 13px; font-weight: 600; color: var(--muted); }
  .stepper li.active .label b, .stepper li.done .label b { color: var(--ink); }
  .stepper .label span { display: block; font-size: 12px; color: var(--muted); }
  .type-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  .vendor-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  .vendor-card { align-items: center; }
  .vendor-card .logo { flex: none; display: grid; place-items: center; width: 64px; height: 40px; border-radius: 8px;
                       background: var(--card2); }
  .vendor-card .logo svg { width: 26px; height: 26px; }
  .vendor-card .logo.wide svg { width: 54px; height: auto; }
  .vendor-card:has(input:checked) .logo { background: var(--panel); box-shadow: 0 0 0 1px var(--accent); }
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
  .empty-icons span:nth-child(2) { position: relative; z-index: 1; color: var(--accent-text); }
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
  a.tag { color: var(--accent-text); }
  .tag.mono { font-family: var(--mono); font-weight: 500; }
  .tabs-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap;
               margin: 18px 0 12px; }
  .tabs-head input { width: 220px; padding: 7px 10px; font-family: var(--mono); font-size: 13px; }
  .segmented { flex-wrap: wrap; }
  button.link { margin: 0; padding: 0; background: none; color: var(--accent-text); font: inherit; font-family: var(--mono);
                font-size: 13px; font-weight: 500; }
  button.link:hover { text-decoration: underline; filter: none; }
  .table-foot { margin: 0; padding: 10px 20px 14px; color: var(--muted); font-size: 12px; }
  .stats .stat.warn b { color: var(--warn-ink); }
  .f-ok { background: var(--ok); } .f-warn { background: var(--warn-fill); } .f-crit { background: var(--err-ink); }
  .f-neutral { background: var(--line-strong); } .f-accent { background: var(--accent); }
  .vis { display: inline-flex; align-items: center; gap: 8px; font-variant-numeric: tabular-nums; }
  .vis-bar { width: 64px; height: 6px; border-radius: 999px; overflow: hidden; background: var(--bg);
             box-shadow: inset 0 0 0 1px var(--line); }
  .vis-bar i { display: block; height: 100%; }
  .pending { color: var(--muted); font-size: 12px; }
  .note { margin: 0 0 18px; padding: 10px 12px; border-radius: 8px; background: var(--bg); color: var(--muted);
          font-size: 12.5px; }
  .b-accent { background: var(--accent-soft); color: var(--accent-text); }
  /* ---- Visão geral (painel do ASN) ---- */
  @keyframes d-in { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: none; } }
  @keyframes d-grow { from { transform: scaleX(0); } to { transform: scaleX(1); } }
  @keyframes d-ping { 0% { transform: scale(1); opacity: .7; } 100% { transform: scale(2.6); opacity: 0; } }
  @keyframes d-draw { from { stroke-dashoffset: 1; } to { stroke-dashoffset: 0; } }
  @media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation-duration: 1ms !important; transition-duration: 1ms !important; } }
  .dash-top { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin-bottom: 18px; }
  .avatar { flex: none; display: grid; place-items: center; width: 44px; height: 44px; border-radius: 50%;
            color: #fff; font-size: 17px; font-weight: 650;
            background: conic-gradient(from 200deg, var(--accent), var(--cyan), var(--accent));
            box-shadow: 0 0 0 2px var(--panel), 0 0 0 3.5px var(--accent-soft); }
  .dash-id { margin-right: auto; min-width: 0; line-height: 1.3; }
  .dash-name { display: flex; align-items: center; gap: 8px; min-width: 0; }
  .dash-name h1 { margin: 0; overflow: hidden; font-size: 18px; font-weight: 650; letter-spacing: -.01em;
                  text-overflow: ellipsis; white-space: nowrap; }
  .pill { flex: none; padding: 1px 8px; border-radius: 999px; background: var(--accent-soft); color: var(--accent-text);
          font: 650 11px var(--mono); }
  .dash-sub { color: var(--tx3); font-size: 12.5px; }
  .dash-tools { display: flex; align-items: center; gap: 8px; }
  .range { display: inline-flex; padding: 2px; border: 1px solid var(--line); border-radius: 10px; background: var(--card2); }
  .range button { margin: 0; height: 28px; padding: 0 12px; border-radius: 8px; background: transparent; color: var(--tx3);
                  font: 500 11.5px var(--mono); }
  .range button:hover:not(:disabled) { color: var(--ink); filter: none; }
  .range button[aria-pressed="true"] { background: var(--panel); color: var(--ink);
                                       box-shadow: 0 1px 2px rgba(0, 0, 0, .12), 0 0 0 1px var(--line); }
  .range.sm button { height: 24px; padding: 0 9px; font-size: 11px; }
  .range button span { margin-left: 5px; opacity: .7; }
  .icon-btn { display: grid; place-items: center; width: 34px; height: 34px; margin: 0; padding: 0; border: 1px solid var(--line);
              border-radius: 10px; background: var(--panel); color: var(--muted); }
  .icon-btn svg { width: 15px; height: 15px; }
  .icon-btn:disabled svg { animation: spin 1s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
  .d-grid { display: grid; gap: 16px; }
  .d-kpis { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 12px; }
  @media (max-width: 1100px) { .d-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); } .d-kpi.wide { grid-column: span 2; } }
  .d-kpi { position: relative; display: block; min-width: 0; margin: 0; padding: 16px; overflow: hidden;
           border: 1px solid var(--line); border-radius: 14px; background: var(--panel); color: var(--ink);
           font-size: 14px; font-weight: 400; text-align: left; box-shadow: var(--shadow);
           transition: transform .15s, border-color .15s, box-shadow .15s; animation: d-in .4s cubic-bezier(.2, .8, .2, 1) both; }
  button.d-kpi:hover:not(:disabled) { transform: translateY(-1px); filter: none; }
  button.d-kpi:disabled { cursor: default; opacity: 1; }
  .d-kpi[aria-pressed="true"] { border-color: color-mix(in srgb, var(--accent) 55%, transparent);
                                box-shadow: 0 0 0 3px var(--accent-soft), var(--shadow); }
  .d-kpi .lbl { display: flex; justify-content: space-between; align-items: center; color: var(--muted);
                font-size: 12px; font-weight: 500; }
  .d-kpi .dot { width: 6px; height: 6px; border-radius: 50%; background: var(--accent); }
  .d-kpi .val { position: relative; display: block; margin-top: 4px; font-size: 26px; font-weight: 650;
                letter-spacing: -.03em; line-height: 1.2; font-variant-numeric: tabular-nums; }
  .d-kpi .spark { position: absolute; right: 0; bottom: 0; opacity: .7; pointer-events: none; transition: opacity .15s; }
  .d-kpi:hover .spark { opacity: 1; }
  @media (max-width: 640px) { .d-kpi .spark { display: none; } }
  .delta { position: relative; display: flex; align-items: center; gap: 4px; margin-top: 4px; color: var(--muted);
           font-size: 11.5px; font-weight: 550; }
  .delta svg { flex: none; }
  .delta i { color: var(--tx3); font-style: normal; font-weight: 400; }
  .delta.good { color: var(--good); } .delta.warn { color: var(--warn-ink); }
  .ring-row { display: flex; justify-content: space-between; align-items: flex-end; gap: 8px; }
  .panel { min-width: 0; overflow: hidden; border: 1px solid var(--line); border-radius: 16px; background: var(--panel);
           box-shadow: var(--shadow); }
  .panel-head { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; padding: 16px 20px 8px; }
  .panel-head .t { margin-right: auto; min-width: 0; }
  .panel-head h2 { margin: 0; font-size: 13px; font-weight: 650; }
  .panel-head p { margin: 0; color: var(--tx3); font-size: 11.5px; }
  .panel-pad { padding: 0 20px 20px; }
  .d-row2 { display: grid; grid-template-columns: minmax(0, 1fr) 320px; gap: 16px; align-items: stretch; }
  .d-row3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; align-items: stretch; }
  @media (max-width: 1200px) { .d-row2 { grid-template-columns: 1fr; } }
  @media (max-width: 1100px) { .d-row3 { grid-template-columns: 1fr; } }
  label.sw { display: flex; align-items: center; gap: 8px; margin: 0; color: var(--muted); font-size: 12px; font-weight: 500;
             cursor: pointer; }
  .switch { position: relative; flex: none; width: 30px; height: 18px; margin: 0; padding: 0; border-radius: 999px;
            background: var(--line-strong); }
  .switch[aria-checked="true"] { background: var(--accent); }
  .switch::after { content: ""; position: absolute; top: 2px; left: 2px; width: 14px; height: 14px; border-radius: 50%;
                   background: #fff; box-shadow: 0 1px 2px rgba(0, 0, 0, .25); transition: left .15s; }
  .switch[aria-checked="true"]::after { left: 14px; }
  .switch:disabled { opacity: .4; cursor: not-allowed; }
  .chart { position: relative; min-height: 268px; padding: 0 4px 8px; }
  .chart svg { display: block; touch-action: none; user-select: none; }
  .chart .tick { fill: var(--tx3); font-size: 10.5px; font-variant-numeric: tabular-nums; }
  .chart .draw { animation: d-draw .9s cubic-bezier(.3, .7, .2, 1) both; }
  .chart .fade { animation: d-in .5s both; }
  .chart .pingc { transform-box: fill-box; transform-origin: center; animation: d-ping 1.6s cubic-bezier(0, 0, .2, 1) infinite; }
  .tip { position: absolute; top: 12px; width: 200px; padding: 10px; border: 1px solid var(--line-strong); border-radius: 10px;
         background: var(--panel); font-size: 12px; box-shadow: 0 12px 30px -10px rgba(0, 0, 0, .35); pointer-events: none; }
  .tip .when { color: var(--tx3); font-size: 11px; }
  .tip .r { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-top: 3px; }
  .tip .r b { font-family: var(--mono); font-variant-numeric: tabular-nums; }
  .tip .r.prev { color: var(--muted); }
  .tip .r span { display: inline-flex; align-items: center; gap: 6px; }
  .tip .ev { display: flex; align-items: center; gap: 6px; margin-top: 6px; padding-top: 6px; border-top: 1px solid var(--line);
             font-size: 11px; }
  .sw-dot { flex: none; width: 8px; height: 8px; border-radius: 50%; background: var(--accent); }
  .sw-line { flex: none; width: 8px; height: 2px; background: var(--tx3); }
  .ping { position: relative; flex: none; width: 8px; height: 8px; }
  .ping::before, .ping::after { content: ""; position: absolute; inset: 0; border-radius: 50%; background: var(--c, var(--tx3)); }
  .ping.on::before { animation: d-ping 1.6s cubic-bezier(0, 0, .2, 1) infinite; }
  .live-pill { display: flex; align-items: center; gap: 8px; padding: 4px 10px; border: 1px solid var(--line);
               border-radius: 999px; font-size: 12px; }
  .live-pill b { font-family: var(--mono); font-variant-numeric: tabular-nums; }
  .live-pill span:last-child { color: var(--tx3); }
  .feed { list-style: none; margin: 0; padding: 0 12px 4px; }
  .feed li { display: flex; align-items: center; gap: 12px; padding: 8px; border-radius: 10px; animation: d-in .35s both; }
  .feed .ic { flex: none; display: grid; place-items: center; width: 28px; height: 28px; border-radius: 8px;
              background: var(--hv); }
  .feed .main { flex: 1; min-width: 0; line-height: 1.3; }
  .feed .main b { display: block; font-size: 12.5px; font-weight: 550; }
  .feed .main span { display: block; overflow: hidden; color: var(--tx3); font-size: 11.5px; text-overflow: ellipsis;
                     white-space: nowrap; }
  .feed .st { flex: none; font: 600 11px var(--mono); }
  .feed .st.ok { color: var(--good); } .feed .st.bad { color: var(--bad); }
  .feed-empty { padding: 8px 20px 4px; color: var(--tx3); font-size: 12.5px; }
  .feed-foot { padding: 8px 20px 18px; }
  .feed-foot button { width: 100%; margin: 0; }
  .funnel { display: flex; flex-direction: column; gap: 12px; padding: 4px 20px 20px; }
  .fn-l { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; margin-bottom: 6px; font-size: 12px; }
  .fn-l span { color: var(--muted); }
  .fn-l b { font-family: var(--mono); font-variant-numeric: tabular-nums; white-space: nowrap; }
  .fn-l small { margin-left: 8px; color: var(--tx3); font-size: 10.5px; font-weight: 500; }
  .fn-bar { height: 22px; overflow: hidden; border-radius: 6px; background: var(--hv); }
  .fn-bar i { display: block; height: 100%; border-radius: 6px; transform-origin: 0 50%;
              animation: d-grow .7s cubic-bezier(.2, .8, .2, 1) both; }
  .donut-wrap { display: flex; align-items: center; gap: 16px; padding: 4px 20px 20px; }
  .donut { position: relative; flex: none; width: 120px; height: 120px; }
  .donut circle { transition: stroke-width .15s, opacity .15s; }
  .donut-c { position: absolute; inset: 0; display: grid; place-items: center; text-align: center; line-height: 1.2;
             pointer-events: none; }
  .donut-c b { display: block; font: 650 15px var(--mono); }
  .donut-c span { display: block; max-width: 74px; overflow: hidden; color: var(--tx3); font-size: 10px; text-overflow: ellipsis;
                  white-space: nowrap; }
  .legend2 { display: flex; flex: 1; flex-direction: column; gap: 4px; min-width: 0; }
  .legend2 button { display: flex; align-items: center; gap: 8px; width: 100%; margin: 0; padding: 2px 4px; border-radius: 6px;
                    background: transparent; color: var(--ink); font-size: 12px; font-weight: 400; text-align: left; }
  .legend2 button:hover:not(:disabled), .legend2 button.on { background: var(--hv); filter: none; }
  .legend2 button:disabled { cursor: default; opacity: 1; }
  .legend2 .sq { flex: none; width: 8px; height: 8px; border-radius: 3px; }
  .legend2 .nm { flex: 1; min-width: 0; overflow: hidden; color: var(--muted); text-overflow: ellipsis; white-space: nowrap; }
  .legend2 .ty { flex: none; color: var(--tx3); font-size: 10.5px; }
  .legend2 .pc { flex: none; font-family: var(--mono); font-variant-numeric: tabular-nums; }
  .heat { padding: 4px 20px 20px; }
  .heat-grid { display: flex; gap: 3px; }
  .heat-col { display: flex; flex: 1; flex-direction: column; gap: 3px; }
  .heat-col i { display: block; width: 100%; aspect-ratio: 1; border-radius: 3px; background: var(--hv); transition: transform .12s; }
  .heat-col i.none { background: transparent; }
  .heat-col i:hover:not(.none) { transform: scale(1.25); }
  .heat-foot { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-top: 12px;
               color: var(--tx3); font-size: 11.5px; }
  .heat-foot b { color: var(--ink); font-family: var(--mono); }
  .heat-scale { display: flex; align-items: center; gap: 4px; }
  .heat-scale i { width: 10px; height: 10px; border-radius: 2px; }
  .mini3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin-top: 16px; }
  .mini { min-width: 0; padding: 10px; border: 1px solid var(--line); border-radius: 10px; background: var(--card2); }
  .mini .k { color: var(--tx3); font-size: 10px; letter-spacing: .06em; text-transform: uppercase; }
  .mini .v { margin-top: 2px; overflow: hidden; font: 650 14px var(--mono); text-overflow: ellipsis; white-space: nowrap; }
  .mini .s { overflow: hidden; color: var(--tx3); font-size: 10.5px; text-overflow: ellipsis; white-space: nowrap; }
  .d-scroll { overflow-x: auto; }
  .d-table { min-width: 560px; font-size: 12.5px; }
  .d-table th { padding: 8px; border-bottom: 0; color: var(--tx3); font-size: 11px; font-weight: 500; letter-spacing: .06em;
                text-transform: uppercase; }
  .d-table th button { display: inline-flex; gap: 4px; margin: 0; padding: 0; background: none; color: inherit; font: inherit;
                       letter-spacing: inherit; text-transform: inherit; }
  .d-table th button:hover { color: var(--ink); filter: none; }
  .d-table th button.on { color: var(--ink); }
  .d-table td { padding: 10px 8px; vertical-align: middle; }
  .d-table th:first-child, .d-table td:first-child { padding-left: 20px; }
  .d-table th:last-child, .d-table td:last-child { padding-right: 20px; }
  .d-table tbody tr { transition: background-color .15s; }
  .d-table tbody tr:hover { background: var(--hv); }
  .d-table .srcs { color: var(--tx3); font-size: 11px; }
  .prof { position: relative; overflow: hidden; padding: 20px; border: 1px solid var(--line); border-radius: 16px;
          background: linear-gradient(160deg, color-mix(in srgb, var(--accent) 20%, var(--panel)), var(--panel) 60%);
          box-shadow: var(--shadow); }
  .prof::before { content: ""; position: absolute; top: -40px; right: -40px; width: 160px; height: 160px; border-radius: 50%;
                  background: radial-gradient(closest-side, color-mix(in srgb, var(--accent) 35%, transparent), transparent);
                  pointer-events: none; }
  .prof > * { position: relative; }
  .prof-head { display: flex; justify-content: space-between; align-items: center; font-size: 13px; font-weight: 650; }
  .prof .badge2 { padding: 2px 8px; border-radius: 999px; background: var(--hv); color: var(--muted); font-size: 10.5px; font-weight: 650; }
  .prof .badge2.on { background: var(--ok-bg); color: var(--good); }
  .prof .big { margin-top: 12px; font-size: 30px; font-weight: 650; letter-spacing: -.03em; line-height: 1.15; }
  .prof .k { margin-top: 14px; color: var(--tx3); font-size: 10.5px; letter-spacing: .06em; text-transform: uppercase; }
  .prof .chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
  .prof .chips span { padding: 2px 8px; border-radius: 999px; background: var(--panel); box-shadow: inset 0 0 0 1px var(--line);
                      font: 500 11.5px var(--mono); }
  .prof p { margin: 8px 0 0; color: var(--muted); font-size: 12.5px; }
  .prof .go { width: 100%; height: 40px; margin-top: 16px; padding: 0; border-radius: 10px; }
  .prof .more { display: block; margin-top: 10px; color: var(--accent-text); font-size: 12.5px; font-weight: 600; text-align: center;
                text-decoration: none; }
  .prof .more:hover { text-decoration: underline; }
  .net { list-style: none; margin: 6px 0 0; padding: 0; }
  .net li { display: flex; align-items: center; gap: 10px; padding: 8px 0; border-top: 1px solid var(--line); font-size: 12px; }
  .net li:first-child { border-top: 0; }
  .net .nm { flex: 1; min-width: 0; overflow: hidden; color: var(--muted); text-overflow: ellipsis; white-space: nowrap; }
  .net b { flex: none; font-family: var(--mono); font-weight: 600; }
  .loading { display: flex; align-items: center; gap: 14px; padding: 22px; }
  .loading b { display: block; font-size: 14px; }
  .loading p { margin: 2px 0 0; color: var(--muted); font-size: 13px; }
  .loading .ping { --c: var(--accent); }
  .skel { position: relative; overflow: hidden; border-radius: 14px; background: var(--hv); }
  .ov-audit .table-wrap { margin: 0; }
  .ov-audit .msg { margin: 0 20px 12px; }
  a.btn.sm { padding: 5px 12px; font-size: 12.5px; }
  .dash-tools { flex-wrap: wrap; justify-content: flex-end; }
  .dash-search { display: flex; align-items: center; gap: 6px; height: 34px; padding: 0 3px 0 10px; border: 1px solid var(--line);
                 border-radius: 10px; background: var(--panel); transition: border-color .15s, box-shadow .15s; }
  .dash-search:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent) 22%, transparent); }
  .dash-search svg { flex: none; width: 15px; height: 15px; color: var(--tx3); }
  .dash-search input { width: 210px; padding: 0; border: 0; background: transparent; font-family: var(--mono); font-size: 13px; box-shadow: none; }
  .dash-search input:focus { box-shadow: none; }
  .dash-search button { height: 28px; margin: 0; padding: 0 12px; border-radius: 8px; font-size: 12.5px; }
  #d-home { height: 34px; margin: 0; padding: 0 12px; border-radius: 10px; font-size: 12.5px; }
  @media (max-width: 640px) { .dash-search { flex: 1; } .dash-search input { width: 100%; } }
  .tabbar { display: flex; gap: 2px; margin: 0 20px; overflow-x: auto; border-bottom: 1px solid var(--line); scrollbar-width: thin; }
  .tabbar button { position: relative; display: inline-flex; align-items: center; gap: 6px; flex: none; margin: 0; padding: 8px 10px;
                   border-radius: 0; background: transparent; color: var(--muted); font-size: 12.5px; font-weight: 550; white-space: nowrap; }
  .tabbar button:hover:not(:disabled) { color: var(--ink); filter: none; }
  .tabbar button[aria-selected="true"] { color: var(--ink); }
  .tabbar button[aria-selected="true"]::after { content: ""; position: absolute; right: 6px; bottom: -1px; left: 6px; height: 2px;
                                                border-radius: 2px; background: var(--accent); }
  .tabbar .count { padding: 0 6px; border-radius: 999px; background: var(--hv); color: var(--tx3); font: 500 10.5px var(--mono); }
  .tabbar .count.warn { background: var(--warn-bg); color: var(--warn-ink); }
  .tabbar .count.crit { background: var(--err-bg); color: var(--err-ink); }
  .tab-tools { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; padding: 12px 20px 8px; }
  .tab-tools p { flex: 1; min-width: 200px; margin: 0; color: var(--tx3); font-size: 11.5px; }
  .tab-tools input { width: 180px; height: 28px; padding: 0 10px; font-family: var(--mono); font-size: 12px; }
  .tab-body { flex: 1 1 0; min-height: 320px; overflow: auto; border-top: 1px solid var(--line); }
  .tab-body thead th { position: sticky; top: 0; z-index: 1; background: var(--panel); box-shadow: inset 0 -1px 0 var(--line); }
  .tab-body td { border-top: 1px solid var(--line); }
  #d-detail .table-foot { margin: 0; padding: 8px 20px 12px; border-top: 1px solid var(--line); }
  .d-flex { display: flex; flex-direction: column; }
  .d-flex .chart { flex: 1; }
  .d-flex .chart svg { position: absolute; top: 0; left: 4px; }
  .prof .rows { margin: 10px 0 0; }
  .prof .rows div { display: flex; justify-content: space-between; gap: 10px; padding: 6px 0; border-top: 1px solid var(--line); font-size: 12px; }
  .prof .rows div:first-child { border-top: 0; }
  .prof .rows span { color: var(--tx3); }
  .prof .rows b { min-width: 0; overflow: hidden; font-weight: 550; text-align: right; text-overflow: ellipsis; white-space: nowrap; }
</style>
</head>
<body>
<div class="app">
<aside class="sidebar">
  <div class="brand">
    <img class="brand-logo" src="data:image/png;base64,__ENW_LOGO__" alt="ENW" width="384" height="105">
    <div class="brand-text"><b>ASN Toolkit</b><span id="brand-sub">Sem perfil do roteador</span></div>
  </div>
  <nav class="nav-group" aria-label="Painel">
    <p class="nav-label">Painel</p>
    <a class="nav-link" href="#/" data-view="overview">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
      Consultar ASN</a>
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
  <div class="dash-top">
    <span class="avatar" id="d-avatar" aria-hidden="true">·</span>
    <div class="dash-id">
      <div class="dash-name"><h1 id="d-name">Consultar ASN</h1><span class="pill hidden" id="d-asn"></span></div>
      <div class="dash-sub" id="d-sub">Carregando…</div>
    </div>
    <div class="dash-tools">
      <form id="asn-form" class="dash-search" autocomplete="off" role="search">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
        <input id="asn-q" placeholder="Consultar ASN, ex: AS64500" aria-label="ASN para consultar" required>
        <button type="submit" id="asn-btn">Consultar</button>
      </form>
      <button type="button" class="secondary hidden" id="d-home" title="Voltar para o AS do perfil">Meu AS</button>
      <div class="range" role="group" aria-label="Período" id="d-range"></div>
      <button type="button" class="icon-btn" id="d-reload" title="Buscar de novo (ignora o cache de 10 min)" aria-label="Buscar de novo"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a9 9 0 1 1-2.6-6.4"/><path d="M21 4v5h-5"/></svg></button>
    </div>
  </div>
  <div class="tags hidden" id="ai-tags" style="margin:-8px 0 16px"></div>
  <div id="d-error" class="msg error hidden" role="alert"></div>
  <form id="d-form" class="panel hidden" autocomplete="off">
    <div class="panel-head"><div class="t"><h2>Qual ASN acompanhar?</h2>
      <p>Sem perfil do roteador (--profile) o painel não sabe qual é o seu AS. Fica guardado neste navegador.</p></div></div>
    <div class="panel-pad"><div class="search-row" style="margin-top:0">
      <input id="d-asn-q" placeholder="AS64500" aria-label="ASN do painel" required>
      <button type="submit">Abrir painel</button></div></div>
  </form>
  <div id="d-loading" class="panel loading hidden" role="status">
    <span class="ping on" aria-hidden="true"></span>
    <div><b id="d-loading-title">Montando o painel…</b><p>RIPEstat (12 meses de atividade e contagem de prefixos), IRR, PeeringDB e RDAP. Leva uns 10 s na primeira vez; depois fica 10 min em cache.</p></div>
  </div>
  <div id="d-warn" class="msg warn hidden" style="margin:0 0 16px"><ul class="warnings"></ul></div>

  <div class="d-grid hidden" id="d-body">
    <div class="d-kpis" id="d-kpis"></div>

    <div class="d-row2">
      <div class="panel d-flex">
        <div class="panel-head">
          <div class="t"><h2 id="d-chart-title"></h2><p id="d-chart-sub"></p></div>
          <label class="sw"><button type="button" class="switch" role="switch" aria-checked="true" id="d-compare"></button>Período anterior</label>
        </div>
        <div class="chart" id="d-chart"></div>
      </div>
      <div class="panel" aria-live="polite">
        <div class="panel-head">
          <div class="t"><h2>Fontes externas</h2><p id="src-hint">Teste ao vivo das fontes que o painel usa</p></div>
          <span class="live-pill"><span class="ping" id="src-ping" aria-hidden="true"></span><b id="src-count">–</b><span>no ar</span></span>
        </div>
        <ul class="feed" id="src-list"></ul>
        <div class="feed-foot"><button type="button" class="secondary" id="src-btn">Testar fontes</button></div>
      </div>
    </div>

    <div class="d-row3">
      <div class="panel">
        <div class="panel-head"><div class="t"><h2>Cobertura dos prefixos</h2><p>Do anúncio à visibilidade global</p></div></div>
        <div class="funnel" id="d-funnel"></div>
      </div>
      <div class="panel">
        <div class="panel-head"><div class="t"><h2>Vizinhos BGP</h2><p>Peso de cada vizinho no RIS · clique para abrir o AS</p></div></div>
        <div id="d-donut"></div>
      </div>
      <div class="panel">
        <div class="panel-head"><div class="t"><h2>Atividade BGP</h2><p>Anúncios vistos pelo RIS por dia · 26 semanas</p></div></div>
        <div class="heat" id="d-heat"></div>
      </div>
    </div>

    <div class="d-row2">
      <div class="panel d-flex" id="d-detail">
        <div class="panel-head"><div class="t"><h2>Detalhes do AS</h2><p>RIS, IRR, PeeringDB e RDAP · clique num ASN para consultá-lo</p></div></div>
        <div class="tabbar" role="tablist" aria-label="Seções do AS" id="as-nav"></div>
        <div class="tab-tools">
          <p id="ai-panel-desc"></p>
          <div class="range sm hidden" role="group" aria-label="Filtro da seção" id="ai-subtabs"></div>
          <input id="ai-filter" type="search" placeholder="Filtrar" aria-label="Filtrar a lista">
        </div>
        <div class="tab-body" role="tabpanel" aria-labelledby="ai-tab-on">
          <table class="d-table"><thead><tr id="ai-thead"></tr></thead><tbody id="ai-rows"></tbody></table>
        </div>
        <p class="table-foot hidden" id="ai-foot"></p>
      </div>
      <div class="prof" id="d-profile"></div>
    </div>
  </div>

  <div id="ov-error" class="msg error hidden" role="alert"></div>
  <div class="panel ov-audit hidden" id="ov-body" style="margin-top:16px">
    <div class="panel-head">
      <div class="t"><h2>Auditoria dos meus blocos</h2><p id="ov-meta"></p></div>
      <div class="segmented" role="group" aria-label="Filtrar por status" id="ov-filter"></div>
      <a class="btn sm" id="ov-report" href="/api/report.md" download>Relatório .md</a>
    </div>
    <div id="ov-stale" class="msg warn hidden"></div>
    <div class="table-wrap">
      <table>
        <thead><tr><th scope="col">Prefixo</th><th scope="col">Origem</th><th scope="col">RPKI</th>
          <th scope="col">IRR</th><th scope="col">Upstreams</th><th scope="col">Status</th></tr></thead>
        <tbody id="ov-rows"></tbody>
      </table>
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

    <section id="session-section" class="g-wide hidden">
      <div class="card-head"><span class="step-num" aria-hidden="true">2</span>
        <div><h2>Sessão</h2><p>Seu roteador, IPs e filtros</p></div></div>
      <form id="gen-form" autocomplete="off">
        <div class="session-cols">
        <fieldset class="group">
          <legend class="group-title">Seu roteador</legend>
          <fieldset>
            <legend>Fabricante</legend>
            <div class="vendor-grid" id="vendor-grid"></div>
          </fieldset>
          <select id="vendor" name="vendor" class="hidden" aria-hidden="true" tabindex="-1"></select>
          <label for="local_asn">Seu ASN</label>
          <input id="local_asn" name="local_asn" placeholder="AS64496" required>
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
          <label for="session_state">Sessão ao aplicar</label>
          <select id="session_state" name="session_state" aria-describedby="state-hint">
            <option value="up">Ativa: sobe e troca rotas</option>
            <option value="down">Desativada: configura tudo, mas não sobe</option>
          </select>
          <p class="field-hint" id="state-hint">Desativada serve para preparar uma migração; o comando para ativar vem nos passos de aplicação.</p>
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
        </div>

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

    <section id="summary" class="g-side hidden" aria-live="polite">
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

    <section id="result" class="g-wide hidden">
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

    <section id="placeholder" class="g-side empty-state">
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
  async function api(path, body, signal) {
    const res = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" },
                                          body: JSON.stringify(body), signal } : { signal });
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
  // Logos: um path SVG fixo por fabricante (logos_fabricantes.py), nunca dado externo.
  const VENDOR_LOGOS = __VENDOR_LOGOS__;
  // [marca, sistema, cor da marca, viewBox]; MikroTik usa a cor do texto para aparecer no tema escuro.
  // Juniper, Cisco e Nokia sao logotipos escritos numa faixa fina do quadrado 24x24: o viewBox recorta so a
  // faixa desenhada (Juniper y 8,7-15,3; Cisco y 6,2-18,4) para o logo crescer na caixa larga.
  const VENDOR_INFO = {
    huawei: ["Huawei", "VRP", "#ff0000"], junos: ["Juniper", "Junos", "#84b135", "0 8.3 24 7.4"],
    iosxr: ["Cisco", "IOS-XR", "#1ba0d7", "0 5.8 24 12.9"], routeros: ["MikroTik", "RouterOS v7", "var(--ink)"],
    // Arista: logotipo de 1115x175 em azul-marinho (cor do texto, para o tema escuro); Nokia: faixa y 9,2-14,8.
    eos: ["Arista", "EOS", "var(--ink)", "0 0 1115 175"], sros: ["Nokia", "SR OS", "#005aff", "0 8.9 24 6.2"],
  };
  function renderVendors() {  // mesmo esquema dos tipos: o select escondido guarda o valor
    $("vendor-grid").replaceChildren(...Object.entries(meta.vendors).map(([key, fallback]) => {
      const [brand, os, color, box] = VENDOR_INFO[key] || [fallback, "", "var(--ink)"];
      const card = document.createElement("label");
      card.className = "type-card vendor-card";
      const input = document.createElement("input");
      input.type = "radio"; input.name = "vendor_card"; input.value = key;
      input.checked = $("vendor").value === key;
      input.addEventListener("change", () => {
        $("vendor").value = key;
        $("vendor").dispatchEvent(new Event("change"));
      });
      const logo = document.createElement("span"); logo.className = box ? "logo wide" : "logo";
      if (VENDOR_LOGOS[key]) {
        const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        svg.setAttribute("viewBox", box || "0 0 24 24"); svg.setAttribute("aria-hidden", "true");
        const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
        path.setAttribute("d", VENDOR_LOGOS[key]); path.style.fill = color;
        svg.append(path); logo.append(svg);
      }
      const text = document.createElement("span");
      const b = document.createElement("b"); b.textContent = brand;
      const small = document.createElement("small"); small.textContent = os;
      text.append(b, small);
      card.append(input, logo, text);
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
    const first = vendor === "junos" || vendor === "sros" ? "enforce-first-as no group"
      : vendor === "eos" ? "enforce-first-as no vizinho"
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
    renderVendors();
    fillSelect($("export_mode"), meta.export_modes, "full");
    const EXPORT_LABELS = { full: "Full table (tabela completa)", default: "Só a rota default",
                            partial: "Parcial: seus blocos + rotas de clientes" };
    for (const opt of $("export_mode").options) if (EXPORT_LABELS[opt.value]) opt.textContent = EXPORT_LABELS[opt.value];
    $("local_asn").value = d.local_asn || "";
    if (meta.version) $("version").textContent = "v" + meta.version;
    if (dash) renderDash();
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
        blackhole: $("blackhole").checked, shutdown: $("session_state").value === "down",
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
  function ago(date) {
    const mins = Math.round((Date.now() - date.getTime()) / 60000);
    const rtf = new Intl.RelativeTimeFormat("pt-BR", { numeric: "auto" });
    if (Math.abs(mins) < 60) return rtf.format(-mins, "minute");
    if (Math.abs(mins) < 48 * 60) return rtf.format(-Math.round(mins / 60), "hour");
    return rtf.format(-Math.round(mins / 1440), "day");
  }

  // ---- Auditoria (snapshot do check-meus-blocos), no fim da Visão geral ----
  async function loadOverview() {
    error($("ov-error"), "");
    try {
      overview = await api("/api/overview");
      renderOverview();
    } catch (e) {
      error($("ov-error"), "Não foi possível ler o snapshot: " + e.message);
    }
  }

  function renderOverview() {
    const o = overview;
    // A auditoria é dos seus blocos: só aparece no painel do seu AS e se houver snapshot.
    const mine = !!dash && dash.asn === homeAsn();
    show($("ov-body"), !!o.available && mine);
    if (!o.available || !mine) return;
    const when = o.generated_at ? new Date(o.generated_at) : null;
    const valid = when && !isNaN(when);
    $("ov-meta").textContent = (valid ? "Último check " + ago(when) + " (" + when.toLocaleString("pt-BR") + ")" : "Último check")
      + " · " + nf(o.ipv4) + " IPv4 · " + nf(o.ipv6) + " IPv6" + (o.config ? " · " + o.config : "");
    const stale = valid && Date.now() - when.getTime() > 24 * 3600 * 1000;
    show($("ov-stale"), stale);
    if (stale) $("ov-stale").textContent = "Este check tem mais de 24 h. Rode o check-meus-blocos de novo (ou agende no cron) para ver o estado atual.";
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

  // ---- Fontes externas (o "ao vivo" do painel) ----
  // Uma requisicao por fonte, todas em paralelo: cada linha muda assim que a fonte responde.
  // O servidor corta cada fonte no prazo total (doctor_deadline); o navegador espera um pouco
  // mais e desiste sozinho, para o card nunca ficar preso em "Testando…".
  async function testSources() {
    const btn = $("src-btn");
    const names = (meta && meta.doctor_sources) || [];
    const limit = ((meta && meta.doctor_deadline) || 25) * 1000 + 10000;
    btn.disabled = true; btn.textContent = "Testando…";
    $("src-ping").classList.remove("on");
    $("src-count").textContent = "0/" + names.length;
    $("src-hint").textContent = "Testando " + names.length + " fontes em paralelo…";
    const rows = names.map((name, i) => {
      const li = el("li"), ic = el("span", "ic"), dot = el("span", "ping on"), main = el("div", "main");
      dot.style.setProperty("--c", "var(--tx3)");
      ic.append(dot);
      const sub = el("span", null, "testando…"), st = el("span", "st", "…");
      main.append(el("b", null, name), sub);
      li.style.animationDelay = (i * 50) + "ms";
      li.append(ic, main, st);
      return { li, dot, main, sub, st };
    });
    $("src-list").replaceChildren(...rows.map((r) => r.li));
    let up = 0;
    await Promise.all(names.map(async (name, i) => {
      const r = rows[i], ctl = new AbortController(), timer = setTimeout(() => ctl.abort(), limit);
      let c;
      try {
        c = (await api("/api/doctor", { source: name }, ctl.signal)).checks[0];
      } catch (e) {
        c = { name, ok: false, detail: e.name === "AbortError"
          ? "sem resposta do painel em " + Math.round(limit / 1000) + " s" : e.message };
      } finally {
        clearTimeout(timer);
      }
      r.dot.className = "ping" + (c.ok ? " on" : "");
      r.dot.style.setProperty("--c", c.ok ? "var(--good)" : "var(--bad)");
      r.sub.textContent = c.ok ? "respondeu em " + c.time : (c.detail || "sem resposta");
      if (!c.ok && c.detail) r.main.title = c.detail;
      r.st.className = "st " + (c.ok ? "ok" : "bad");
      r.st.textContent = c.ok ? "OK" : "falha";
      if (c.ok) up++;
      $("src-count").textContent = up + "/" + names.length;
    }));
    $("src-ping").style.setProperty("--c", up === names.length ? "var(--good)" : up ? "var(--warn-fill)" : "var(--bad)");
    $("src-ping").classList.add("on");
    $("src-hint").textContent = names.length ? "Testado às " + new Date().toLocaleTimeString("pt-BR")
      : "Falha ao testar: lista de fontes indisponível";
    btn.disabled = false; btn.textContent = "Testar de novo";
  }
  $("src-btn").addEventListener("click", testSources);

  // ---- Visão geral: painel do ASN do perfil (RIPEstat, IRR, PeeringDB, RDAP) ----
  const SVGNS = "http://www.w3.org/2000/svg";
  function sv(tag, attrs) {
    const e = document.createElementNS(SVGNS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    return e;
  }
  const RANGES = [["7d", "7D", 7, 1], ["30d", "30D", 30, 1], ["90d", "90D", 90, 3], ["1y", "12M", 364, 7]];
  const METRICS = { updates: ["Anúncios BGP", "anúncios"], v4: ["Prefixos IPv4", "prefixos"], v6: ["Prefixos IPv6", "prefixos"] };
  const HUES = [262, 192, 152, 28, 330, 48, 0, 214];
  const hueColor = (i) => "hsl(" + HUES[i % HUES.length] + " 72% 58%)";
  const DASH_KEY = "asn-toolkit-dash-asn";
  const WEEKDAYS = ["domingo", "segunda", "terça", "quarta", "quinta", "sexta", "sábado"];
  let dash = null, dRange = "30d", dMetric = "updates", dCompare = true, dFam = "all", dToken = 0;
  let dSort = { key: "prefix", dir: 1 }, dHover = -1, dDonutHi = -1, dChartKey = "", doctorStarted = false, dHome = "";

  // O AS "da casa": o do perfil; sem perfil, o escolhido neste navegador.
  function homeAsn() {
    if (dHome) return dHome;
    if (meta && meta.profile) return "AS" + meta.profile.local_asn;
    return localStorage.getItem(DASH_KEY) || "";
  }
  const fmtN = (n) => n >= 1e6 ? (n / 1e6).toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + "M"
    : n >= 1e4 ? (n / 1e3).toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + "k" : nf(Math.round(n));
  function dayDate(i) { const d = new Date(dash.start + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() + i); return d; }
  function dLabel(i, long) {
    return dayDate(i).toLocaleDateString("pt-BR", long ? { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" }
                                                       : { day: "numeric", month: "short", timeZone: "UTC" });
  }
  const isLevel = (m) => m !== "updates";  // contagem de prefixos é um nível, anúncios são soma
  const rangeDef = () => RANGES.find((r) => r[0] === dRange);
  const seriesOf = (m) => (dash.series && dash.series[m]) || null;
  function agg(arr, a, b, level) {  // soma (ou último valor) em [a, b); null se não há amostra
    if (a < 0) return null;
    let s = 0, seen = false, last = null;
    for (let i = a; i < b; i++) {
      const v = arr[i];
      if (v === null || v === undefined) continue;
      seen = true; s += v; last = v;
    }
    return seen ? (level ? last : s) : null;
  }
  function firstIn(arr, a, b) {
    for (let i = Math.max(0, a); i < b; i++) if (arr[i] !== null && arr[i] !== undefined) return arr[i];
    return null;
  }
  function buckets(m) {
    const arr = seriesOf(m), [, , days, step] = rangeDef(), N = arr.length, level = isLevel(m);
    const n = Math.ceil(days / step), cur = [], prev = [], idx = [];
    for (let b = 0; b < n; b++) {
      const end = N - (n - 1 - b) * step, start = end - step;
      cur.push(agg(arr, start, end, level));
      prev.push(agg(arr, start - days, end - days, level));
      idx.push(start);
    }
    return { cur, prev: prev.some((v) => v !== null) ? prev : null, idx, step };
  }
  function bucketOfDay(B, day) {
    for (let i = 0; i < B.idx.length; i++) if (B.idx[i] <= day && day < B.idx[i] + B.step) return i;
    return -1;
  }
  const dayIndex = (iso) => Math.round((Date.parse(iso + "T00:00:00Z") - Date.parse(dash.start + "T00:00:00Z")) / 864e5);
  const famColor = (f) => f === 4 ? "hsl(192 72% 50%)" : "hsl(28 85% 55%)";

  function deltaEl(v, suffix, tail) {
    const d = el("div", "delta");
    if (v === null || !isFinite(v)) { d.append(el("i", null, "sem comparação")); return d; }
    if (v !== 0) {
      const a = sv("svg", { width: 9, height: 9, viewBox: "0 0 10 10", "aria-hidden": "true" });
      a.append(sv("path", { d: "M5 1l4 6H1z", fill: "currentColor" }));
      if (v < 0) a.setAttribute("style", "transform:rotate(180deg)");
      d.append(a);
    }
    const abs = Math.abs(v);
    d.append(v === 0 ? "sem mudança" : (suffix === "%" ? (abs > 999 ? "muito acima" : abs.toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + "%")
                                                          : (v > 0 ? "+" : "−") + nf(abs)), " ", el("i", null, tail));
    return d;
  }
  function sparkEl(values, w, h) {
    const vals = values.map((v) => v || 0);
    const s = sv("svg", { width: w, height: h, class: "spark", "aria-hidden": "true" });
    if (vals.length < 2) return s;
    const mx = Math.max(...vals) || 1, mn = Math.min(...vals), span = mx - mn || mx;
    const pts = vals.map((v, i) => [(i / (vals.length - 1)) * w, h - 3 - ((v - mn) / span) * (h - 8)]);
    const d = pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" ");
    const id = "sp" + Math.random().toString(36).slice(2, 8);
    const defs = sv("defs", {}), g = sv("linearGradient", { id, x1: 0, y1: 0, x2: 0, y2: 1 });
    g.append(sv("stop", { offset: 0, "stop-color": "var(--accent)", "stop-opacity": .28 }),
             sv("stop", { offset: 1, "stop-color": "var(--accent)", "stop-opacity": 0 }));
    defs.append(g);
    s.append(defs, sv("path", { d: d + " L" + w + " " + h + " L0 " + h + "Z", fill: "url(#" + id + ")" }),
             sv("path", { d, fill: "none", stroke: "var(--accent)", "stroke-width": 1.6, "stroke-linejoin": "round", "stroke-linecap": "round" }));
    return s;
  }
  function ringEl(frac) {
    const r = 16, c = 2 * Math.PI * r, s = sv("svg", { width: 42, height: 42, viewBox: "0 0 42 42", "aria-hidden": "true" });
    const g = sv("g", { transform: "rotate(-90 21 21)" });
    g.append(sv("circle", { cx: 21, cy: 21, r, fill: "none", "stroke-width": 5, stroke: "var(--hv)" }),
             sv("circle", { cx: 21, cy: 21, r, fill: "none", "stroke-width": 5, "stroke-linecap": "round", stroke: "var(--accent)",
                            "stroke-dasharray": c.toFixed(2), "stroke-dashoffset": (c * (1 - Math.max(0, Math.min(1, frac)))).toFixed(2) }));
    s.append(g);
    return s;
  }

  async function loadDash(asn, refresh) {
    const token = ++dToken;
    const btn = $("d-reload");
    btn.disabled = true;
    error($("d-error"), "");
    show($("d-form"), false);
    show($("d-loading"), !dash || (!!asn && dash.asn !== asn));
    $("d-loading-title").textContent = "Consultando " + (asn || "o AS do perfil") + "…";
    try {
      const q = [asn ? "asn=" + encodeURIComponent(asn) : "", refresh ? "refresh=1" : ""].filter(Boolean).join("&");
      const data = await api("/api/dashboard" + (q ? "?" + q : ""));
      if (token !== dToken) return;
      if (!data.available) {
        const stored = localStorage.getItem(DASH_KEY);
        dHome = stored || "";
        if (stored && !asn) { loadDash(stored); return; }
        show($("d-loading"), false);
        show($("d-form"), true);
        $("d-sub").textContent = "Escolha o ASN que o painel acompanha";
        return;
      }
      if (!asn) dHome = data.asn;
      const changed = !dash || dash.asn !== data.asn;
      dash = data;
      if (changed) { asnPanel = "prefixes"; dFam = "all"; $("ai-filter").value = ""; dHover = -1; }
      renderDash();
      loadDashDetail(data, refresh);
      if (!doctorStarted) { doctorStarted = true; testSources(); }
    } catch (e) {
      if (token !== dToken) return;
      error($("d-error"), "Não foi possível consultar " + (asn || "o AS do perfil") + ": " + e.message);
      if (!dash) show($("d-form"), true);
    } finally {
      if (token === dToken) { btn.disabled = false; show($("d-loading"), false); }
    }
  }

  // Visibilidade por prefixo e nomes dos vizinhos: a parte lenta do RIPEstat, chega depois.
  async function loadDashDetail(d, refresh) {
    const info = d.info;
    info.detail_state = "loading";
    try {
      const x = await api("/api/asn/detail", { asn: info.asn, refresh: !!refresh,
        prefixes: info.prefix_rows.slice(0, info.detail_limit).map((r) => r.prefix),
        asns: info.neighbours.slice(0, 60).map((n) => n.asn) });
      if (dash !== d) return;
      for (const r of info.prefix_rows) if (r.prefix in x.visibility) r.visibility = x.visibility[r.prefix];
      for (const n of info.neighbours) n.name = x.names[n.asn] || "";
      info.detail_state = "done";
      const lost = (x.failed || {}).names || 0;
      if (lost) {  // sem aviso, o ASN no lugar do nome parece AS sem nome
        info.warnings = (info.warnings || []).concat(["Nome de " + lost + (lost === 1 ? " vizinho indisponível" : " vizinhos indisponíveis")
          + " (RIPEstat não respondeu); aparece o ASN. Use Buscar de novo em instantes."]);
        setList($("d-warn"), info.warnings.concat(d.failed || []));
      }
    } catch (e) {
      if (dash !== d) return;
      info.detail_state = "error";
      info.warnings = (info.warnings || []).concat(["Visibilidade e nomes dos vizinhos indisponíveis: " + e.message]);
      setList($("d-warn"), info.warnings.concat(d.failed || []));
    }
    renderFunnel(); renderDonut(); renderKpis(); renderPanel();
  }

  function renderDash() {
    const d = dash, info = d.info, rd = info.rdap || {};
    show($("d-body"), true);
    const name = info.name || rd.owner || d.asn;
    $("d-avatar").textContent = (name.match(/[A-Za-zÀ-ÿ0-9]/) || ["A"])[0].toUpperCase();
    $("d-name").textContent = name;
    $("d-asn").textContent = d.asn; show($("d-asn"), true);
    const mainSet = (info.as_set_rows || []).find((s) => s.peeringdb) || (info.as_set_rows || [])[0];
    const when = new Date(d.generated_at);
    $("d-sub").textContent = [mainSet && mainSet.name, nf((info.prefix_rows || []).length) + ((info.prefix_rows || []).length === 1 ? " prefixo anunciado" : " prefixos anunciados"),
      info.routing && info.routing.first_seen && "no BGP desde " + info.routing.first_seen.slice(0, 4),
      !isNaN(when) && "atualizado " + ago(when) + (d.cached ? " (cache)" : "")].filter(Boolean).join(" · ");
    setList($("d-warn"), (info.warnings || []).concat(d.failed || []));
    const home = homeAsn();
    show($("d-home"), !!home && d.asn !== home);
    $("d-home").textContent = "Meu AS · " + home;
    renderTags(info);
    asnInfo = info;
    renderRange(); renderKpis(); renderChart(); renderFunnel(); renderDonut(); renderHeat(); renderProfile();
    renderPanel();
    if (overview) renderOverview();
  }

  function renderRange() {
    $("d-range").replaceChildren(...RANGES.map(([key, label]) => {
      const b = el("button", null, label);
      b.type = "button";
      b.setAttribute("aria-pressed", String(dRange === key));
      b.addEventListener("click", () => { dRange = key; dHover = -1; renderRange(); renderKpis(); renderChart(); });
      return b;
    }));
  }

  function renderKpis() {
    if (!dash) return;
    const [, , days] = rangeDef(), info = dash.info, items = [];
    for (const m of ["updates", "v4", "v6"]) {
      const arr = seriesOf(m), b = el("button", "d-kpi");
      b.type = "button";
      b.setAttribute("aria-pressed", String(dMetric === m));
      b.style.animationDelay = (items.length * 40) + "ms";
      const lbl = el("span", "lbl", METRICS[m][0]);
      if (dMetric === m) lbl.append(el("i", "dot"));
      b.append(lbl);
      if (!arr) {
        b.disabled = true;
        b.append(el("span", "val", "–"), el("div", "delta", "RIPEstat não respondeu"));
        items.push(b);
        continue;
      }
      const N = arr.length, cur = agg(arr, N - days, N, isLevel(m));
      if (isLevel(m)) {
        const first = firstIn(arr, N - days, N);
        b.append(el("span", "val", cur === null ? "–" : nf(cur)),
                 deltaEl(cur !== null && first !== null ? cur - first : null, "", "no período"));
      } else {
        const prev = agg(arr, N - 2 * days, N - days, false);
        b.append(el("span", "val", cur === null ? "–" : fmtN(cur)),
                 deltaEl(prev ? (cur - prev) / prev * 100 : null, "%", "vs período anterior"));
      }
      const n = Math.min(20, days), stepK = days / n, pts = [];
      for (let k = 0; k < n; k++) pts.push(agg(arr, Math.round(N - days + k * stepK), Math.round(N - days + (k + 1) * stepK), isLevel(m)));
      b.append(sparkEl(pts, 96, 34));
      b.addEventListener("click", () => { dMetric = m; dHover = -1; renderKpis(); renderChart(); });
      items.push(b);
    }
    const nb = info.neighbours || [];
    const prov = nb.filter((x) => x.type === "provider").length, cust = nb.filter((x) => x.type === "customer").length;
    const k4 = el("div", "d-kpi");
    k4.style.animationDelay = "120ms";
    k4.append(el("span", "lbl", "Vizinhos no BGP"), el("span", "val", nf(nb.length)),
              el("div", "delta", nf(prov) + (prov === 1 ? " operadora" : " operadoras") + " · " + nf(cust) + (cust === 1 ? " cliente" : " clientes")));
    const rows = (info.prefix_rows || []).filter((r) => !r.bogon);
    const roaOk = (r) => r.rpki === "valid" || !!r.accepted;
    const healthy = rows.filter((r) => roaOk(r) && r.in_irr).length;
    const noRoa = rows.filter((r) => !roaOk(r)).length, noIrr = rows.filter((r) => !r.in_irr).length;
    const acc = rows.filter((r) => r.accepted && r.rpki !== "valid").length;
    const k5 = el("div", "d-kpi wide"), rr = el("div", "ring-row");
    k5.style.animationDelay = "160ms";
    rr.append(el("span", "val", rows.length ? Math.round(healthy / rows.length * 100) + "%" : "–"), ringEl(rows.length ? healthy / rows.length : 0));
    const okAll = rows.length && healthy === rows.length;
    k5.append(el("span", "lbl", "Prefixos saudáveis"), rr,
              el("div", "delta " + (okAll ? "good" : rows.length ? "warn" : ""),
                 !rows.length ? "nenhum prefixo anunciado" : okAll ? (acc ? "ROA válido ou aceito (" + nf(acc) + ") e IRR" : "todos com ROA válido e IRR")
                 : [noRoa && nf(noRoa) + " sem ROA válido", noIrr && nf(noIrr) + " sem IRR"].filter(Boolean).join(" · ")));
    $("d-kpis").replaceChildren(...items, k4, k5);
  }

  function renderChart() {
    if (!dash) return;
    const box = $("d-chart"), arr = seriesOf(dMetric), [, , days, step] = rangeDef();
    $("d-chart-title").textContent = METRICS[dMetric][0] + " no tempo";
    $("d-chart-sub").textContent = dash.asn + " · " + (step > 1 ? "pontos de " + step + " dias" : "por dia")
      + (isLevel(dMetric) ? " · prefixos vistos pelo RIS" : " · anúncios vistos pelos coletores RIS");
    const sw = $("d-compare");
    if (!arr) { sw.disabled = true; box.replaceChildren(el("p", "feed-empty", "O RIPEstat não devolveu esta série agora. Tente o botão de atualizar.")); return; }
    const B = buckets(dMetric), canPrev = !!B.prev;
    sw.disabled = !canPrev;
    sw.setAttribute("aria-checked", String(dCompare && canPrev));
    sw.title = canPrev ? "Mostrar o período anterior tracejado" : "O painel guarda 12 meses: no 12M não há período anterior";
    const prev = dCompare && canPrev ? B.prev : null, cur = B.cur, n = cur.length, level = isLevel(dMetric);
    const W = Math.max(280, (box.clientWidth || 720) - 8), H = Math.max(260, Math.min(420, (box.clientHeight || 268) - 8));
    const pl = 46, pr = 16, pt = 18, pb = 28;
    const iw = W - pl - pr, ih = H - pt - pb;
    const vals = cur.concat(prev || []).filter((v) => v !== null);
    const rawMax = Math.max(1, ...vals) * (level ? 1.15 : 1);
    const mag = Math.pow(10, Math.floor(Math.log10(rawMax)));
    const max = Math.max(level ? 2 : 1, Math.ceil(rawMax / (mag / 2)) * (mag / 2));
    const X = (i) => pl + (n === 1 ? iw / 2 : (i / (n - 1)) * iw), Y = (v) => pt + ih - (v / max) * ih;
    function pathOf(values) {  // segmentos contínuos; contagem de prefixos em degraus, anúncios em curva
      let d = "", prevPt = null;
      values.forEach((v, i) => {
        if (v === null) { prevPt = null; return; }
        const x = X(i), y = Y(v);
        if (!prevPt) d += "M" + x.toFixed(1) + "," + y.toFixed(1);
        else if (level) d += " H" + x.toFixed(1) + " V" + y.toFixed(1);
        else { const cx = (prevPt[0] + x) / 2; d += " C" + cx.toFixed(1) + "," + prevPt[1].toFixed(1) + " " + cx.toFixed(1) + "," + y.toFixed(1) + " " + x.toFixed(1) + "," + y.toFixed(1); }
        prevPt = [x, y];
      });
      return d;
    }
    const key = dRange + dMetric + dash.generated_at, animate = key !== dChartKey;
    dChartKey = key;
    const s = sv("svg", { width: W, height: H, role: "img", "aria-label": METRICS[dMetric][0] + " no período" });
    const gid = "dmc";
    const defs = sv("defs", {}), lg = sv("linearGradient", { id: gid, x1: 0, y1: 0, x2: 0, y2: 1 });
    lg.append(sv("stop", { offset: 0, "stop-color": "var(--accent)", "stop-opacity": .3 }),
              sv("stop", { offset: 1, "stop-color": "var(--accent)", "stop-opacity": 0 }));
    defs.append(lg); s.append(defs);
    [0, .25, .5, .75, 1].forEach((t, i) => {
      const v = t * max, y = Y(v);
      s.append(sv("line", { x1: pl, x2: W - pr, y1: y, y2: y, stroke: "var(--grid)", "stroke-dasharray": i ? "2 4" : "" }));
      const tx = sv("text", { x: pl - 8, y: y + 3.5, "text-anchor": "end", class: "tick" });
      tx.textContent = level ? (Number.isInteger(v) ? nf(v) : v.toLocaleString("pt-BR", { maximumFractionDigits: 1 })) : fmtN(v);
      s.append(tx);
    });
    const xt = Math.min(W < 520 ? 3 : 6, n);
    for (let k = 0; k < xt; k++) {
      const i = Math.round((k / Math.max(1, xt - 1)) * (n - 1));
      const tx = sv("text", { x: X(i), y: H - 8, "text-anchor": k === 0 ? "start" : k === xt - 1 ? "end" : "middle", class: "tick" });
      tx.textContent = dLabel(B.idx[i] + B.step - 1);
      s.append(tx);
    }
    const notes = (dash.changes || []).map((c) => ({ c, b: bucketOfDay(B, dayIndex(c.date)) }))
      .filter((x) => x.b >= 0 && (dMetric === "updates" || "v" + x.c.family === dMetric));
    for (const x of notes) {
      s.append(sv("line", { x1: X(x.b), x2: X(x.b), y1: pt, y2: pt + ih, stroke: famColor(x.c.family), "stroke-opacity": .6, "stroke-dasharray": "2 3" }),
               sv("circle", { cx: X(x.b), cy: pt + 2, r: 3.5, fill: famColor(x.c.family) }));
    }
    if (prev) s.append(sv("path", { d: pathOf(prev), fill: "none", stroke: "var(--tx3)", "stroke-width": 1.5, "stroke-dasharray": "4 4" }));
    const curD = pathOf(cur);
    const firstI = cur.findIndex((v) => v !== null);
    let lastI = -1;
    for (let i = n - 1; i >= 0; i--) if (cur[i] !== null) { lastI = i; break; }
    if (curD && firstI >= 0) {
      s.append(sv("path", { d: curD + " L" + X(lastI).toFixed(1) + "," + (pt + ih) + " L" + X(firstI).toFixed(1) + "," + (pt + ih) + "Z",
                            fill: "url(#" + gid + ")", class: animate ? "fade" : "" }));
      const line = sv("path", { d: curD, fill: "none", stroke: "var(--accent)", "stroke-width": 2.2, "stroke-linecap": "round", "stroke-linejoin": "round" });
      if (animate) { line.setAttribute("pathLength", "1"); line.setAttribute("stroke-dasharray", "1"); line.setAttribute("class", "draw"); }
      s.append(line,
               sv("circle", { cx: X(lastI), cy: Y(cur[lastI]), r: 4, fill: "var(--accent)" }),
               sv("circle", { cx: X(lastI), cy: Y(cur[lastI]), r: 4, fill: "var(--accent)", class: "pingc" }));
    }
    const hover = sv("g", {});
    s.append(hover);
    const tip = el("div", "tip hidden");
    const val = (v) => v === null ? "sem dado" : level ? nf(v) : nf(v);
    function paint(i) {
      hover.replaceChildren();
      if (i < 0) { show(tip, false); return; }
      hover.append(sv("line", { x1: X(i), x2: X(i), y1: pt, y2: pt + ih, stroke: "var(--line-strong)" }));
      if (prev && prev[i] !== null) hover.append(sv("circle", { cx: X(i), cy: Y(prev[i]), r: 3.5, "stroke-width": 2, fill: "var(--panel)", stroke: "var(--tx3)" }));
      if (cur[i] !== null) hover.append(sv("circle", { cx: X(i), cy: Y(cur[i]), r: 5, "stroke-width": 2.5, fill: "var(--panel)", stroke: "var(--accent)" }));
      const a = B.idx[i], z = a + B.step - 1;
      const rows = [el("div", "when", B.step > 1 ? dLabel(a) + " – " + dLabel(z) : dLabel(a, true))];
      const r1 = el("div", "r"), l1 = el("span"); l1.append(el("i", "sw-dot"), level ? "Prefixos" : "Anúncios");
      r1.append(l1, el("b", null, val(cur[i]))); rows.push(r1);
      if (prev) {
        const r2 = el("div", "r prev"), l2 = el("span"); l2.append(el("i", "sw-line"), "Período anterior");
        r2.append(l2, el("b", null, val(prev[i]))); rows.push(r2);
        if (!level && cur[i] !== null && prev[i]) {
          const dd = (cur[i] - prev[i]) / prev[i] * 100;
          rows.push(el("div", "r prev", (dd >= 0 ? "▲ " : "▼ ") + Math.abs(dd).toLocaleString("pt-BR", { maximumFractionDigits: 0 }) + "%"));
        }
      }
      for (const x of notes.filter((x) => x.b === i)) {
        const ev = el("div", "ev"), dot = el("i", "sw-dot");
        dot.style.background = famColor(x.c.family);
        ev.append(dot, "IPv" + x.c.family + ": " + x.c.before + " → " + x.c.after + " prefixos em " + dLabel(dayIndex(x.c.date)));
        rows.push(ev);
      }
      tip.replaceChildren(...rows);
      show(tip, true);
      const flip = X(i) > W - 220;
      tip.style.left = (flip ? X(i) - 208 : Math.max(8, X(i) + 12)) + "px";
    }
    s.addEventListener("pointermove", (ev) => {
      const r = s.getBoundingClientRect();
      const i = Math.max(0, Math.min(n - 1, Math.round(((ev.clientX - r.left - pl) / iw) * (n - 1))));
      if (i !== dHover) { dHover = i; paint(i); }
    });
    s.addEventListener("pointerleave", () => { dHover = -1; paint(-1); });
    box.replaceChildren(s, tip);
    if (dHover >= 0 && dHover < n) paint(dHover);
  }
  $("d-compare").addEventListener("click", () => { dCompare = !dCompare; renderChart(); });
  if (typeof ResizeObserver === "function") {
    let raf = 0, lastW = 0, lastH = 0;
    new ResizeObserver((entries) => {
      const w = Math.round(entries[0].contentRect.width), h = Math.round(entries[0].contentRect.height);
      if (!dash || (w === lastW && h === lastH)) return;
      lastW = w; lastH = h;
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(renderChart);
    }).observe($("d-chart"));
  }

  function renderFunnel() {
    const info = dash.info, rows = (info.prefix_rows || []).filter((r) => !r.bogon), g = (info.thresholds || {}).global || 90;
    const s1 = rows.filter((r) => r.in_irr), s2 = s1.filter((r) => r.rpki === "valid");
    const known = rows.some((r) => typeof r.visibility === "number");
    const s3 = s2.filter((r) => typeof r.visibility === "number" && r.visibility >= g);
    const steps = [["Anunciados", rows.length], ["Com objeto no IRR", s1.length], ["+ ROA válido no RPKI", s2.length],
                   ["+ visíveis em ≥ " + g + "% do RIS", known ? s3.length : null]];
    $("d-funnel").replaceChildren(...steps.map(([label, v], i) => {
      const box = el("div"), l = el("div", "fn-l"), b = el("b");
      if (v === null) b.append(el("span", "pending", info.detail_state === "loading" ? "carregando…" : "sem dado"));
      else {
        b.append(nf(v));
        if (i > 0 && steps[i - 1][1]) b.append(el("small", null, "−" + Math.round((1 - v / steps[i - 1][1]) * 100) + "%"));
      }
      l.append(el("span", null, label), b);
      const bar = el("div", "fn-bar"), fill = el("i");
      const w = v === null || !rows.length ? 0 : v / rows.length;
      fill.style.width = Math.max(v ? 2 : 0, w * 100) + "%";
      fill.style.animationDelay = (i * 70) + "ms";
      fill.style.background = "linear-gradient(90deg, var(--accent), color-mix(in srgb, var(--accent) " + (100 - i * 18) + "%, var(--cyan)))";
      fill.style.opacity = String(1 - i * .12);
      bar.append(fill);
      box.append(l, bar);
      return box;
    }));
  }

  const shortName = (n) => (n.name || "").replace(/^AS\d+\s*-\s*/i, "").trim();
  function renderDonut() {
    const nb = (dash.info.neighbours || []).slice().sort((a, b) => (b.power || 0) - (a.power || 0));
    const box = $("d-donut");
    if (!nb.length) { box.replaceChildren(el("p", "feed-empty", "O RIS não mostra vizinhos para este AS.")); return; }
    const top = nb.slice(0, 5), rest = nb.slice(5);
    const items = top.map((n) => ({ n, label: shortName(n) || n.asn, v: n.power || 0 }));
    if (rest.length) items.push({ n: null, label: "outros " + rest.length, v: rest.reduce((t, x) => t + (x.power || 0), 0) });
    let tot = items.reduce((t, x) => t + x.v, 0);
    if (!tot) { items.forEach((x) => { x.v = 1; }); tot = items.length; }
    const r = 46, c = 2 * Math.PI * r, wrap = el("div", "donut-wrap"), dn = el("div", "donut");
    const s = sv("svg", { width: 120, height: 120, viewBox: "0 0 120 120", role: "img", "aria-label": "Peso dos vizinhos" });
    const g = sv("g", { transform: "rotate(-90 60 60)" });
    g.append(sv("circle", { cx: 60, cy: 60, r, fill: "none", "stroke-width": 14, stroke: "var(--hv)" }));
    const center = el("div", "donut-c"), cb = el("b"), cs = el("span");
    center.append(el("div")); center.firstChild.append(cb, cs);
    const arcs = [], rowsEls = [];
    function hi(i) {
      dDonutHi = i;
      arcs.forEach((a, k) => { a.setAttribute("stroke-width", k === i ? 17 : 14); a.setAttribute("opacity", i >= 0 && k !== i ? .35 : 1); });
      rowsEls.forEach((b, k) => b.classList.toggle("on", k === i));
      cb.textContent = i >= 0 ? Math.round(items[i].v / tot * 100) + "%" : nf(nb.length);
      cs.textContent = i >= 0 ? items[i].label : (nb.length === 1 ? "vizinho" : "vizinhos");
    }
    let acc = 0;
    items.forEach((x, i) => {
      const a = sv("circle", { cx: 60, cy: 60, r, fill: "none", "stroke-width": 14, stroke: hueColor(i),
                               "stroke-dasharray": Math.max(0, x.v / tot * c - 2).toFixed(2) + " " + c.toFixed(2),
                               "stroke-dashoffset": (-acc * c).toFixed(2) });
      a.addEventListener("pointerenter", () => hi(i));
      a.addEventListener("pointerleave", () => hi(-1));
      acc += x.v / tot;
      arcs.push(a); g.append(a);
    });
    s.append(g); dn.append(s, center);
    const legend = el("div", "legend2");
    items.forEach((x, i) => {
      const b = el("button"), sq = el("span", "sq");
      b.type = "button";
      sq.style.background = hueColor(i);
      b.append(sq, el("span", "nm", x.label));
      if (x.n) b.append(el("span", "ty", (REL[x.n.type] || ["?"])[0]));
      b.append(el("span", "pc", Math.round(x.v / tot * 100) + "%"));
      if (x.n) { b.title = x.n.asn + (shortName(x.n) ? " · " + shortName(x.n) : "") + " · abrir a página do AS"; b.addEventListener("click", () => { location.hash = "#/asn/" + x.n.asn; }); }
      else { b.disabled = true; b.title = rest.map((n) => n.asn).join(", "); }
      b.addEventListener("pointerenter", () => hi(i));
      b.addEventListener("pointerleave", () => hi(-1));
      rowsEls.push(b); legend.append(b);
    });
    wrap.append(dn, legend);
    box.replaceChildren(wrap);
    hi(-1);
  }

  function renderHeat() {
    const box = $("d-heat"), arr = seriesOf("updates");
    if (!arr) { box.replaceChildren(el("p", "feed-empty", "Sem a série de anúncios do RIPEstat.")); return; }
    const N = arr.length, weeks = 26, lastWd = dayDate(N - 1).getUTCDay(), cells = [];
    for (let w = 0; w < weeks; w++) {
      const col = [];
      for (let d = 0; d < 7; d++) {
        const i = N - 1 - ((weeks - 1 - w) * 7 + (lastWd - d));
        col.push({ i, v: i >= 0 && i < N ? arr[i] : undefined });
      }
      cells.push(col);
    }
    const flat = cells.flat().filter((c) => typeof c.v === "number");
    const max = Math.max(1, ...flat.map((c) => c.v));
    const mix = (k) => "color-mix(in srgb, var(--accent) " + Math.round(18 + k * 82) + "%, transparent)";
    const foot = el("div", "heat-foot"), info = el("span");
    const totalTxt = () => { const b = el("b", null, fmtN(flat.reduce((t, c) => t + c.v, 0))); info.replaceChildren(b, " anúncios em 6 meses"); };
    const grid = el("div", "heat-grid");
    for (const col of cells) {
      const ce = el("div", "heat-col");
      for (const c of col) {
        const cell = el("i");
        if (typeof c.v !== "number") { cell.className = c.i >= N ? "none" : ""; ce.append(cell); continue; }
        const k = Math.pow(c.v / max, .6);
        if (k >= .04) cell.style.background = mix(k);
        cell.title = nf(c.v) + " anúncios · " + dLabel(c.i, true);
        cell.addEventListener("pointerenter", () => { info.replaceChildren(el("b", null, nf(c.v)), " anúncios · " + dLabel(c.i, true)); });
        cell.addEventListener("pointerleave", totalTxt);
        ce.append(cell);
      }
      grid.append(ce);
    }
    totalTxt();
    const scale = el("span", "heat-scale");
    scale.append("menos");
    for (const k of [.05, .3, .55, .8, 1]) { const i = el("i"); i.style.background = mix(k); scale.append(i); }
    scale.append("mais");
    foot.append(info, scale);
    const best = flat.reduce((m, c) => (c.v > m.v ? c : m), { v: -1, i: 0 });
    const wd = [0, 0, 0, 0, 0, 0, 0], wn = [0, 0, 0, 0, 0, 0, 0];
    flat.forEach((c) => { const k = dayDate(c.i).getUTCDay(); wd[k] += c.v; wn[k]++; });
    const avgWd = wd.map((t, k) => wn[k] ? t / wn[k] : 0);
    const mini = el("div", "mini3");
    for (const [k, v, sub] of [["Pico", best.v >= 0 ? fmtN(best.v) : "–", best.v >= 0 ? dLabel(best.i) : ""],
                               ["Média", flat.length ? fmtN(flat.reduce((t, c) => t + c.v, 0) / flat.length) : "–", "anúncios por dia"],
                               ["Mais ativo", flat.length ? WEEKDAYS[avgWd.indexOf(Math.max(...avgWd))] : "–", "dia da semana"]]) {
      const m = el("div", "mini");
      m.append(el("div", "k", k), el("div", "v", v), el("div", "s", sub));
      mini.append(m);
    }
    box.replaceChildren(grid, foot, mini);
  }

  function ipKey(p) {  // ordena prefixos pelo endereço, IPv4 antes de IPv6
    const [addr, len] = p.split("/");
    if (!addr.includes(":")) return "4" + addr.split(".").map((x) => x.padStart(3, "0")).join(".") + "/" + (len || "").padStart(3, "0");
    const [h, t] = addr.split("::"), hp = h ? h.split(":") : [], tp = t !== undefined && t ? t.split(":") : [];
    const full = hp.concat(Array(Math.max(0, 8 - hp.length - tp.length)).fill("0"), tp);
    return "6" + full.map((x) => x.padStart(4, "0")).join(":") + "/" + (len || "").padStart(3, "0");
  }
  const RPKI_ORDER = { valid: 0, not_found: 1, unknown: 2 };
  function acceptedBadge(r) {
    const b = badge(["sem ROA · aceito", "neutral"]);
    b.title = "Aceito no perfil (accepted_no_roa): " + r.accepted;
    return b;
  }
  // Aba Prefixos: a tabela do painel, com ordenação, família, fontes do IRR e visibilidade.
  function renderPrefixTab(q) {
    const info = asnInfo, srcs = {};
    for (const ro of info.route_objects || []) srcs[ro.prefix] = ro.sources || [];
    const cols = [["prefix", "Prefixo"], ["rpki", "RPKI"], ["irr", "IRR"], ["vis", "Visibilidade"]];
    $("ai-thead").replaceChildren(...cols.map(([key, label]) => {
      const th = el("th"), b = el("button", dSort.key === key ? "on" : null, label);
      th.scope = "col";
      b.type = "button";
      if (dSort.key === key) { b.append(el("span", null, dSort.dir > 0 ? "▲" : "▼")); th.setAttribute("aria-sort", dSort.dir > 0 ? "ascending" : "descending"); }
      b.addEventListener("click", () => { dSort = { key, dir: dSort.key === key ? -dSort.dir : 1 }; renderPanel(); });
      th.append(b);
      return th;
    }));
    const val = {
      prefix: (r) => ipKey(r.prefix),
      rpki: (r) => r.rpki in RPKI_ORDER ? RPKI_ORDER[r.rpki] : -1,
      irr: (r) => r.in_irr ? 0 : 1,
      vis: (r) => typeof r.visibility === "number" ? r.visibility : -1,
    }[dSort.key];
    const rows = (info.prefix_rows || []).filter((r) => (dFam === "all" || (dFam === "6") === r.prefix.includes(":"))
                                                       && (!q || r.prefix.toLowerCase().includes(q)))
      .slice().sort((a, b) => { const x = val(a), y = val(b); return (x < y ? -1 : x > y ? 1 : 0) * dSort.dir || (ipKey(a.prefix) < ipKey(b.prefix) ? -1 : 1); });
    if (!rows.length) {
      const td = el("td", "no-rows", q ? "Nada encontrado para o filtro." : "Nenhum prefixo anunciado" + (dFam === "all" ? "." : " nesta família."));
      td.colSpan = 4;
      const tr = el("tr"); tr.append(td);
      $("ai-rows").replaceChildren(tr);
      return 0;
    }
    $("ai-rows").replaceChildren(...rows.slice(0, ROW_LIMIT).map((r) => {
      const tr = el("tr"), p = el("td");
      p.append(el("span", "mono", r.prefix));
      if (r.bogon) p.append(el("span", "sub", "bogon"));
      const rp = el("td"); rp.append(r.accepted && r.rpki !== "valid" ? acceptedBadge(r) : rpkiBadge(r.rpki));
      const ir = el("td"), list = srcs[r.prefix] || [];
      ir.append(badge(r.in_irr ? ["com objeto", "ok"] : ["sem objeto", "warn"]));
      if (list.length) ir.append(el("span", "sub srcs", list.join(" · ")));
      const vi = el("td"); vi.append(visCell(r));
      tr.append(p, rp, ir, vi);
      return tr;
    }));
    return rows.length;
  }

  function renderTags(d) {
    const p = d.peeringdb || {}, tags = [];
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
    show($("ai-tags"), tags.length > 0);
  }

  // Cartão lateral: perfil do roteador no seu AS; registro e atalho para o gerador nos outros.
  function renderProfile() {
    if (dash.asn !== homeAsn()) { renderRegistryCard(); return; }
    const box = $("d-profile"), pf = meta && meta.profile, info = dash.info, kids = [];
    const head = el("div", "prof-head");
    head.append(el("span", null, "Perfil do roteador"), el("span", "badge2" + (pf ? " on" : ""), pf ? "Ativo" : "Sem perfil"));
    kids.push(head);
    if (pf) {
      kids.push(el("div", "big", pf.name), el("div", "dash-sub", "AS" + pf.local_asn + " · comunidades por " + (pf.customer_id === "vlan" ? "VLAN" : "id") + " · base " + pf.customer_base));
      const chips = (title, list) => {
        if (!list || !list.length) return;
        kids.push(el("div", "k", title + " · " + list.length));
        const c = el("div", "chips");
        for (const x of list) c.append(el("span", null, x));
        kids.push(c);
      };
      chips("Upstreams", pf.upstreams);
      chips("Clientes", pf.customers);
    } else {
      kids.push(el("p", null, "Rode o serve com --profile para o painel e o gerador usarem os nomes, comunidades e listas do seu roteador."));
    }
    const go = el("button", "go", "Gerar sessão BGP");
    go.type = "button";
    go.addEventListener("click", () => { location.hash = "#/gerador"; });
    kids.push(go);
    kids.push(...presence(info));
    box.replaceChildren(...kids);
  }

  function presence(info) {
    const net = (info.ixs || []).map((x) => [x.name, x.speed ? speed(x.speed) : "", x.rs_peer ? "IX · route server" : "IX"])
      .concat((info.facilities || []).map((f) => [f.name, [f.city, f.country].filter(Boolean).join("/"), "datacenter"]));
    if (!net.length) return [];
    const ul = el("ul", "net");
    for (const [name, right, kind] of net.slice(0, 6)) {
      const li = el("li"), nm = el("span", "nm", name);
      nm.title = kind + " · " + name;
      li.append(nm, el("b", null, right || kind));
      ul.append(li);
    }
    return [el("div", "k", "Presença · PeeringDB" + (net.length > 6 ? " · " + net.length : "")), ul];
  }

  function renderRegistryCard() {
    const info = dash.info, r = info.rdap || {}, p = info.peeringdb || {}, kids = [];
    const head = el("div", "prof-head");
    head.append(el("span", null, "Registro"), el("span", "badge2" + (r.handle ? " on" : ""), r.country || "RDAP"));
    kids.push(head, el("div", "big", dash.asn));
    const rows = el("div", "rows");
    for (const [k, v] of [["Titular", r.owner], ["Registrado em", r.registered], ["Alterado em", r.changed],
                          ["No BGP desde", info.routing && info.routing.first_seen], ["Tipo", p.info_type],
                          ["Peering", p.policy_general],
                          ["Prefixos declarados", p.info_prefixes4 != null ? (p.info_prefixes4 ?? "–") + " v4 · " + (p.info_prefixes6 ?? "–") + " v6" : ""]]) {
      if (!v) continue;
      const row = el("div"), b = el("b", null, v);
      b.title = v;
      row.append(el("span", null, k), b);
      rows.append(row);
    }
    if (rows.children.length) kids.push(rows);
    const go = el("button", "go", "Gerar sessão BGP com " + dash.asn);
    go.type = "button";
    go.title = "Abre o gerador com este ASN preenchido";
    go.addEventListener("click", () => {
      $("asn").value = dash.asn;
      $("as_set").value = "";
      location.hash = "#/gerador";
      setTimeout(() => $("asn").focus(), 0);
    });
    kids.push(go, ...presence(info));
    $("d-profile").replaceChildren(...kids);
  }

  $("d-reload").addEventListener("click", () => loadDash(dWant || "", true));
  $("d-home").addEventListener("click", () => { location.hash = "#/"; });
  $("d-form").addEventListener("submit", (ev) => {
    ev.preventDefault();
    const v = $("d-asn-q").value.trim();
    if (!/^(AS)?\d{1,10}$/i.test(v)) { error($("d-error"), "Informe um ASN, ex: AS64500"); return; }
    const asn = "AS" + v.replace(/^AS/i, "");
    localStorage.setItem(DASH_KEY, asn);
    dHome = asn;
    loadDash(asn);
  });

  // ---- Consulta de ASN: página do AS (IRR, RIPEstat, PeeringDB, RDAP) ----
  const ROW_LIMIT = 500;
  let asnInfo = null, asnPanel = "prefixes";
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
        r.accepted && r.rpki !== "valid" ? acceptedBadge(r)
          : badge(r.rpki === "valid" ? ["com ROA", "ok"] : r.weak ? ["sem ROA", "warn"] : [r.rpki ? "sem ROA" : "–", "neutral"]),
        badge(r.announced ? ["anunciado", "ok"] : ["não anunciado", "neutral"])],
      empty: "Nenhum route/route6 com este ASN como origem no IRR." },
    assets: { title: "AS-SETs", desc: "AS-SETs do ASN no IRR e o declarado no PeeringDB.",
      head: ["AS-SET", "Fonte", "ASNs", "PeeringDB"], rows: (d) => d.as_set_rows || d.as_sets.map((name) => ({ name })),
      key: (r) => r.name, cells: (r) => [el("span", "mono", r.name), el("span", "mono", (r.sources || []).join(" ") || "–"),
        el("span", null, r.members_total != null ? nf(r.members_total) : "–"),
        badge(r.peeringdb ? ["declarado", "ok"] : ["não", "neutral"])],
      empty: "Nenhum AS-SET no IRR nem no PeeringDB." },
    cone: { title: "Prefixos do cone", desc: "Prefixos no IRR de todos os ASNs dos AS-SETs, incluindo os de clientes declarados neles.",
      head: ["Prefixo"], rows: (d) => prefixList(d.cone), key: (r) => r.prefix, cells: prefixCells,
      empty: (d) => d.too_large ? "AS-SET de operadora (" + nf(d.members_total) + " ASNs): o cone não é expandido."
                                : d.as_sets.length ? "Os AS-SETs não têm prefixos no IRR." : "Sem AS-SET." },
    members: { title: "ASNs membros", desc: "ASNs declarados nos AS-SETs (o próprio e os clientes). Clique para consultar.",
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
      head: ["Verificação", "Prefixos", "Situação"], rows: (d) => secItems(d).map((s) => ({ ...s, list: s.list(d) })),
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
    { key: "weak_irr", nav: "IRR sem ROA", label: "Route objects sem ROA (RADB/TC)", bad: "fonte fraca", level: "warn",
      desc: "Route objects deste ASN só em bancos que não conferem o dono (RADB, TC…) e sem ROA.", list: (d) => d.weak_irr || [] },
  ];
  SECURITY.push({ key: "accepted", nav: "Aceitos", label: "Sem ROA, aceitos no perfil", bad: "aceito", level: "neutral", info: true,
    desc: "Prefixos em accepted_no_roa no perfil do roteador: sem ROA por motivo conhecido, sem alerta.",
    list: (d) => (d.accepted_no_roa || []).map((x) => x.prefix) });
  const secItems = (d) => SECURITY.filter((x) => !x.info || (d.accepted_no_roa || []).length);
  for (const s of SECURITY) {
    PANELS[s.key] = { title: s.label, desc: s.desc, head: ["Prefixo"], rows: (d) => prefixList(s.list(d)),
                      key: (r) => r.prefix, cells: prefixCells, empty: "Nenhum prefixo." };
  }
  Object.assign(PANELS.accepted, { head: ["Prefixo", "Motivo"], rows: (d) => d.accepted_no_roa || [],
    key: (r) => r.prefix + " " + r.reason, cells: (r) => [el("span", "mono", r.prefix), el("span", null, r.reason)],
    empty: "Nenhum prefixo aceito no perfil." });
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

  const NEIGHBOUR_TABS = ["neighbours", "provider", "customer", "uncertain"];
  const tabOf = (key) => NEIGHBOUR_TABS.includes(key) ? "neighbours" : ["cone", "members"].includes(key) ? "assets"
    : SECURITY.some((x) => x.key === key) ? "security" : key;
  function tabItems(d) {
    const issues = SECURITY.reduce((a, x) => a + (x.info ? 0 : x.list(d).length), 0);
    const crit = SECURITY.some((x) => x.level === "crit" && x.list(d).length);
    return [
      ["prefixes", "Prefixos", d.prefix_rows.length],
      ["neighbours", "Vizinhos", d.neighbours.length],
      ["routes", "Route objects", d.own_v4 + d.own_v6],
      ["assets", "AS-SETs", (d.as_set_rows || d.as_sets).length],
      ["ixs", "IXs", d.ixs.length],
      ["facilities", "Facilidades", (d.facilities || []).length],
      ["security", "Segurança", issues, issues ? (crit ? "crit" : "warn") : ""],
      ["registry", "Registro"],
    ];
  }
  function subItems(d, tab) {
    const kind = (t) => d.neighbours.filter((n) => n.type === t).length;
    if (tab === "neighbours") return [["neighbours", "Todos", d.neighbours.length], ["provider", "Operadoras", kind("provider")],
                                      ["customer", "Clientes", kind("customer")], ["uncertain", "Indefinidos", kind("uncertain")]];
    if (tab === "assets") return [["assets", "AS-SETs", (d.as_set_rows || d.as_sets).length], ["members", "ASNs membros", d.members_total],
                                  ["cone", "Prefixos do cone", d.too_large ? "—" : d.cone_v4 + d.cone_v6]];
    if (tab === "security") return [["security", "Resumo"], ...secItems(d).map((x) =>
      [x.key, x.nav, x.key === "low_vis" && detailPending() ? "…" : x.list(d).length])];
    if (tab === "prefixes") {
      const v6 = d.prefix_rows.filter((r) => r.prefix.includes(":")).length;
      return [["fam:all", "Todos", d.prefix_rows.length], ["fam:4", "IPv4", d.prefix_rows.length - v6], ["fam:6", "IPv6", v6]];
    }
    return [];
  }

  function renderNav() {
    const d = asnInfo, tab = tabOf(asnPanel);
    $("as-nav").replaceChildren(...tabItems(d).map(([key, label, count, lvl]) => {
      const b = el("button", null, label);
      b.type = "button";
      b.setAttribute("role", "tab");
      b.setAttribute("aria-selected", String(key === tab));
      if (key === tab) b.id = "ai-tab-on";
      if (count !== undefined) b.append(el("span", "count" + (lvl ? " " + lvl : ""), typeof count === "number" ? nf(count) : count));
      b.addEventListener("click", () => selectPanel(key));
      return b;
    }));
    const subs = subItems(d, tab);
    show($("ai-subtabs"), subs.length > 0);
    $("ai-subtabs").replaceChildren(...subs.map(([key, label, count]) => {
      const b = el("button", null, label);
      b.type = "button";
      const on = key.startsWith("fam:") ? dFam === key.slice(4) : key === asnPanel;
      b.setAttribute("aria-pressed", String(on));
      if (count !== undefined) b.append(el("span", null, typeof count === "number" ? nf(count) : count));
      b.addEventListener("click", () => {
        if (key.startsWith("fam:")) { dFam = key.slice(4); renderPanel(); } else selectPanel(key);
      });
      return b;
    }));
  }

  function selectPanel(key) {
    if (asnPanel !== key) $("ai-filter").value = "";
    asnPanel = key;
    renderPanel();
  }

  function renderPanel() {
    if (!asnInfo) return;
    renderNav();
    const t = PANELS[asnPanel];
    $("ai-panel-desc").textContent = (tabOf(asnPanel) !== asnPanel ? t.title + ". " : "") + (t.desc || "");
    const q = $("ai-filter").value.trim().toLowerCase();
    if (asnPanel === "prefixes") {
      const shown = renderPrefixTab(q), notes = [];
      if (shown > ROW_LIMIT) notes.push("Mostrando " + nf(ROW_LIMIT) + " de " + nf(shown) + ". Use o filtro.");
      if (asnInfo.prefix_rows.length > asnInfo.detail_limit) notes.push("RPKI e visibilidade só dos primeiros " + nf(asnInfo.detail_limit) + " prefixos.");
      $("ai-foot").textContent = notes.join(" ");
      show($("ai-foot"), notes.length > 0);
      return;
    }
    const all = t.rows(asnInfo);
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

  // Consultar = abrir o painel do ASN (o endereço #/asn/AS64500 pode ser salvo ou compartilhado).
  function consultAsn(value) {
    const v = String(value || "").trim();
    if (!/^(AS)?\d{1,10}$/i.test(v)) { error($("d-error"), "Informe um ASN, ex: AS64500"); return; }
    const asn = "AS" + v.replace(/^AS/i, "");
    $("asn-q").value = "";
    if (location.hash === "#/asn/" + asn) loadDash(asn); else location.hash = "#/asn/" + asn;
  }

  $("asn-form").addEventListener("submit", (ev) => { ev.preventDefault(); consultAsn($("asn-q").value.trim()); });
  $("ai-filter").addEventListener("input", renderPanel);

  // ---- Navegação por hash: #/ (meu AS), #/asn/AS64500 (qualquer AS) e #/gerador ----
  const VIEWS = { "": ["overview", "Consultar ASN"], "asn": ["overview", "Consultar ASN"], "gerador": ["generator", "Gerador BGP"] };
  let dWant = null;  // ASN pedido pela rota ("" = o do perfil)
  function route() {
    const parts = location.hash.replace(/^#\/?/, "").split("/");
    const [view, title] = VIEWS[parts[0]] || VIEWS[""];
    for (const v of ["overview", "generator"]) show($("view-" + v), view === v);
    document.querySelectorAll(".nav-link").forEach((a) => {
      if (a.dataset.view === view) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
    if (view === "overview") {
      const want = parts[0] === "asn" && /^AS\d{1,10}$/i.test(parts[1] || "") ? parts[1].toUpperCase() : "";
      document.title = (want || "Meu AS") + " · ASN Toolkit";
      if (want !== dWant) { dWant = want; loadDash(want); window.scrollTo(0, 0); }
      else if (dash) renderChart();  // a largura do gráfico pode ter mudado com a página escondida
      if (!loaded) { loaded = true; loadOverview(); }
    } else {
      document.title = title + " · ASN Toolkit";
      window.scrollTo(0, 0);
    }
  }
  window.addEventListener("hashchange", route);
  route();
})();
</script>
</body>
</html>
"""


# A marca entra no fim para manter o HTML legivel: o base64 mora em marca_enw.py.
import json  # noqa: E402

from .logos_fabricantes import VENDOR_LOGO_PATHS  # noqa: E402
from .marca_enw import FAVICON_PNG_B64, LOGO_CLARO_PNG_B64  # noqa: E402

PAGE = (PAGE.replace("__ENW_LOGO__", LOGO_CLARO_PNG_B64).replace("__ENW_FAVICON__", FAVICON_PNG_B64)
        .replace("__VENDOR_LOGOS__", json.dumps(VENDOR_LOGO_PATHS)))
