"""Pagina da interface web (asn-toolkit serve).

Fica num modulo Python para ir junto no pacote sem configurar package-data.
Sem bibliotecas externas: HTML, CSS e JavaScript puros. Todo texto vindo da
API entra na pagina por textContent, nunca como HTML.
"""

PAGE = r"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ASN Toolkit · Gerador de sessão BGP</title>
<style>
  :root {
    --bg: #f6f7f9; --panel: #ffffff; --ink: #1b1f24; --muted: #5b6573; --line: #dde1e6;
    --accent: #1f5fbf; --accent-ink: #ffffff; --warn-bg: #fff6e0; --warn-ink: #7a5300;
    --err-bg: #fdecec; --err-ink: #9b1c1c; --ok: #1d7a46; --code-bg: #0f1720; --code-ink: #e3e9f0;
    --radius: 8px;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --bg: #11151a; --panel: #181d23; --ink: #e6e9ed; --muted: #9aa4b1; --line: #2a313a;
      --accent: #5b9bff; --accent-ink: #0b0f14; --warn-bg: #3a2e12; --warn-ink: #f3d28b;
      --err-bg: #3d1717; --err-ink: #ffb4b4; --ok: #5fd08f; --code-bg: #0b0f14; --code-ink: #dbe3ec;
    }
  }
  * { box-sizing: border-box; }
  body { margin: 0; font: 15px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
         background: var(--bg); color: var(--ink); }
  header { padding: 18px 24px; border-bottom: 1px solid var(--line); background: var(--panel); }
  header h1 { margin: 0; font-size: 18px; font-weight: 650; }
  header p { margin: 2px 0 0; color: var(--muted); font-size: 13px; }
  main { display: grid; grid-template-columns: minmax(320px, 420px) 1fr; gap: 20px; padding: 20px 24px;
         max-width: 1500px; margin: 0 auto; }
  @media (max-width: 900px) { main { grid-template-columns: 1fr; } }
  section { background: var(--panel); border: 1px solid var(--line); border-radius: var(--radius); padding: 18px; }
  section + section { margin-top: 16px; }
  h2 { margin: 0 0 12px; font-size: 14px; font-weight: 650; text-transform: uppercase; letter-spacing: .04em;
       color: var(--muted); }
  label { display: block; font-size: 13px; font-weight: 600; margin: 12px 0 4px; }
  label .hint { font-weight: 400; color: var(--muted); }
  input, select, textarea { width: 100%; padding: 8px 10px; border: 1px solid var(--line); border-radius: 6px;
       background: var(--bg); color: var(--ink); font: inherit; }
  textarea { min-height: 64px; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 13px; }
  input:focus, select:focus, textarea:focus { outline: 2px solid var(--accent); outline-offset: 1px; }
  .row { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
  .check { display: flex; gap: 8px; align-items: center; font-weight: 400; }
  .check input { width: auto; }
  button { margin-top: 14px; padding: 9px 16px; border: 0; border-radius: 6px; background: var(--accent);
           color: var(--accent-ink); font: inherit; font-weight: 600; cursor: pointer; }
  button.secondary { background: transparent; color: var(--accent); border: 1px solid var(--line); margin-top: 0; }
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
  .empty { color: var(--muted); text-align: center; padding: 40px 10px; }
</style>
</head>
<body>
<header>
  <h1>ASN Toolkit · Gerador de sessão BGP</h1>
  <p>Busca o AS-SET e os prefixos do vizinho no PeeringDB e no IRR e gera a configuração com filtros de boas práticas. Nada é aplicado no roteador.</p>
</header>
<main>
  <div>
    <section>
      <h2>1. Vizinho</h2>
      <form id="lookup-form" autocomplete="off">
        <label for="session_type">Tipo de sessão</label>
        <select id="session_type" name="session_type"></select>
        <label for="asn">ASN do vizinho</label>
        <input id="asn" name="asn" placeholder="AS64500" required inputmode="text">
        <label for="as_set">AS-SET <span class="hint">(opcional: padrão é o do PeeringDB)</span></label>
        <input id="as_set" name="as_set" placeholder="AS-EXEMPLO">
        <button type="submit" id="lookup-btn">Buscar no IRR</button>
      </form>
      <div id="lookup-error" class="msg error hidden" role="alert"></div>
    </section>

    <section id="session-section" class="hidden">
      <h2>2. Sessão</h2>
      <form id="gen-form" autocomplete="off">
        <label for="vendor">Fabricante do seu roteador</label>
        <select id="vendor" name="vendor"></select>
        <div class="row">
          <div>
            <label for="local_asn">Seu ASN</label>
            <input id="local_asn" name="local_asn" placeholder="AS64496" required>
          </div>
          <div>
            <label for="peer_name">Descrição</label>
            <input id="peer_name" name="peer_name" maxlength="60">
          </div>
        </div>
        <div class="row">
          <div>
            <label for="neighbor_v4">IP IPv4 do vizinho</label>
            <input id="neighbor_v4" name="neighbor_v4" placeholder="198.51.100.1">
          </div>
          <div>
            <label for="neighbor_v6">IP IPv6 do vizinho</label>
            <input id="neighbor_v6" name="neighbor_v6" placeholder="2001:db8::1">
          </div>
        </div>
        <label for="md5">Senha MD5 <span class="hint">(opcional; não fica salva)</span></label>
        <input id="md5" name="md5" type="password" autocomplete="new-password">
        <div id="export-wrap">
          <label for="export_mode">O que anunciar para o cliente</label>
          <select id="export_mode" name="export_mode"></select>
        </div>
        <label for="own_prefixes">Seus blocos <span class="hint">(IPv4 e IPv6, um por linha)</span></label>
        <textarea id="own_prefixes" name="own_prefixes" placeholder="203.0.113.0/24&#10;2001:db8::/32"></textarea>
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
        <label class="check"><input type="checkbox" id="rpki" name="rpki" checked> Descartar rotas RPKI inválidas</label>
        <label class="check hidden" id="default-wrap"><input type="checkbox" id="accept_default" name="accept_default"> Aceitar rota default do upstream</label>
        <label for="short_name">Nome curto do vizinho <span class="hint">(vira BGP-&lt;NOME&gt;-v4, EXPORT-&lt;NOME&gt;-V4)</span></label>
        <input id="short_name" name="short_name" placeholder="OPERADORA" maxlength="24" pattern="[A-Za-z0-9][A-Za-z0-9_ -]*">
        <div id="profile-wrap" class="hidden">
          <label class="check"><input type="checkbox" id="use_profile" checked> <span id="profile-label">Usar perfil do roteador</span></label>
          <label for="community_id" id="community-label">Número da community do vizinho <span class="hint">(opcional; vazio = automático)</span></label>
          <input id="community_id" name="community_id" type="number" min="1">
        </div>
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
        <label class="check"><input type="checkbox" id="include_shared" name="include_shared" checked> Incluir objetos compartilhados (bogons, seus blocos) <span class="hint">— desmarque se já aplicou em outra sessão neste roteador</span></label>
        <button type="submit" id="gen-btn">Gerar configuração</button>
      </form>
      <div id="gen-error" class="msg error hidden" role="alert"></div>
    </section>
  </div>

  <div>
    <section id="summary" class="hidden" aria-live="polite">
      <h2>Dados encontrados</h2>
      <p class="peer-name" id="sum-name"></p>
      <p class="muted" id="sum-source"></p>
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

    <section id="placeholder"><p class="empty">Informe o ASN do vizinho e clique em <b>Buscar no IRR</b>.</p></section>
  </div>
</main>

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
  function syncVendorFields() {
    const junos = $("vendor").value === "junos";
    const useProfile = junos && meta && meta.profile && $("use_profile").checked;
    show($("profile-wrap"), junos && !!(meta && meta.profile));
    show($("role-wrap"), junos && !useProfile);
    if (meta && meta.profile) {
      const vlan = meta.profile.customer_id === "vlan" && sessionType() === "customer";
      $("community-label").textContent = vlan
        ? "VLAN do cliente (vira a community " + meta.profile.customer_base + ":<VLAN>)"
        : "Número da community do vizinho (opcional; vazio = automático)";
      $("community_id").required = vlan && useProfile;
      $("community_id").max = vlan ? 4094 : "";
    }
  }
  function syncTypeFields() {
    const t = sessionType();
    show($("export-wrap"), t === "customer");
    show($("default-wrap"), t === "upstream");
    syncVendorFields();
    if (lookup && lookup.suggested_max_prefix) {
      const s = lookup.suggested_max_prefix[t];
      $("max_prefix_v4").value = s.ipv4; $("max_prefix_v6").value = s.ipv6;
    }
  }

  async function init() {
    meta = await api("/api/meta");
    const d = saved();
    fillSelect($("session_type"), meta.session_types, d.session_type);
    fillSelect($("vendor"), meta.vendors, d.vendor);
    fillSelect($("export_mode"), meta.export_modes, "full");
    $("local_asn").value = d.local_asn || "";
    if (meta.profile) {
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
      show($("session-section"), true);
      show($("placeholder"), false);
      show($("result"), false);
      if (!$("peer_name").value || $("peer_name").dataset.auto === "1") {
        $("peer_name").value = (lookup.name || lookup.asn).replace(/[^A-Za-z0-9 ._-]/g, "").slice(0, 60);
        $("peer_name").dataset.auto = "1";
      }
      if (!$("short_name").value || $("short_name").dataset.auto === "1") {  // 1ª palavra do nome
        $("short_name").value = ((lookup.name || "").toUpperCase().match(/[A-Z0-9]+/) || [""])[0].slice(0, 24);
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
  $("use_profile").addEventListener("change", syncVendorFields);

  function renderSummary() {
    show($("summary"), true);
    $("sum-name").textContent = lookup.asn + (lookup.name ? " · " + lookup.name : "");
    $("sum-source").textContent = "Fonte: " + lookup.source;
    $("sum-asns").textContent = lookup.members.length.toLocaleString("pt-BR");
    $("sum-v4").textContent = lookup.prefixes_v4.length.toLocaleString("pt-BR");
    $("sum-v6").textContent = lookup.prefixes_v6.length.toLocaleString("pt-BR");
    const p = lookup.peeringdb || {};
    $("sum-pdb").textContent = (p.info_prefixes4 ?? "–") + " / " + (p.info_prefixes6 ?? "–");
    setList($("sum-warn"), lookup.warnings || []);
    const lists = ["ASNs (" + lookup.members.length + "):", lookup.members.join(" "), "",
                   "IPv4 (" + lookup.prefixes_v4.length + "):", ...lookup.prefixes_v4, "",
                   "IPv6 (" + lookup.prefixes_v6.length + "):", ...lookup.prefixes_v6];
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
      });
      $("result-title").textContent = r.session_name + " · " + r.vendor_name;
      $("config").textContent = r.config;
      setList($("gen-warn"), r.warnings || []);
      const items = (list) => (list || []).map((t) => { const li = document.createElement("li"); li.textContent = t; return li; });
      $("checklist").replaceChildren(...items(r.checklist));
      $("apply-steps").replaceChildren(...items(r.apply_steps));
      show($("result"), true);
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
})();
</script>
</body>
</html>
"""
