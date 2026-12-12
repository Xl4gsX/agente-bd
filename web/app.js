const state = {
  snapshot: null,
  sqlTab: "mysql",
  busy: false,
};

const SQL_TABS = [
  ["mysql", "MySQL"],
  ["postgresql", "PostgreSQL"],
  ["sqlite", "SQLite"],
  ["workbench", "MySQL Workbench (solo DDL)"],
];

function $(id) {
  return document.getElementById(id);
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function clear(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

function setMessage(text, kind) {
  const node = $("message");
  node.textContent = text || "";
  node.className = "message" + (kind ? " " + kind : "");
}

function setBusy(value) {
  state.busy = value;
  $("analyze").disabled = value;
  $("send-answers").disabled = value;
  $("export").disabled = value || !state.snapshot || !state.snapshot.entities.length;
}

async function api(path, options) {
  const config = Object.assign(
    { headers: { "Content-Type": "application/json" } },
    options || {}
  );
  const response = await fetch(path, config);
  const text = await response.text();
  let data = {};
  if (text) {
    try {
      data = JSON.parse(text);
    } catch (error) {
      throw new Error("El servidor devolvio una respuesta que no es JSON.");
    }
  }
  if (!response.ok) {
    throw new Error(data.error || "Error HTTP " + response.status);
  }
  return data;
}

async function analyze() {
  if (state.busy) return;
  const requirement = $("requirement").value.trim();
  if (!requirement) {
    setMessage("Escribe un requerimiento antes de analizar.", "error");
    return;
  }
  setBusy(true);
  setMessage("Analizando el requerimiento...");
  try {
    const snapshot = await api("/api/analyze", {
      method: "POST",
      body: JSON.stringify({
        requirement,
        use_llm: $("use-llm").checked,
      }),
    });
    localStorage.setItem("agente_bd_requirement", requirement);
    render(snapshot);
    setMessage("Analisis completado. Revisa las preguntas y los supuestos.", "ok");
  } catch (error) {
    setMessage(error.message, "error");
  } finally {
    setBusy(false);
  }
}

async function sendAnswers() {
  if (state.busy || !state.snapshot) return;
  const form = $("questions-form");
  const answers = {};
  Array.from(form.querySelectorAll("fieldset")).forEach((fieldset) => {
    const qid = fieldset.dataset.qid;
    const checked = Array.from(
      fieldset.querySelectorAll('input[type="radio"]')
    ).find((radio) => radio.checked);
    const textInput = fieldset.querySelector('input[type="text"]');
    const value = (textInput && textInput.value.trim()) || (checked ? checked.value : "");
    if (value) answers[qid] = value;
  });
  if (!Object.keys(answers).length) {
    setMessage("Selecciona o escribe al menos una respuesta.", "error");
    return;
  }
  setBusy(true);
  setMessage("Aplicando respuestas...");
  try {
    const snapshot = await api("/api/answers", {
      method: "POST",
      body: JSON.stringify({ answers }),
    });
    render(snapshot);
    setMessage("Respuestas aplicadas. El modelo se actualizo.", "ok");
  } catch (error) {
    setMessage(error.message, "error");
  } finally {
    setBusy(false);
  }
}

async function exportFiles() {
  if (state.busy || !state.snapshot) return;
  setBusy(true);
  setMessage("Generando archivos...");
  try {
    const data = await api("/api/export", { method: "POST", body: "{}" });
    renderDownloads(data);
    setMessage("Archivos generados en " + data.directory, "ok");
  } catch (error) {
    setMessage(error.message, "error");
  } finally {
    setBusy(false);
  }
}

async function resetSession() {
  if (state.busy) return;
  try {
    const snapshot = await api("/api/reset", { method: "POST", body: "{}" });
    state.snapshot = null;
    state.sqlTab = "mysql";
    $("requirement").value = "";
    localStorage.removeItem("agente_bd_requirement");
    render(snapshot);
    setMessage("Sesion reiniciada.", "ok");
  } catch (error) {
    setMessage(error.message, "error");
  }
}

async function askTutor() {
  const question = $("tutor-question").value.trim();
  if (!question) {
    setMessage("Escribe una pregunta para el tutor.", "error");
    return;
  }
  const answer = $("tutor-answer");
  answer.hidden = false;
  answer.textContent = "Consultando...";
  try {
    const data = await api("/api/explain", {
      method: "POST",
      body: JSON.stringify({ question }),
    });
    answer.textContent = data.answer || "Sin respuesta.";
  } catch (error) {
    answer.textContent = error.message;
  }
}

function render(snapshot) {
  state.snapshot = snapshot;
  const requirement = $("requirement");
  if (snapshot.requirement) requirement.value = snapshot.requirement;

  renderStatus(snapshot.llm);
  renderSummary(snapshot);
  renderQuestions(snapshot.questions || []);
  renderEntities(snapshot.entities || []);
  renderRelations(snapshot.relations || []);
  renderLogical(snapshot.logical || { tables: [] });
  renderSql(snapshot.sql || {});
  renderValidation(snapshot.validation || {});
  renderTrace(snapshot);
  $("tutor-panel").hidden = !snapshot.entities.length;
  $("export").disabled = !snapshot.entities.length;
  if (!snapshot.entities.length) {
    $("export-panel").hidden = true;
  }
}

function renderStatus(llm) {
  const node = $("llm-status");
  if (llm && llm.enabled) {
    node.textContent = "LLM: " + llm.provider + " / " + llm.model;
    node.classList.add("online");
  } else {
    node.textContent = "Modo local (reglas)";
    node.classList.remove("online");
  }
}

function renderSummary(snapshot) {
  const container = $("summary");
  clear(container);
  const stats = snapshot.stats || {};
  const summary = (snapshot.validation && snapshot.validation.summary) || {};
  const cards = [
    ["Entidades", stats.entities || 0],
    ["Relaciones", stats.relations || 0],
    ["Atributos", stats.attributes || 0],
    ["Reglas", stats.rules || 0],
    ["Supuestos", stats.assumptions || 0],
    ["Puntaje", (summary.total_score || 0) + " / 28"],
  ];
  cards.forEach(([label, value]) => {
    const card = el("div", "stat");
    card.appendChild(el("div", "value", value));
    card.appendChild(el("div", "label", label));
    container.appendChild(card);
  });
  container.hidden = false;
}

function renderQuestions(questions) {
  const panel = $("questions-panel");
  const form = $("questions-form");
  clear(form);
  if (!questions.length) {
    panel.hidden = true;
    return;
  }
  questions.forEach((question, index) => {
    const fieldset = el("fieldset");
    fieldset.dataset.qid = question.id;
    const legend = el("legend", null, question.text);
    fieldset.appendChild(legend);
    if (question.help) {
      fieldset.appendChild(el("p", "help", question.help));
    }
    if (question.options && question.options.length) {
      const options = el("div", "options");
      question.options.forEach((option) => {
        const label = el("label");
        const radio = document.createElement("input");
        radio.type = "radio";
        radio.name = "q_" + index;
        radio.value = option;
        label.appendChild(radio);
        label.appendChild(el("span", null, option));
        options.appendChild(label);
      });
      fieldset.appendChild(options);
    }
    const input = document.createElement("input");
    input.type = "text";
    input.placeholder = question.options && question.options.length
      ? "Otra respuesta (opcional)"
      : "Escribe tu respuesta";
    fieldset.appendChild(input);
    form.appendChild(fieldset);
  });
  panel.hidden = false;
}

function renderEntities(entities) {
  const container = $("entities");
  clear(container);
  if (!entities.length) {
    container.appendChild(el("p", "empty", "No se identificaron entidades."));
    return;
  }
  entities.forEach((entity) => {
    const card = el("div", "card");
    const head = el("div", "card-head");
    head.appendChild(el("strong", null, entity.name));
    const badges = el("div");
    if (entity.weak) badges.appendChild(el("span", "badge weak", "Debil"));
    if (entity.origin === "inferred") {
      badges.appendChild(el("span", "badge inferred", "Inferida"));
    }
    head.appendChild(badges);
    card.appendChild(head);

    if (!entity.attributes.length) {
      card.appendChild(el("p", "empty", "Sin atributos explicitos."));
    } else {
      const table = el("table");
      const thead = el("thead");
      const headRow = el("tr");
      ["Atributo", "Tipo", "Clave", "Origen"].forEach((text) => {
        headRow.appendChild(el("th", null, text));
      });
      thead.appendChild(headRow);
      table.appendChild(thead);
      const tbody = el("tbody");
      entity.attributes.forEach((attr) => {
        const row = el("tr");
        row.appendChild(el("td", null, attr.label));
        row.appendChild(el("td", null, attr.kind));
        row.appendChild(el("td", null, attr.pk ? "PK" : attr.multivalued ? "MV" : ""));
        row.appendChild(el("td", null, attr.origin));
        tbody.appendChild(row);
      });
      table.appendChild(tbody);
      card.appendChild(table);
    }
    container.appendChild(card);
  });
  $("model-panel").hidden = false;
}

function renderRelations(relations) {
  const container = $("relations");
  clear(container);
  if (!relations.length) {
    container.appendChild(el("p", "empty", "No se identificaron relaciones."));
    return;
  }
  const table = el("table");
  const thead = el("thead");
  const headRow = el("tr");
  ["Entidad A", "Cardinalidad", "Entidad B", "Etiqueta", "Origen"].forEach((text) => {
    headRow.appendChild(el("th", null, text));
  });
  thead.appendChild(headRow);
  table.appendChild(thead);
  const tbody = el("tbody");
  relations.forEach((relation) => {
    const row = el("tr");
    row.appendChild(el("td", null, relation.a_name));
    row.appendChild(el("td", null, relation.cardinality));
    row.appendChild(el("td", null, relation.b_name));
    row.appendChild(el("td", null, relation.label));
    const origin = relation.weak ? relation.origin + " (debil)" : relation.origin;
    row.appendChild(el("td", null, origin));
    tbody.appendChild(row);
  });
  table.appendChild(tbody);
  container.appendChild(table);
}

function renderLogical(logical) {
  const container = $("logical");
  clear(container);
  const tables = logical.tables || [];
  if (!tables.length) {
    container.appendChild(el("p", "empty", "No se generaron tablas."));
    $("logical-panel").hidden = false;
    return;
  }
  const cards = el("div", "cards");
  tables.forEach((table) => {
    const card = el("div", "card");
    const head = el("div", "card-head");
    head.appendChild(el("strong", null, table.name));
    const badges = el("div");
    badges.appendChild(el("span", "badge", table.source));
    if (table.origin === "inferred") {
      badges.appendChild(el("span", "badge inferred", "Inferida"));
    }
    head.appendChild(badges);
    card.appendChild(head);

    const html = el("table");
    const thead = el("thead");
    const headRow = el("tr");
    ["Columna", "Tipo", "PK", "FK", "Nulo"].forEach((text) => {
      headRow.appendChild(el("th", null, text));
    });
    thead.appendChild(headRow);
    html.appendChild(thead);
    const tbody = el("tbody");
    table.columns.forEach((column) => {
      const row = el("tr");
      row.appendChild(el("td", null, column.name));
      row.appendChild(el("td", null, column.kind));
      row.appendChild(el("td", null, column.pk ? "PK" : ""));
      const fk = column.fk_table ? column.fk_table + "." + column.fk_column : "";
      row.appendChild(el("td", null, fk));
      row.appendChild(el("td", null, column.nullable ? "Si" : "No"));
      tbody.appendChild(row);
    });
    html.appendChild(tbody);
    card.appendChild(html);
    container.appendChild(card);
  });
  container.appendChild(cards);
  $("logical-panel").hidden = false;
}

function renderSql(sql) {
  const panel = $("sql-panel");
  const tabs = $("sql-tabs");
  clear(tabs);
  const keys = SQL_TABS.filter(([key]) => sql[key]);
  if (!keys.length) {
    panel.hidden = true;
    return;
  }
  if (!sql[state.sqlTab]) state.sqlTab = keys[0][0];
  keys.forEach(([key, label]) => {
    const button = el("button", key === state.sqlTab ? "active" : "", label);
    button.type = "button";
    button.setAttribute("role", "tab");
    button.addEventListener("click", () => {
      state.sqlTab = key;
      renderSql(sql);
    });
    tabs.appendChild(button);
  });
  $("sql-code").textContent = sql[state.sqlTab] || "";
  panel.hidden = false;
}

function renderValidation(validation) {
  const panel = $("validation-panel");
  const summary = validation.summary;
  if (!summary) {
    panel.hidden = true;
    return;
  }
  const summaryContainer = $("validation-summary");
  clear(summaryContainer);
  const cards = [
    ["Errores", summary.errors || 0],
    ["Advertencias", summary.warnings || 0],
    ["Correctas", summary.ok || 0],
    ["SQL", summary.sql_ok ? "Ejecuta" : "Falla"],
    ["Puntaje", (summary.total_score || 0) + " / 28"],
  ];
  cards.forEach(([label, value]) => {
    const card = el("div", "stat");
    card.appendChild(el("div", "value", value));
    card.appendChild(el("div", "label", label));
    summaryContainer.appendChild(card);
  });

  const findings = $("findings");
  clear(findings);
  const list = el("div", "findings");
  (validation.findings || []).forEach((finding) => {
    const item = el("div", "finding " + (finding.level || "info"));
    item.appendChild(el("div", "level", finding.level));
    item.appendChild(el("div", null, finding.message));
    item.appendChild(el("div", "code", finding.code));
    list.appendChild(item);
  });
  findings.appendChild(list);

  const rubric = $("rubric");
  clear(rubric);
  const items = (validation.rubric && validation.rubric.items) || [];
  if (!items.length) {
    rubric.appendChild(el("p", "empty", "Sin rubrica."));
  } else {
    const table = el("table");
    const thead = el("thead");
    const headRow = el("tr");
    ["Criterio", "Puntaje", "Maximo", "Retroalimentacion"].forEach((text) => {
      headRow.appendChild(el("th", null, text));
    });
    thead.appendChild(headRow);
    table.appendChild(thead);
    const tbody = el("tbody");
    items.forEach((item) => {
      const row = el("tr");
      row.appendChild(el("td", null, item.label));
      row.appendChild(el("td", null, item.score));
      row.appendChild(el("td", null, item.max_score));
      row.appendChild(el("td", null, item.feedback));
      tbody.appendChild(row);
    });
    table.appendChild(tbody);
    rubric.appendChild(table);
    rubric.appendChild(
      el(
        "p",
        "hint",
        "Total estimado: " + validation.rubric.total + " / " + validation.rubric.max + ". " +
          (validation.rubric.note || "")
      )
    );
  }
  panel.hidden = false;
}

function renderTrace(snapshot) {
  const panel = $("trace-panel");
  const assumptions = $("assumptions");
  const trace = $("trace");
  clear(assumptions);
  clear(trace);

  if (!(snapshot.assumptions || []).length && !(snapshot.trace || []).length) {
    panel.hidden = true;
    return;
  }

  if ((snapshot.assumptions || []).length) {
    const list = el("ul", "list");
    snapshot.assumptions.forEach((item) => list.appendChild(el("li", null, item)));
    assumptions.appendChild(list);
  } else {
    assumptions.appendChild(el("p", "empty", "Sin supuestos."));
  }

  if ((snapshot.trace || []).length) {
    const list = el("ul", "list");
    snapshot.trace.forEach((entry) => {
      list.appendChild(
        el("li", null, "[" + entry.stage + "] " + entry.message + " (" + entry.origin + ")")
      );
    });
    trace.appendChild(list);
  } else {
    trace.appendChild(el("p", "empty", "Sin decisiones registradas."));
  }
  panel.hidden = false;
}

function renderDownloads(data) {
  const panel = $("export-panel");
  const container = $("downloads");
  clear(container);
  const files = data.files || {};
  const downloads = data.downloads || {};
  Object.keys(downloads).forEach((key) => {
    const link = document.createElement("a");
    link.href = downloads[key];
    link.textContent = key + ": " + (files[key] || "").split(/[\\/]/).pop();
    container.appendChild(link);
  });
  if (!container.firstChild) {
    container.appendChild(el("p", "empty", "No se generaron archivos."));
  }
  panel.hidden = false;
}

async function init() {
  $("analyze").addEventListener("click", analyze);
  $("send-answers").addEventListener("click", sendAnswers);
  $("export").addEventListener("click", exportFiles);
  $("reset").addEventListener("click", resetSession);
  $("ask").addEventListener("click", askTutor);
  $("tutor-question").addEventListener("keydown", (event) => {
    if (event.key === "Enter") askTutor();
  });

  const saved = localStorage.getItem("agente_bd_requirement");
  if (saved) $("requirement").value = saved;

  try {
    const health = await api("/api/health");
    renderStatus(health.llm || {});
  } catch (error) {
    setMessage("No se pudo contactar al servidor: " + error.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", init);
