"use strict";
// Estado aislado por proyecto para evitar que un análisis se mezcle al cambiar de proyecto.
const estadoGeminiPorProyecto = {};
let configGemini = null;
let cargandoConfigGemini = false;

function estadoGeminiActual(pid = typeof proyectoAbierto === "number" ? proyectoAbierto : 0) {
  if (!estadoGeminiPorProyecto[pid]) {
    estadoGeminiPorProyecto[pid] = {
      archivo: null,
      documentoId: "",
      resultado: null,
      historial: null,
      cargandoHistorial: false,
      procesando: false,
      consentimiento: false,
      estado: "No se envió ningún archivo.",
    };
  }
  return estadoGeminiPorProyecto[pid];
}

async function asegurarConfigGemini() {
  if (configGemini || cargandoConfigGemini) return;
  cargandoConfigGemini = true;
  try {
    configGemini = await api("gemini/configuracion");
    refrescarPanelGemini();
  } catch (err) {
    configGemini = { configurado: false, motivo: err.message || "No se pudo consultar el estado de Gemini." };
    refrescarPanelGemini();
  } finally {
    cargandoConfigGemini = false;
  }
}

async function cargarHistorialGemini(pid, forzar = false) {
  if (!pid) return;
  const s = estadoGeminiActual(pid);
  if (s.cargandoHistorial || (s.historial !== null && !forzar)) return;
  s.cargandoHistorial = true;
  try {
    s.historial = await api(`gemini/proyectos/${pid}`);
    if (proyectoAbierto === pid) refrescarPanelGemini();
  } catch (err) {
    s.historial = [];
    s.estado = err.message || "No se pudo cargar el historial de Gemini.";
  } finally {
    s.cargandoHistorial = false;
  }
}

function refrescarPanelGemini() {
  const cont = document.getElementById("gemini-panel-raiz");
  if (cont) cont.outerHTML = vistaGeminiPlanos();
}

function vistaGeminiPlanos() {
  const pid = typeof proyectoAbierto === "number" ? proyectoAbierto : 0;
  const s = estadoGeminiActual(pid);
  if (!configGemini && !cargandoConfigGemini) asegurarConfigGemini();
  if (pid && s.historial === null && !s.cargandoHistorial) cargarHistorialGemini(pid);

  const listo = Boolean(configGemini?.configurado);
  const avisoConfig = !configGemini
    ? `<p class="suave">Verificando disponibilidad de Gemini…</p>`
    : listo
      ? `<p class="suave">Disponible · modelo ${esc(configGemini.modelo)} · límite ${esc(configGemini.tamano_max_mb)} MB.</p>`
      : `<p class="aviso"><strong>Gemini no está listo:</strong> ${esc(configGemini.motivo)}</p>`;

  const docs = (typeof proyectoDatos === "object" && proyectoDatos?.documentos) || [];
  const opcionesDoc = `<option value="">(Subir archivo nuevo)</option>` + docs
    .filter((d) => d.estado === "activo")
    .map((d) => `<option value="${d.id}" ${String(d.id) === String(s.documentoId) ? "selected" : ""}>${esc(d.nombre_original)} (v${esc(d.version_documento)})</option>`)
    .join("");
  const archivoInfo = `<span class="suave gemini-archivo-info">${s.archivo ? `Archivo listo: ${esc(s.archivo.name)}` : ""}</span>`;
  const tieneFuente = Boolean(s.documentoId || s.archivo);
  const disabled = s.procesando || !listo || !tieneFuente || !s.consentimiento ? "disabled" : "";

  const historialHtml = renderHistorialGemini(s.historial || [], s.resultado?.id);
  const resultadoActual = s.resultado ? renderResultadoGemini(s.resultado) : "";

  return `<section id="gemini-panel-raiz" class="panel relleno gemini-panel">
    <h2>Interpretar plano con Gemini</h2>
    <p class="suave">Elegí un documento del proyecto o subí un archivo puntual para identificar vistas, cotas y componentes. El archivo se envía a Google y requiere tu autorización.</p>
    ${avisoConfig}
    <div class="gemini-controles">
      <label>Documento del proyecto (compara contra lectura local)
        <select id="gemini-documento">${opcionesDoc}</select>
      </label>
      <label>O subir archivo nuevo
        <input id="gemini-archivo" type="file" accept=".pdf,.png,.jpg,.jpeg,.webp,application/pdf,image/png,image/jpeg,image/webp" ${s.documentoId ? "disabled" : ""}>
        ${archivoInfo}
      </label>
      <label class="gemini-consentimiento">
        <input id="gemini-consentimiento" type="checkbox" ${s.consentimiento ? "checked" : ""}>
        Acepto enviar el archivo seleccionado a Google Gemini.
      </label>
      <button id="gemini-analizar" type="button" class="principal" ${disabled}>Analizar plano</button>
    </div>
    <p id="gemini-estado" class="suave" role="status">${esc(s.estado)}</p>
    <div id="gemini-resultado">${resultadoActual}</div>
    ${historialHtml}
  </section>`;
}

function renderHistorialGemini(lista, excluirId = null) {
  const filtrada = excluirId ? lista.filter((r) => r.id !== excluirId) : lista;
  if (!filtrada.length) return "";
  const items = filtrada.map((r) => {
    const res = r.resumen_revision || {};
    const titulo = `${esc(r.nombre_archivo)} · ${esc(r.modelo)} · ${esc(r.creado.replace("T", " "))}`;
    const meta = r.documento_id ? `Vinculado a doc #${esc(r.documento_id)}` : "Archivo puntual";
    const resumen = `${res.confirmadas || 0} conf. · ${res.corregidas || 0} corr. · ${res.descartadas || 0} desc. · ${res.pendientes || 0} pend.`;
    return `<details class="gemini-hist-item">
      <summary>${titulo} <span class="suave">(${meta} · ${resumen})</span></summary>
      ${renderResultadoGemini(r)}
    </details>`;
  }).join("");
  return `<div class="gemini-historial"><h3>Interpretaciones guardadas</h3>${items}</div>`;
}

function badgeComparacion(comp) {
  if (!comp) return "";
  if (comp.estado === "coincide") return `<span class="etiqueta leido">Coincide (${esc(comp.valor_local_mm)} mm)</span>`;
  if (comp.estado === "difiere") return `<span class="etiqueta supuesto">Difiere (local: ${esc(comp.valor_local_mm)} mm)</span>`;
  return `<span class="suave">Sin cota local</span>`;
}

function renderAplicarEditor(r) {
  if (!r.id) return "";
  const revs = r.revisiones || {};
  const generales = ["ancho_mm", "alto_mm", "profundidad_mm"].filter(
    (k) => revs[k] && (revs[k].decision === "confirmar" || revs[k].decision === "corregir") && revs[k].valor_confirmado_mm != null
  );
  if (!generales.length) return "";
  const insts = ((typeof proyectoDatos === "object" && proyectoDatos?.instancias) || [])
    .filter((i) => i.estado !== "fusionada" && i.estado !== "descartada" && i.origen_geometria);
  if (!insts.length) {
    return `<p class="suave">Hay ${generales.length} medida(s) general(es) revisada(s), pero todavía no hay muebles con geometría en este proyecto para aplicarlas.</p>`;
  }
  const opciones = insts.map((i) => `<option value="${i.id}">${esc(i.nombre || "Mueble #" + i.id)}</option>`).join("");
  const resumen = generales.map((k) => `${esc(k)}: ${esc(revs[k].valor_confirmado_mm)} mm`).join(" · ");
  return `<div class="gemini-aplicar">
    <p class="suave"><strong>Aplicar al editor 2D:</strong> ${resumen}</p>
    <div class="linea">
      <label>Mueble destino<select data-gem-inst="${r.id}">${opciones}</select></label>
      <button type="button" class="principal" data-gem-aplicar="${r.id}">Aplicar revisadas al editor</button>
    </div>
  </div>`;
}

function renderMedidasRevision(r) {
  const pendientes = Array.isArray(r.medidas_pendientes) ? r.medidas_pendientes : [];
  if (!pendientes.length) return `<p class="suave">No hay medidas propuestas.</p>`;
  const comps = {};
  ((r.comparacion && r.comparacion.medidas) || []).forEach((c) => { comps[c.campo] = c; });
  const revs = r.revisiones || {};
  const editable = Boolean(r.id);
  const filas = pendientes.map((m) => {
    const rev = revs[m.campo];
    const valorIA = m.valor_mm == null ? "Sin identificar" : `${esc(m.valor_mm)} mm`;
    const estadoTxt = rev
      ? `<strong>${esc(rev.decision)}</strong>${rev.valor_confirmado_mm != null ? ` · ${esc(rev.valor_confirmado_mm)} mm` : ""}${rev.motivo ? `<br><span class="suave">${esc(rev.motivo)}</span>` : ""}`
      : `<span class="suave">Pendiente</span>`;
    const acciones = editable
      ? `<span class="gemini-acciones">
          ${m.valor_mm != null ? `<button type="button" class="chico" data-gem-rev="confirmar" data-gem-id="${r.id}" data-gem-campo="${esc(m.campo)}">Confirmar</button>` : ""}
          <button type="button" class="chico" data-gem-rev="corregir" data-gem-id="${r.id}" data-gem-campo="${esc(m.campo)}" data-gem-val="${m.valor_mm ?? ""}">Corregir</button>
          <button type="button" class="chico" data-gem-rev="descartar" data-gem-id="${r.id}" data-gem-campo="${esc(m.campo)}">Descartar</button>
        </span>`
      : "";
    return `<tr>
      <td>${esc(m.campo)}</td>
      <td>${valorIA}</td>
      <td>${r.comparacion?.vinculado ? badgeComparacion(comps[m.campo]) : `<span class="suave">—</span>`}</td>
      <td>${estadoTxt}</td>
      ${editable ? `<td>${acciones}</td>` : ""}
    </tr>`;
  }).join("");
  return `<div class="scroll"><table>
    <thead><tr><th>Campo</th><th>Propuesta IA</th><th>Comparación local</th><th>Revisión</th>${editable ? "<th>Acciones</th>" : ""}</tr></thead>
    <tbody>${filas}</tbody>
  </table></div>`;
}

function renderResultadoGemini(r) {
  const d = r.interpretacion || {};
  const dims = d.dimensiones_generales || {};
  const mm = (v) => (v == null ? "Sin identificar" : `${esc(v)} mm`);
  const pendientes = Array.isArray(r.medidas_pendientes) ? r.medidas_pendientes : [];
  const identificadas = pendientes.filter((m) => m.valor_mm != null).length;
  const vistas = (d.vistas || [])
    .map((v) => {
      const codigo = v.codigo_mueble ? ` · código ${esc(v.codigo_mueble)}` : "";
      return `<li>${esc(v.tipo)}${codigo} · página ${esc(v.pagina)} · ${esc(v.evidencia)}</li>`;
    })
    .join("");
  const filas = (d.componentes || [])
    .map((c) => `<tr>
      <td>${esc(c.nombre)}</td>
      <td>${esc(c.tipo)}</td>
      <td>${c.cantidad == null ? "?" : esc(c.cantidad)}</td>
      <td>${mm(c.ancho_mm)}</td>
      <td>${mm(c.alto_mm)}</td>
      <td>${mm(c.profundidad_mm)}</td>
      <td>${mm(c.espesor_mm)}</td>
      <td>${esc(c.evidencia || "")}</td>
    </tr>`)
    .join("");
  const listaSimple = (items, vacio) =>
    items && items.length ? items.map((x) => `<li>${esc(x)}</li>`).join("") : `<li class="suave">${vacio}</li>`;
  const compResumen = r.comparacion?.vinculado
    ? `<p class="suave">Comparado con lectura local: ${esc(r.comparacion.medidas_deterministas)} medidas y ${esc(r.comparacion.vistas_deterministas)} vistas (tolerancia ±${esc(r.comparacion.tolerancia_mm)} mm).${(r.comparacion.vistas_solo_ia || []).length ? ` Vistas solo en IA: ${r.comparacion.vistas_solo_ia.map((v) => esc(`${v.tipo} pág. ${v.pagina}`)).join(", ")}.` : ""}</p>`
    : "";
  return `<div class="gemini-resumen">
    <p><strong>Tipo:</strong> ${esc(d.tipo_mueble || "Sin identificar")} · <strong>Unidad:</strong> ${esc(d.unidad_medida || "desconocida")} · <strong>Medidas propuestas:</strong> ${identificadas} de ${pendientes.length}</p>
    ${compResumen}
    <h3>Dimensiones generales propuestas</h3>
    <dl>
      <dt>Ancho</dt><dd>${mm(dims.ancho_mm)}</dd>
      <dt>Alto</dt><dd>${mm(dims.alto_mm)}</dd>
      <dt>Profundidad</dt><dd>${mm(dims.profundidad_mm)}</dd>
    </dl>
    <h3>Revisión y comparación de medidas</h3>
    ${renderMedidasRevision(r)}
    ${renderAplicarEditor(r)}
    <h3>Vistas</h3>
    <ul>${vistas || '<li class="suave">No se identificaron vistas.</li>'}</ul>
    <h3>Componentes</h3>
    <div class="scroll">
      <table>
        <thead><tr><th>Componente</th><th>Tipo</th><th>Cant.</th><th>Ancho</th><th>Alto</th><th>Prof.</th><th>Espesor</th><th>Evidencia</th></tr></thead>
        <tbody>${filas || '<tr><td colspan="8">No se identificaron componentes.</td></tr>'}</tbody>
      </table>
    </div>
    <h3>Advertencias</h3>
    <ul>${listaSimple(d.advertencias, "Sin advertencias.")}</ul>
    <h3>Datos por confirmar</h3>
    <ul>${listaSimple(d.preguntas, "Sin preguntas.")}</ul>
    <p class="aviso"><strong>Pendiente de revisión.</strong> Son propuestas de IA (${esc(r.proveedor || "gemini")} · ${esc(r.modelo || "")}). La propuesta original nunca se sobrescribe ni genera despiece u orden de fabricación.</p>
  </div>`;
}

function actualizarBotonGemini() {
  const b = document.getElementById("gemini-analizar");
  if (!b) return;
  const s = estadoGeminiActual();
  const listo = Boolean(configGemini?.configurado);
  b.disabled = s.procesando || !listo || !(s.documentoId || s.archivo) || !s.consentimiento;
}

document.addEventListener("change", (e) => {
  if (e.target.id === "gemini-documento") {
    const s = estadoGeminiActual();
    s.documentoId = e.target.value;
    s.archivo = null;
    s.resultado = null;
    s.consentimiento = false;
    s.estado = s.documentoId ? `Documento #${s.documentoId} seleccionado. Todavía no se envió.` : "No se envió ningún archivo.";
    refrescarPanelGemini();
    return;
  }
  if (e.target.id === "gemini-archivo") {
    const s = estadoGeminiActual();
    s.archivo = e.target.files?.[0] || null;
    s.resultado = null;
    s.consentimiento = false;
    s.estado = s.archivo ? `${s.archivo.name} seleccionado. Todavía no se envió.` : "No se envió ningún archivo.";
    const chk = document.getElementById("gemini-consentimiento");
    if (chk) chk.checked = false;
    const out = document.getElementById("gemini-resultado");
    if (out) out.innerHTML = "";
    const status = document.getElementById("gemini-estado");
    if (status) status.textContent = s.estado;
    const info = document.querySelector(".gemini-archivo-info");
    if (info) info.textContent = s.archivo ? `Archivo listo: ${s.archivo.name}` : "";
    actualizarBotonGemini();
  }
  if (e.target.id === "gemini-consentimiento") {
    estadoGeminiActual().consentimiento = Boolean(e.target.checked);
    actualizarBotonGemini();
  }
});

document.addEventListener("click", async (e) => {
  const aplicarBtn = e.target.closest("[data-gem-aplicar]");
  if (aplicarBtn) {
    const id = Number(aplicarBtn.dataset.gemAplicar);
    const sel = document.querySelector(`[data-gem-inst="${id}"]`);
    const instanciaId = sel ? Number(sel.value) : 0;
    if (!instanciaId) return;
    if (!window.confirm("¿Aplicar las medidas generales confirmadas/corregidas al editor 2D? Esto creará una revisión nueva de la receta.")) return;
    try {
      const res = await api(`gemini/interpretaciones/${id}/aplicar-editor`, { instancia_id: instanciaId });
      if (typeof cargarProyectoDatos === "function") await cargarProyectoDatos();
      avisar(`Medidas aplicadas al editor (revisión v${res.version}).`, "ok");
    } catch (err) {
      avisar(err.message || "No se pudieron aplicar las medidas al editor.");
    }
    return;
  }

  const revBtn = e.target.closest("[data-gem-rev]");
  if (revBtn) {
    const decision = revBtn.dataset.gemRev;
    const id = Number(revBtn.dataset.gemId);
    const campo = revBtn.dataset.gemCampo;
    const payload = { campo, decision };
    if (decision === "corregir") {
      const nuevoVal = window.prompt(`Nuevo valor en mm para ${campo}:`, revBtn.dataset.gemVal || "");
      if (nuevoVal === null) return;
      const motivo = window.prompt(`Motivo de la corrección para ${campo}:`, "");
      if (motivo === null) return;
      payload.valor_mm = nuevoVal;
      payload.motivo = motivo;
    } else if (decision === "descartar") {
      const motivo = window.prompt(`Motivo (opcional) para descartar ${campo}:`, "");
      if (motivo === null) return;
      payload.motivo = motivo;
    }
    const pid = typeof proyectoAbierto === "number" ? proyectoAbierto : 0;
    try {
      const actualizada = await api(`gemini/interpretaciones/${id}/revisar`, payload);
      const s = estadoGeminiActual(pid);
      if (s.resultado && s.resultado.id === id) s.resultado = actualizada;
      if (Array.isArray(s.historial)) {
        const idx = s.historial.findIndex((x) => x.id === id);
        if (idx >= 0) s.historial[idx] = actualizada;
      }
      if (proyectoAbierto === pid) refrescarPanelGemini();
      avisar("Decisión de revisión guardada.", "ok");
    } catch (err) {
      avisar(err.message || "No se pudo guardar la revisión.");
    }
    return;
  }

  if (e.target.id !== "gemini-analizar") return;
  const pid = typeof proyectoAbierto === "number" ? proyectoAbierto : 0;
  const s = estadoGeminiActual(pid);
  if (s.procesando || !configGemini?.configurado || !(s.documentoId || s.archivo) || !s.consentimiento) return;
  const payload = { consentimiento: true };
  if (pid) payload.proyecto_id = pid;
  if (s.documentoId) {
    payload.documento_id = Number(s.documentoId);
  } else {
    const maxBytes = (configGemini.tamano_max_mb || 15) * 1024 * 1024;
    if (s.archivo.size > maxBytes) {
      s.estado = `El archivo supera el límite de ${configGemini.tamano_max_mb || 15} MB.`;
      const status = document.getElementById("gemini-estado");
      if (status) status.textContent = s.estado;
      return;
    }
  }
  s.procesando = true;
  s.estado = "Enviando el archivo a Google Gemini y analizando…";
  actualizarBotonGemini();
  const statusEl = document.getElementById("gemini-estado");
  if (statusEl) statusEl.textContent = s.estado;
  try {
    if (!s.documentoId) {
      const archivo = s.archivo;
      payload.nombre = archivo.name;
      payload.contenido = await new Promise((resolve, reject) => {
        const rd = new FileReader();
        rd.onerror = () => reject(new Error("No se pudo leer el archivo."));
        rd.onload = () => resolve(String(rd.result).split(",")[1] || "");
        rd.readAsDataURL(archivo);
      });
    }
    const res = await api("gemini/interpretar", payload);
    s.resultado = res;
    s.estado = `Análisis guardado (${res.proveedor} · ${res.modelo}). Pendiente de revisión.`;
    if (res.id) {
      s.historial = [res, ...(Array.isArray(s.historial) ? s.historial.filter((x) => x.id !== res.id) : [])];
    }
    if (proyectoAbierto === pid) refrescarPanelGemini();
  } catch (err) {
    s.estado = err.message || "No se pudo analizar el plano.";
    if (proyectoAbierto === pid) {
      const st = document.getElementById("gemini-estado");
      if (st) st.textContent = s.estado;
    }
  } finally {
    s.procesando = false;
    if (proyectoAbierto === pid) actualizarBotonGemini();
  }
});
