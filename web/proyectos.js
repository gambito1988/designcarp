"use strict";
// Proyectos (MuebleIA): subir planos agrupados por obra, revisar lo que el programa reconoció
// y decidir —siempre una persona, nunca el programa solo— si dos muebles son el mismo.
let proyectos = null, proyectoAbierto = null, proyectoDatos = null, cargandoProyectos = false;
const lecturas = {}; // documento_id -> lo leído (se pide al abrir "Ver lo leído")
const recetasAbiertas = {}; // receta_version_id -> receta con sus problemas (se pide al abrir "Ver receta")

async function cargarProyectos() {
  try { proyectos = await api("incremental/proyectos"); avisar(""); dibujar(); }
  catch (x) { avisar(x.message); }
}

async function cargarProyectoDatos() {
  try {
    const [documentos, instancias, reglas, ambientes, eventos, ocr, hallazgos, arbol] = await Promise.all([
      api(`incremental/proyectos/${proyectoAbierto}/documentos`),
      api(`incremental/proyectos/${proyectoAbierto}/instancias`),
      api(`incremental/proyectos/${proyectoAbierto}/reglas`),
      api(`incremental/proyectos/${proyectoAbierto}/ambientes`),
      api(`incremental/proyectos/${proyectoAbierto}/eventos`),
      api("incremental/ocr"),
      api(`incremental/proyectos/${proyectoAbierto}/hallazgos`),
      api(`incremental/proyectos/${proyectoAbierto}/arbol`),
    ]);
    proyectoDatos = { documentos, instancias, reglas, ambientes, eventos, ocr, hallazgos, arbol };
    for (const id of Object.keys(lecturas)) delete lecturas[id];
    await Promise.all(Object.keys(recetasAbiertas).map(async (id) => { recetasAbiertas[id] = await api(`incremental/recetas/${id}`); }));
    avisar(""); dibujar();
  } catch (x) { avisar(x.message); }
}

async function recargarLectura(documento) {
  await cargarProyectoDatos();
  lecturas[documento] = await api(`incremental/documentos/${documento}/lectura`);
  dibujar();
}

function vistaProyectos() {
  if (proyectos === null) {
    if (!cargandoProyectos) { cargandoProyectos = true; cargarProyectos().finally(() => { cargandoProyectos = false; }); }
    return "<p>Cargando…</p>";
  }
  if (proyectoAbierto && ordenAbierta) return vistaOrden();
  if (proyectoAbierto && editorAbierto) return vistaEditor();
  if (proyectoAbierto && asistenteAbierto) return vistaAsistente();
  if (proyectoAbierto) return proyectoDatos ? vistaProyecto() : "<p>Cargando…</p>";
  return `<form data-incrruta="nuevo-proyecto">${campo("nombre", "Nombre del proyecto u obra")}<button class="principal">Crear proyecto</button></form>` +
    tabla(["Proyecto", "Planos", "Muebles", "Pendientes de revisar", ""], proyectos.map((p) => `<tr>
      <td>${esc(p.nombre)}</td><td>${p.documentos}</td><td>${p.instancias}</td>
      <td>${p.pendientes ? `<span class="rojo">${p.pendientes}</span>` : "0"}</td>
      <td>${boton("abrirproyecto", p.id, "Abrir")}</td></tr>`), "Todavía no creaste ningún proyecto.");
}

function vistaDocumentos(documentos) {
  const opciones = documentos.map((d) => `<option value="${d.id}">${esc(d.nombre_original)} (v${d.version_documento})</option>`).join("");
  const subir = `<div class="panel-form"><label>Subir un plano a este proyecto (PDF, JPG o PNG)<input type="file" id="pdf-proyecto" accept="application/pdf,image/png,image/jpeg"></label>
    ${documentos.length ? `<label>¿Es una versión nueva de un plano ya subido?<select id="reemplaza-documento">
      <option value="">No, es un plano nuevo</option>${opciones}</select></label>` : ""}</div>`;
  return subir + tabla(["Plano", "Versión", "Estado", ""], documentos.map((d) => `<tr>
    <td>${esc(d.nombre_original)}${d.formato_original && d.formato_original !== "pdf" ? ` <span class="suave">(imagen ${esc(d.formato_original.toUpperCase())}, sin cotas legibles)</span>` : ""}${d.historial.length > 1 ? ` <span class="suave">(${d.historial.length} versiones)</span>` : ""}</td>
    <td>v${d.version_documento}</td><td>${d.estado === "superado" ? "superado por una versión nueva" : d.estado}</td>
    <td>${d.estado === "activo" ? boton("procesardoc", d.id, "Procesar / reprocesar") : ""}
      ${boton("verlectura", d.id, lecturas[d.id] ? "Ocultar lo leído" : "Ver lo leído")}</td></tr>
    ${lecturas[d.id] ? `<tr><td colspan="4">${vistaLectura(lecturas[d.id])}</td></tr>` : ""}`),
    "Todavía no subiste ningún plano a este proyecto.");
}

const TIPO_PAGINA = { vectorial: "Vectorial (dibujo y texto digital)", escaneada: "Escaneada (imagen)",
  mixta: "Mixta (dibujo/texto con imágenes)", vacia: "Vacía", "": "Sin leer todavía" };
const FUENTE = { EXPLICIT: "Texto del PDF", OCR: "OCR", VECTOR_DERIVED: "Dibujo", AI_INFERRED: "IA",
  CALCULATED: "Calculada", USER_CONFIRMED: "Confirmada a mano" };
const ORIGEN_UNIDAD = { explicita: "escrita", convencion: "metros por convención", rotulo: "declarada en la hoja",
  dibujo: "del dibujo" };

function estadoOcr(o) {
  if (!o || !o.estado || o.estado === "no_necesario") return "No hacía falta";
  if (o.estado === "aplicado") return `${esc(o.version || o.motor)} · ${o.palabras} palabras` +
    (o.confianza_media !== null ? ` · confianza media ${o.confianza_media}` : "");
  return o.estado === "error" ? "Falló" : "No disponible";
}

const TIPO_VISTA = { planta: "Planta", frente: "Frente", lateral: "Lateral", seccion: "Corte / sección",
  interior: "Interior", detalle: "Detalle", planilla: "Planilla", otra: "Otra", desconocida: "Sin identificar" };
const LIMITES = { dibujo: "del dibujo", rotulo: "solo el rótulo (sin límites)", pagina: "toda la hoja" };

function nombreVista(v) {
  return `pág. ${v.pagina} · ${esc(TIPO_VISTA[v.tipo] || v.tipo)}${v.codigo ? ` ${esc(v.codigo)}` : ""}` +
    (v.rotulo ? ` <span class="suave">«${esc(v.rotulo)}»</span>` : "");
}

function vistaVistas(l) {
  const porId = Object.fromEntries(l.vistas.map((v) => [v.id, v]));
  const opciones = (v) => l.tipos_vista.map((t) => `<option value="${t}"${t === v.tipo ? " selected" : ""}>${esc(TIPO_VISTA[t] || t)}</option>`).join("");
  const filas = l.vistas.map((v) => `<tr><td>${v.pagina}</td>
    <td><form data-incrruta="vista/${v.id}/${l.documento.id}" class="en-fila">
      <select name="tipo">${opciones(v)}</select>
      <input name="codigo" value="${esc(v.codigo)}" placeholder="código" size="6">
      <button>Corregir</button></form>
      ${v.tipo !== v.tipo_detectado || v.codigo !== v.codigo_detectado ? `<span class="suave">leído: ${esc(TIPO_VISTA[v.tipo_detectado] || v.tipo_detectado)}${v.codigo_detectado ? ` ${esc(v.codigo_detectado)}` : ""}</span>` : ""}</td>
    <td>${v.rotulo ? `«${esc(v.rotulo)}»` : "—"}</td>
    <td>${v.escala_denominador ? `1:${v.escala_denominador} <span class="suave">${v.escala_origen === "hoja" ? "(de la hoja)" : ""}</span>` : "—"}</td>
    <td>${v.cotas}</td><td>${esc(LIMITES[v.limites] || v.limites)}${v.compartida ? ` <span class="rojo">compartidos</span>` : ""}</td>
    <td>${v.confianza}</td>
    <td>${esc(v.estado_revision)} ${v.estado_revision === "pendiente" ? boton("confirmarvista", `${v.id}/${l.documento.id}`, "Está bien") : ""}</td></tr>`);
  const asociaciones = l.asociaciones.map((a) => `<li>${nombreVista(porId[a.vista_a_id])} y ${nombreVista(porId[a.vista_b_id])}
      <span class="etiqueta ${a.estado_revision === "confirmada" ? "leido" : "supuesto"}">${esc(a.estado_revision)}</span>
      <span class="suave">puntaje ${a.puntaje}</span><br>
      ${a.a_favor.length ? `<span>A favor: ${esc(a.a_favor.join("; "))}.</span>` : ""}
      ${a.en_contra.length ? `<span class="rojo">En contra: ${esc(a.en_contra.join("; "))}.</span>` : ""}
      ${a.motivo ? `<span class="suave">Motivo: ${esc(a.motivo)}</span>` : ""}<br>
      ${a.estado_revision !== "confirmada" ? boton("confirmarasociacion", `${a.id}/${l.documento.id}`, "Sí, son del mismo mueble") : ""}
      ${a.estado_revision !== "rechazada" ? boton("rechazarasociacion", `${a.id}/${l.documento.id}`, "No, son muebles distintos") : ""}</li>`).join("");
  const grupos = l.grupos.map((g, n) => `<li>Mueble ${n + 1}: ${g.map((id) => nombreVista(porId[id])).join(", ")}</li>`).join("");
  return `<h3>Vistas (${l.vistas.length})</h3>` +
    tabla(["Pág.", "Tipo y código", "Rótulo", "Escala", "Cotas", "Límites", "Confianza", "Revisión"], filas,
      "No se separaron vistas: procesá el plano de nuevo si es de antes de esta versión.") +
    `<h3>Vistas que parecen del mismo mueble</h3>` +
    (asociaciones ? `<ul>${asociaciones}</ul>` : `<p class="suave">No hay vistas para asociar en este plano.</p>`) +
    (grupos ? `<p>Agrupadas (pendiente de revisar lo que no está confirmado):</p><ul>${grupos}</ul>` : "") +
    `<p class="suave">El programa propone; ninguna asociación se aplica sola. La escala se muestra pero no se usa para medir.</p>`;
}

function vistaLectura(l) {
  const paginas = tabla(["Página", "Tipo", "OCR", "Escala", "Avisos"], l.paginas.map((p) => `<tr>
    <td>${p.numero}</td><td>${esc(TIPO_PAGINA[p.tipo_contenido] ?? p.tipo_contenido)}</td><td>${estadoOcr(p.ocr)}</td>
    <td>${p.escalas.map((e) => `1:${e.denominador}`).join(", ") || "—"}</td>
    <td>${p.avisos.map((a) => `<span class="${a.nivel === "BLOCKER" ? "rojo" : "suave"}">${esc(a.texto)}</span>`).join("<br>") || "—"}</td></tr>`),
    "Todavía no se procesó: apretá Procesar.");
  const medidas = tabla(["Pág.", "En el plano", "Valor (mm)", "Unidad", "Fuente", "Confianza", "Revisión"],
    l.medidas.map((m) => `<tr><td>${m.pagina}</td><td>«${esc(m.texto_original)}»${m.nombre !== "cota" ? ` <span class="suave">(${esc(m.nombre)})</span>` : ""}</td>
      <td>${m.valor_mm === null ? `<span class="rojo">a decidir</span>` : esc(String(m.valor_mm).replace(".", ","))}</td>
      <td>${m.unidad_original ? esc(m.unidad_original) : "?"} <span class="suave">${esc(ORIGEN_UNIDAD[m.unidad_origen] || m.unidad_origen)}</span></td>
      <td>${esc(FUENTE[m.tipo_fuente] || m.tipo_fuente)}</td><td>${m.confianza}</td><td>${esc(m.estado_revision)}</td></tr>`),
    "No se encontraron medidas escritas en este plano.");
  return `<div class="panel relleno"><h3>Páginas</h3>${paginas}${vistaVistas(l)}<h3>Medidas encontradas (${l.medidas.length})</h3>${medidas}
    <p class="suave">Toda medida queda pendiente de revisión: la confianza indica qué tan clara fue la lectura, no que la medida sea correcta.</p></div>`;
}

function vistaReglas(reglas) {
  return `<details><summary class="boton">Reglas constructivas de este proyecto (${reglas.sin_confirmar} sin confirmar)</summary>
    ${formReglas(reglas, proyectoAbierto)}</details>`;
}

function vistaAmbientes(ambientes) {
  return `<details><summary class="boton">Ambientes de este proyecto (${ambientes.length})</summary>
    <form data-incrruta="ambiente/${proyectoAbierto}">
      ${campo("nombre", "Nombre (por ejemplo: Cocina, Dormitorio principal)")}
      ${campo("codigo_ubicacion", "Código o ubicación en el plano (opcional)", "", "")}
      <button class="principal">Agregar ambiente</button></form>
    ${tabla(["Ambiente", "Código", "Muebles"], ambientes.map((a) =>
      `<tr><td>${esc(a.nombre)}</td><td>${esc(a.codigo_ubicacion)}</td><td>${a.muebles}</td></tr>`),
      "Todavía no cargaste ambientes. Sirven para distinguir dos muebles iguales en lugares distintos.")}</details>`;
}

function selectorAmbiente(i, ambientes) {
  const sugeridos = i.ambientes_sugeridos.length
    ? ` <span class="suave">El plano menciona: ${esc(i.ambientes_sugeridos.join(", "))} (es una pista, confirmalo)</span>` : "";
  if (!ambientes.length) return `<p class="suave">Sin ambiente: cargá los ambientes del proyecto para asignarlo.${sugeridos}</p>`;
  const opciones = ambientes.map((a) => `<option value="${a.id}"${a.id === i.ambiente_id ? " selected" : ""}>${esc(a.nombre)}</option>`).join("");
  return `<p class="linea"><label>Ambiente <select data-ambiente-instancia="${i.id}">
    <option value="">Sin asignar</option>${opciones}</select></label>${sugeridos}</p>`;
}

const EVENTOS = {
  proyecto_creado: "Proyecto creado", proyecto_estado: "Cambio de estado del proyecto",
  documento_subido: "Plano subido", documento_nueva_version: "Versión nueva de un plano",
  documento_superado: "Plano reemplazado por una versión nueva", perfil_guardado: "Perfil constructivo guardado",
  ambiente_creado: "Ambiente agregado", instancia_ambiente: "Ambiente de un mueble",
  instancia_fusionada: "Dos muebles fusionados en uno", coincidencia_rechazada: "No eran el mismo mueble",
  instancia_descartada: "Mueble descartado", despiece_generado: "Despiece generado",
  vista_corregida: "Vista corregida", vista_confirmada: "Vista confirmada",
  asociacion_confirmada: "Dos vistas son del mismo mueble", asociacion_rechazada: "Dos vistas no son del mismo mueble",
  hallazgo_resuelto: "Hallazgo revisado", instancia_modificada: "Medidas de un mueble cambiadas por una versión nueva",
  reglas_guardadas: "Reglas constructivas guardadas (versión nueva)", despiece_recalculado: "Despiece recalculado por un cambio de reglas",
  receta_validada: "Receta validada", receta_en_revision: "Receta en revisión (le faltan datos)",
  receta_liberada: "Receta aprobada y liberada para fabricación", receta_presupuestada: "Revisión de receta agregada a un presupuesto",
  correccion_aplicada: "Medida corregida en el editor (revisión nueva)", campos_confirmados: "Medidas revisadas contra el plano",
  correccion_retirada: "Corrección retirada: vuelve a valer el plano",
  asistente_ejecuto: "Cambio pedido al asistente y confirmado", asistente_fallo: "Un cambio pedido al asistente falló y no se aplicó",
};

// Estados de una revisión de receta (§9), en palabras del taller.
const ESTADO_RECETA = {
  borrador: { texto: "Borrador", clase: "supuesto" }, en_revision: { texto: "En revisión", clase: "conflicto" },
  validada: { texto: "Validada", clase: "leido" }, liberada: { texto: "Liberada para fabricación", clase: "liberada" },
  reemplazada: { texto: "Reemplazada", clase: "" },
};
const etiquetaReceta = (estado) => `<span class="etiqueta ${ESTADO_RECETA[estado]?.clase ?? ""}">${esc(ESTADO_RECETA[estado]?.texto ?? estado)}</span>`;

// Estados de §8.1 en palabras del taller. "decidir": necesita que alguien elija; si no, solo confirmar.
const HALLAZGO = {
  CONFLICT: { texto: "Conflicto", clase: "conflicto", decidir: true },
  MODIFIED: { texto: "Cambió", clase: "conflicto", decidir: true },
  POSSIBLE_DUPLICATE: { texto: "¿Repetido?", clase: "supuesto", decidir: true },
  UNRESOLVED: { texto: "Sin identificar", clase: "supuesto", decidir: true },
  NEW: { texto: "Mueble nuevo", clase: "leido", decidir: false },
  MATCHED_EXISTING: { texto: "Ya estaba", clase: "leido", decidir: false },
};
const DECISION = { mismo: "es el mismo mueble", distinto: "es otro mueble", descartar: "no es un mueble" };
const DIMENSION = { ancho: "ancho", alto: "alto", prof: "profundidad" };

function atributosHallazgo(a) {
  const dims = Object.entries(a.dimensiones || {}).map(([k, v]) => `${DIMENSION[k] || k} ${v} mm`);
  return [a.codigo && `código ${esc(a.codigo)}`, a.ubicacion && esc(a.ubicacion), a.ambiente && `ambiente ${esc(a.ambiente)}`,
    a.tipo_mueble && esc(a.tipo_mueble), ...dims.map(esc)].filter(Boolean).join(" · ") || "sin datos para identificarlo";
}

function vistaHallazgo(h) {
  const e = HALLAZGO[h.estado] || { texto: h.estado, clase: "supuesto" };
  const pendiente = h.estado_revision === "pendiente";
  const origen = `${esc(h.documento)} · página ${h.pagina ?? "—"}` +
    (h.vistas.length ? ` · ${h.vistas.map((v) => esc(v.rotulo || v.tipo)).join(", ")}` : "");
  const mueble = h.instancia || h.instancia_existente;
  // Solo se ofrece unir con muebles que se parecen en algo (o el que eligió el programa); el resto se
  // nombra en una línea, para que se vea con qué se comparó sin invitar a unir por error.
  const otras = h.comparaciones.filter((c) => c.instancia_id !== h.instancia_id);
  const parecidas = otras.filter((c) => c.puntaje > 0 || c.instancia_id === h.instancia_existente_id);
  const descartadas = otras.filter((c) => !parecidas.includes(c));
  const elegida = (c) => c.instancia_id === h.instancia_existente_id;
  const listaComparaciones = (parecidas.length ? `<ul>${parecidas.map((c) => `<li>
      <strong>${esc(c.nombre || "mueble " + c.instancia_id)}</strong> <span class="suave">puntaje ${c.puntaje}</span>
      ${c.a_favor.length ? `<br><span class="suave">a favor:</span> ${c.a_favor.map(esc).join("; ")}` : ""}
      ${c.en_contra.length ? `<br><span class="suave">en contra:</span> ${c.en_contra.map(esc).join("; ")}` : ""}
      ${h.estado === "MODIFIED" && elegida(c) && c.cambios.length ? `<br><strong>Cambios:</strong> ${c.cambios.map((x) => `${esc(DIMENSION[x.dimension] || x.dimension)} ${x.antes} → ${x.despues} mm`).join(", ")}` : ""}
      ${pendiente ? ` ${boton("hallazgomismo", `${h.id}/${c.instancia_id}`, h.estado === "MODIFIED" && elegida(c) ? "Aceptar el cambio" : "Es este mismo mueble")}` : ""}
    </li>`).join("")}</ul>` : "") +
    (descartadas.length ? `<p class="suave">Comparado también con ${descartadas.map((c) => `${esc(c.nombre || "mueble " + c.instancia_id)} (${esc(c.en_contra[0] || "sin parecido")})`).join(", ")}.</p>` : "");
  return `<section class="panel relleno hallazgo">
    <p class="linea"><span class="etiqueta ${e.clase}">${esc(e.texto)}</span><span>${atributosHallazgo(h.atributos)}</span></p>
    <p class="suave">${origen}${mueble ? ` · mueble: ${esc(mueble)}` : ""}</p>
    <p>${esc(h.motivo)}</p>
    ${h.conflictos.length ? `<p class="aviso">${h.conflictos.map(esc).join("<br>")}</p>` : ""}
    ${listaComparaciones}
    ${pendiente ? `<p class="linea">
      ${h.estado === "NEW" || h.estado === "MATCHED_EXISTING" ? boton("hallazgook", h.id, "Está bien") : ""}
      ${h.estado === "NEW" ? "" : boton("hallazgodistinto", h.id, h.estado === "UNRESOLVED" ? "Es un mueble: crearlo" : "Es otro mueble")}
      ${boton("hallazgodescartar", h.id, "No es un mueble")}</p>`
    : `<p class="suave">Revisado: ${esc(DECISION[h.decision] || h.decision)}${h.decision_motivo ? ` (${esc(h.decision_motivo)})` : ""} · ${esc((h.revisado || "").replace("T", " ").slice(0, 16))}</p>`}
  </section>`;
}

function vistaBandeja(hallazgos) {
  if (!hallazgos.length) return "";
  const pendientes = hallazgos.filter((h) => h.estado_revision === "pendiente");
  const decidir = pendientes.filter((h) => HALLAZGO[h.estado]?.decidir);
  const confirmar = pendientes.filter((h) => !HALLAZGO[h.estado]?.decidir);
  const resueltos = hallazgos.filter((h) => h.estado_revision !== "pendiente");
  return `<h2>Bandeja de revisión</h2>
    <p class="suave">Lo que el programa encontró en cada plano y con qué mueble lo relacionó. Nada se une, se borra ni se aprueba sin tu decisión; los conflictos y los cambios de medidas bloquean el despiece hasta que los revises.</p>
    ${decidir.length ? `<h3>Necesitan tu decisión (${decidir.length})</h3>${decidir.map(vistaHallazgo).join("")}` : ""}
    ${confirmar.length ? `<h3>Para confirmar (${confirmar.length})</h3>${confirmar.map(vistaHallazgo).join("")}` : ""}
    ${resueltos.length ? `<details><summary class="boton">Ya revisados (${resueltos.length})</summary>${resueltos.map(vistaHallazgo).join("")}</details>` : ""}`;
}

function vistaHistorial(eventos) {
  const detalle = (o) => Object.entries(o).filter(([, v]) => typeof v !== "object" || v === null)
    .map(([k, v]) => `${esc(k)}: ${esc(v ?? "—")}`).join(", ");
  return `<details><summary class="boton">Historial de cambios (${eventos.length})</summary>
    ${tabla(["Fecha", "Qué pasó", "Antes", "Después"], eventos.map((e) => `<tr>
      <td>${esc(e.creado.replace("T", " "))}</td><td>${esc(EVENTOS[e.tipo] || e.tipo)} <span class="suave">${esc(e.entidad)} ${e.entidad_id ?? ""}</span></td>
      <td class="suave">${detalle(e.antes)}</td><td class="suave">${detalle(e.despues)}</td></tr>`), "Sin cambios registrados.")}
    <p class="suave">El historial no se puede modificar ni borrar.</p></details>`;
}

function vistaDespieceInstancia(i) {
  const v = i.versiones[0], d = JSON.parse(v.despiece_json);
  const formula = (x, lado) => x.formula?.[lado] ? `<br><span class="suave">${esc(x.formula[lado])}</span>` : "";
  const mecanizados = (x) => x.mecanizados?.length ? `<br><span class="suave">${x.mecanizados.length} perforaciones de Ø${x.mecanizados[0].diametro} mm a ${x.mecanizados[0].x} mm del ${esc(x.mecanizados[0].desde)} (${esc(x.mecanizados[0].referencia)}): y = ${x.mecanizados.map((m) => m.y).join(", ")} mm</span>` : "";
  return `<p class="suave">Versión ${v.version} · ${esc(v.motivo)} · ${dia(v.creado.slice(0, 10))}${i.versiones.length > 1 ? ` · ${i.versiones.length === 2 ? "hay 1 versión anterior, no se borró" : `hay ${i.versiones.length - 1} versiones anteriores, ninguna se borró`}` : ""}</p>` +
    (d.cambios?.length ? `<p class="aviso"><strong>Cambios respecto de la versión anterior:</strong><br>${d.cambios.map((c) => `${esc(c.que)}: ${esc(c.antes ?? "no estaba")} → ${esc(c.despues ?? "ya no está")}`).join("<br>")}</p>` : "") +
    tabla(["Pieza", "Cant.", "Largo", "Ancho"], d.piezas.map((x) =>
      `<tr><td>${esc(x.modulo)} · ${esc(x.nombre)}${mecanizados(x)}</td><td>${x.cantidad}</td><td>${x.largo}${formula(x, "largo")}</td><td>${x.ancho}${formula(x, "ancho")}</td></tr>`), "Sin piezas.") +
    tabla(["Herraje", "Cant.", "Por qué"], d.herrajes.map((x) =>
      `<tr><td>${esc(x.modulo)} · ${esc(x.nombre)}</td><td>${x.cantidad}</td><td class="suave">${esc(x.motivo)}</td></tr>`), "") +
    (d.avisos.length ? `<p class="aviso">${d.avisos.map(esc).join("<br>")}</p>` : "");
}

function vistaRevisiones(i) {
  const ultima = i.versiones[0];
  return `<details ${i.versiones.some((v) => recetasAbiertas[v.id]) ? "open" : ""}><summary class="relleno">Receta: revisión ${ultima.version} ${etiquetaReceta(ultima.estado)}</summary>
    ${tabla(["Revisión", "Estado", "Por qué se creó", "Fecha", ""], i.versiones.map((v) => `<tr>
      <td>${v.version}</td><td>${etiquetaReceta(v.estado)}${v.estado_motivo ? `<br><span class="suave">${esc(v.estado_motivo)}</span>` : ""}</td>
      <td class="suave">${esc(v.motivo)}</td><td>${dia(v.creado.slice(0, 10))}</td>
      <td>${v.hash_receta ? `${boton("verreceta", v.id, recetasAbiertas[v.id] ? "Ocultar" : "Ver receta")} ${boton("abrirorden", v.id, "Orden y plan de corte")} ${boton("exportarreceta", v.id, "Exportar JSON")}` : `<span class="suave">anterior a las recetas completas: recalculá</span>`}</td></tr>`), "")}
    ${i.versiones.filter((v) => recetasAbiertas[v.id]).map((v) => vistaRecetaFab(recetasAbiertas[v.id], i)).join("")}</details>`;
}

function vistaRecetaFab(r, i) {
  const x = r.receta, bloqueos = r.problemas.filter((p) => p.nivel === "BLOCKER"), avisos = r.problemas.filter((p) => p.nivel !== "BLOCKER");
  const mat = (m) => m ? esc(m.nombre) : `<span class="etiqueta conflicto">sin elegir</span>`;
  const lados = (c) => c.lados_largo || c.lados_ancho ? `${c.lados_largo} largo / ${c.lados_ancho} ancho · ${mat(c.material)} · ${c.metros} m` : "—";
  const sueltos = [...new Set(x.herrajes.filter((h) => !h.material).map((h) => h.rol))];
  const borradores = (typeof datos !== "undefined" ? datos.presupuestos : []).filter((p) => p.estado === "borrador");
  const acciones = !r.vigente ? `<p class="suave">Es una revisión anterior: solo se puede ver y exportar.</p>` :
    (["borrador", "en_revision"].includes(r.estado) ? `<form class="linea" data-recetavalidar="${r.id}">
        <label class="tilde"><input type="checkbox" name="medidas_revisadas" value="1"> Revisé las medidas exteriores contra el plano</label>
        <button>Validar</button></form>` : "") +
    (r.estado === "validada" ? `<form class="linea" data-recetaliberar="${r.id}">
        <label>Notas de la aprobación<input name="notas" maxlength="500"></label>
        <button class="principal">Aprobar y liberar para fabricación</button></form>` : "");
  const presupuestar = borradores.length ? `<form class="linea" data-recetapresupuestar="${r.id}">
      <label>Presupuesto en borrador<select name="presupuesto_id">${borradores.map((p) => `<option value="${p.id}">N.º ${p.id} · ${esc(p.cliente)} · ${esc(p.descripcion)}</option>`).join("")}</select></label>
      <label>Horas<input name="horas" value="0" inputmode="decimal"></label>
      ${sueltos.map((rol) => `<label>Material para ${esc(x.herrajes.find((h) => h.rol === rol).nombre.toLowerCase())}<select name="material_${esc(rol)}"><option value="">elegí…</option>${datos.materiales.map((m) => `<option value="${m.id}">${esc(m.nombre)}</option>`).join("")}</select></label>`).join("")}
      <button>Agregar al presupuesto</button></form>` : `<p class="suave">Para presupuestar esta revisión, creá un presupuesto en borrador.</p>`;
  return `<section class="panel relleno receta-fab">
    <h3>Receta ${esc(x.identificacion.codigo || "")} · ${esc(x.identificacion.nombre || "")} · revisión ${r.version} ${etiquetaReceta(r.estado)} <span class="suave">${esc(r.estado_spec)}</span></h3>
    ${r.estado !== "liberada" ? `<p class="aviso"><strong>No es una orden de fabricación:</strong> la receta no está liberada.</p>` : ""}
    ${bloqueos.length ? `<div class="aviso error"><strong>${bloqueos.length} bloqueos para validar:</strong><ul>${bloqueos.map((p) => `<li>${esc(p.texto)} <span class="suave">(${esc(p.origen)})</span></li>`).join("")}</ul></div>` : ""}
    ${avisos.length ? `<details><summary class="relleno">${avisos.length} avisos y preguntas</summary><ul>${avisos.map((p) => `<li>${esc(p.texto)}</li>`).join("")}</ul></details>` : ""}
    ${acciones}
    <p class="suave">Origen: ${x.origen.documentos.map((d) => `${esc(d.documento)} v${d.version} p.${d.pagina}`).join(", ") || "—"} · medidas exteriores: ${x.dimensiones.map((d) => `${esc(d.modulo)} ${d.ancho} × ${d.alto} × ${d.profundidad} mm`).join("; ")} · huella ${esc(r.hash.slice(0, 12))}</p>
    ${tabla(["Código", "Pieza", "Cant.", "Largo × ancho × esp.", "Material", "Cantos", "Veta"], x.piezas.map((p) => `<tr>
      <td>${esc(p.codigo)}</td><td>${esc(p.modulo)} · ${esc(p.nombre)}${p.mecanizados.length ? `<br><span class="suave">${p.mecanizados.length} perforaciones</span>` : ""}</td><td>${p.cantidad}</td>
      <td>${p.largo} × ${p.ancho} × ${p.espesor ?? "?"}<br><span class="suave">${esc(p.espesor_origen)}</span></td><td>${mat(p.material)}</td><td>${lados(p.cantos)}</td><td class="suave">${esc(p.veta)}</td></tr>`), "Sin piezas.")}
    ${tabla(["Placa", "Piezas", "m²"], x.materiales.map((m) => `<tr><td>${esc(m.material.nombre)}</td><td>${m.piezas}</td><td>${m.m2.toLocaleString("es-AR")}</td></tr>`), "")}
    ${tabla(["Canto", "Metros"], x.cantos.map((c) => `<tr><td>${esc(c.material.nombre)}</td><td>${c.metros.toLocaleString("es-AR")}</td></tr>`), "")}
    ${tabla(["Herraje", "Cant.", "Modelo", "Material"], x.herrajes.map((h) => `<tr><td>${esc(h.modulo)} · ${esc(h.nombre)}</td><td>${h.cantidad}</td>
      <td>${h.modelo ? `${esc(h.modelo.fabricante)} ${esc(h.modelo.modelo)}` : `<span class="suave">sin modelo</span>`}</td><td>${h.material ? esc(h.material.nombre) : `<span class="suave">—</span>`}</td></tr>`), "")}
    <h4>Armado</h4><ol>${x.armado.map((a) => `<li>${esc(a.texto)}${a.piezas.length ? ` <span class="suave">(${a.piezas.length} piezas)</span>` : ""}</li>`).join("")}</ol>
    <h4>Controles</h4><ul>${x.controles.map((c) => `<li>${esc(c)}</li>`).join("")}</ul>
    ${r.aprobaciones.length ? `<p class="suave">Aprobada por ${r.aprobaciones.map((a) => `${esc(a.usuario)} el ${esc(a.aprobado.replace("T", " "))}${a.notas ? ` («${esc(a.notas)}»)` : ""}`).join("; ")}.</p>` : ""}
    ${presupuestar}</section>`;
}

function vistaValidacion(i) {
  const bloqueos = i.validacion.filter((x) => x.nivel === "BLOCKER"), otros = i.validacion.filter((x) => x.nivel !== "BLOCKER");
  if (!i.validacion.length) return i.versiones.length ? `<p class="suave">Todas las reglas que usa este despiece están confirmadas.</p>` : "";
  return `<details><summary class="relleno"><span class="etiqueta ${bloqueos.length ? "conflicto" : "supuesto"}">${bloqueos.length} bloqueos para fabricación</span>${otros.length ? ` · ${otros.length} avisos` : ""} — es un borrador</summary>
    <ul>${i.validacion.map((x) => `<li><strong>${x.nivel}</strong> ${esc(x.texto)}</li>`).join("")}</ul>
    <p class="suave">Confirmá las reglas o elegí placa y herrajes en "Reglas constructivas" (del proyecto o del taller, en Materiales).</p></details>`;
}

function vistaInstancias(instancias, ambientes) {
  if (!instancias.length) return `<p class="suave">Todavía no hay muebles reconocidos en este proyecto: subí un plano y apretá Procesar.</p>`;
  return `<h2>Muebles detectados</h2>` + instancias.map((i) => {
    const activa = i.estado !== "fusionada" && i.estado !== "descartada";
    return `<section class="panel relleno">
      <p class="linea"><strong>${esc(i.nombre || "Mueble sin nombre")}</strong>
        <span class="etiqueta ${i.estado === "confirmada" ? "leido" : "supuesto"}">${esc(i.estado)}</span></p>
      ${activa ? selectorAmbiente(i, ambientes) : ""}
      ${activa && i.bloqueos.length ? `<p class="aviso"><strong>No se puede generar el despiece:</strong><br>${i.bloqueos.map((b) => esc(b.texto)).join("<br>")}<br>Resolvelo en la bandeja de revisión.</p>` : ""}
      ${i.vistas.length ? `<p class="suave">Vistas: ${i.vistas.map((v) => `${nombreVista(v)} (${v.relacion === "origen" ? "de donde salió" : "asociada"})`).join(", ")}</p>` : ""}
      ${i.candidatos.length ? `<div class="aviso"><strong>¿Es el mismo mueble que...?</strong>
        <ul>${i.candidatos.map((c) => `<li>${esc(c.otra.nombre || "otro mueble detectado")}
          <span class="suave">(puntaje ${c.puntaje}: ${esc(c.razones.join(", "))})</span>
          ${boton("fusionar", c.id, "Es el mismo: fusionar")} ${boton("rechazarcoincidencia", c.id, "No es el mismo")}</li>`).join("")}</ul></div>` : ""}
      ${activa ? `<p class="linea">
        ${i.origen_geometria ? boton("confirmarinstancia", i.id, i.versiones.length ? "Generar despiece de nuevo" : "Confirmar y generar despiece") : ""}
        ${i.origen_geometria ? boton("abrireditor", i.id, "Abrir en el editor 2D") : ""}
        ${boton("descartarinstancia", i.id, "Descartar (no es un mueble real)")}</p>` : ""}
      ${i.reglas_cambiadas.length ? `<p class="aviso">Las reglas cambiaron desde que se calculó este despiece (${i.reglas_cambiadas.map(esc).join(", ")}). ${boton("recalcularinstancia", i.id, "Recalcular (versión nueva)")}</p>` : ""}
      ${vistaValidacion(i)}
      ${i.versiones.length ? `<details><summary class="relleno">Ver despiece generado</summary>${vistaDespieceInstancia(i)}</details>${vistaRevisiones(i)}` : ""}
    </section>`;
  }).join("");
}

function vistaProyecto() {
  const p = proyectos.find((x) => x.id === proyectoAbierto);
  const { documentos, instancias, reglas, ambientes, eventos, ocr, hallazgos, arbol } = proyectoDatos;
  const lineaOcr = ocr.disponible ? `OCR: ${esc(ocr.version)} (${esc(ocr.idiomas.join(", "))}), en esta PC.`
    : `OCR no disponible: ${esc(ocr.motivo)}`;
  return `<p class="linea">${boton("volverproyectos", 1, "Volver a proyectos")}${boton("abrirasistente", proyectoAbierto, "Asistente")}<span>${esc(p ? p.nombre : "")}</span></p>
    <p class="suave">${lineaOcr}</p>
    ${typeof vistaGeminiPlanos === "function" ? vistaGeminiPlanos() : ""}${vistaDocumentos(documentos)}${vistaAmbientes(ambientes)}${vistaReglas(reglas)}${vistaBandeja(hallazgos)}${vistaArbolProyecto(arbol)}${vistaInstancias(instancias, ambientes)}${vistaHistorial(eventos)}`;
}

document.addEventListener("click", async (e) => {
  const d = e.target.closest("button")?.dataset;
  if (!d) return;
  if (d.abrirproyecto) {
    for (const id of Object.keys(recetasAbiertas)) delete recetasAbiertas[id];
    proyectoAbierto = Number(d.abrirproyecto); proyectoDatos = null; avisar(""); dibujar(); return cargarProyectoDatos();
  }
  if (d.volverproyectos) {
    for (const id of Object.keys(recetasAbiertas)) delete recetasAbiertas[id];
    proyectoAbierto = proyectoDatos = editorAbierto = editorDatos = ordenAbierta = asistenteAbierto = null; avisar(""); return dibujar();
  }
  if (d.procesardoc) {
    avisar("Leyendo el plano…", "ok");
    try {
      const r = await api(`incremental/documentos/${d.procesardoc}/procesar`, {});
      await cargarProyectoDatos();
      const s = r.resumen;
      const sinOcr = s.paginas_sin_ocr ? ` ${s.paginas_sin_ocr} páginas con imágenes no se pudieron leer por OCR.` : "";
      const releidas = s.paginas_releidas ? ` ${s.paginas_releidas} páginas se volvieron a leer con la versión nueva del programa (lo leído antes quedó guardado).` : "";
      const encontrados = Object.entries(s.hallazgos || {}).map(([k, n]) => `${n} ${(HALLAZGO[k]?.texto || k).toLowerCase()}`).join(", ");
      return avisar(r.errores.length ? `Procesado con avisos: ${r.errores.map((x) => `página ${x.pagina}: ${x.error}`).join("; ")}`
        : `Procesado: ${s.observaciones} datos y ${s.medidas} medidas encontrados, ${s.vistas} vistas, ${s.asociaciones} asociaciones de vistas para revisar. ` +
          (encontrados ? `En la bandeja: ${encontrados}.` : "Nada nuevo para revisar: las páginas no cambiaron.") + releidas + sinOcr, "ok");
    } catch (x) { return avisar(x.message); }
  }
  if (d.verlectura) {
    if (lecturas[d.verlectura]) { delete lecturas[d.verlectura]; return dibujar(); }
    try { lecturas[d.verlectura] = await api(`incremental/documentos/${d.verlectura}/lectura`); return dibujar(); }
    catch (x) { return avisar(x.message); }
  }
  if (d.confirmarvista || d.confirmarasociacion || d.rechazarasociacion) {
    const [id, documento] = (d.confirmarvista || d.confirmarasociacion || d.rechazarasociacion).split("/");
    try {
      if (d.confirmarvista) await api(`incremental/vistas/${id}/revision`, {});
      else await api(`incremental/asociaciones/${id}/resolver`, { decision: d.confirmarasociacion ? "confirmar" : "rechazar" });
      await recargarLectura(documento);
      return avisar(d.confirmarvista ? "Vista confirmada." : "Decisión guardada en el historial.", "ok");
    } catch (x) { return avisar(x.message); }
  }
  if (d.hallazgomismo || d.hallazgook || d.hallazgodistinto || d.hallazgodescartar) {
    let id, cuerpo;
    if (d.hallazgomismo) { const [h, i] = d.hallazgomismo.split("/"); id = h; cuerpo = { decision: "mismo", instancia_id: Number(i) }; }
    else if (d.hallazgook) {
      const h = proyectoDatos.hallazgos.find((x) => x.id === Number(d.hallazgook));
      id = d.hallazgook; cuerpo = h.estado === "NEW" ? { decision: "distinto" } : { decision: "mismo", instancia_id: h.instancia_id || h.instancia_existente_id };
    } else if (d.hallazgodistinto) { id = d.hallazgodistinto; cuerpo = { decision: "distinto" }; }
    else {
      if (!window.confirm("¿Seguro que esto no es un mueble? Queda registrado y no se borra nada.")) return;
      id = d.hallazgodescartar; cuerpo = { decision: "descartar" };
    }
    try {
      await api(`incremental/hallazgos/${id}/resolver`, cuerpo);
      await cargarProyectoDatos();
      return avisar("Decisión guardada en el historial.", "ok");
    } catch (x) { return avisar(x.message); }
  }
  if (d.verreceta) {
    if (recetasAbiertas[d.verreceta]) { delete recetasAbiertas[d.verreceta]; return dibujar(); }
    try { recetasAbiertas[d.verreceta] = await api(`incremental/recetas/${d.verreceta}`); return dibujar(); }
    catch (x) { return avisar(x.message); }
  }
  if (d.exportarreceta) {
    try {
      const j = await api(`incremental/recetas/${d.exportarreceta}/exportar`);
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([JSON.stringify(j, null, 2)], { type: "application/json" }));
      a.download = `receta-${j.receta.identificacion.codigo || j.receta.identificacion.instancia_id}-rev${j.revision}-${j.estado}.json`; a.click();
      return avisar(j.orden_de_fabricacion ? "Receta exportada." : "Receta exportada. No es una orden de fabricación: no está liberada.", "ok");
    } catch (x) { return avisar(x.message); }
  }
  if (d.recalcularinstancia) {
    try {
      const r = await api(`incremental/instancias/${d.recalcularinstancia}/recalcular`, {});
      await cargarProyectoDatos();
      return avisar(r.resultado === "recalculado" ? `Despiece recalculado: versión ${r.version} (${r.cambios.length} cambios).` : "No cambió nada.", "ok");
    } catch (x) { return avisar(x.message); }
  }
  if (d.confirmarinstancia) {
    try { await api(`incremental/instancias/${d.confirmarinstancia}/confirmar`, {}); await cargarProyectoDatos(); return avisar("Despiece generado.", "ok"); }
    catch (x) { return avisar(x.message); }
  }
  if (d.descartarinstancia) {
    if (!window.confirm("¿Seguro que esto no es un mueble real (falso positivo)?")) return;
    try { await api(`incremental/instancias/${d.descartarinstancia}/descartar`, {}); await cargarProyectoDatos(); return avisar(""); }
    catch (x) { return avisar(x.message); }
  }
  if (d.fusionar) {
    try { await api(`incremental/coincidencias/${d.fusionar}/resolver`, { decision: "fusionar" }); await cargarProyectoDatos(); return avisar("Fusionados en un solo mueble.", "ok"); }
    catch (x) { return avisar(x.message); }
  }
  if (d.rechazarcoincidencia) {
    try { await api(`incremental/coincidencias/${d.rechazarcoincidencia}/resolver`, { decision: "rechazar" }); await cargarProyectoDatos(); return avisar(""); }
    catch (x) { return avisar(x.message); }
  }
});

document.addEventListener("submit", async (e) => {
  const f = e.target.dataset;
  if (f.recetavalidar || f.recetaliberar || f.recetapresupuestar) {
    e.preventDefault();
    const envio = Object.fromEntries(new FormData(e.target));
    try {
      if (f.recetavalidar) {
        const r = await api(`incremental/recetas/${f.recetavalidar}/validar`, { medidas_revisadas: Boolean(envio.medidas_revisadas) });
        recetasAbiertas[f.recetavalidar] = true;
        await cargarProyectoDatos();
        const n = r.problemas.filter((p) => p.nivel === "BLOCKER").length;
        return avisar(r.estado === "validada" ? "Receta validada. Falta la aprobación para liberarla." : `Queda en revisión: ${n} bloqueos (están en la receta).`, r.estado === "validada" ? "ok" : undefined);
      }
      if (f.recetaliberar) {
        if (!window.confirm("¿Aprobar esta revisión y liberarla para fabricación? Queda registrado quién y cuándo, y ya no se modifica.")) return;
        await api(`incremental/recetas/${f.recetaliberar}/liberar`, { notas: envio.notas });
        await cargarProyectoDatos();
        return avisar("Receta liberada para fabricación.", "ok");
      }
      const materiales = Object.fromEntries(Object.entries(envio).filter(([k, v]) => k.startsWith("material_") && v).map(([k, v]) => [k.slice(9), Number(v)]));
      const r = await api(`incremental/recetas/${f.recetapresupuestar}/presupuestar`, { presupuesto_id: Number(envio.presupuesto_id), horas: envio.horas, materiales });
      await recargar(); await cargarProyectoDatos();
      return avisar(`Agregado al presupuesto N.º ${envio.presupuesto_id} (mueble ${r.mueble_id}), vinculado a esta revisión.`, "ok");
    } catch (x) { return avisar(x.message); }
  }
  const ruta = f.incrruta;
  if (!ruta) return;
  e.preventDefault();
  const envio = Object.fromEntries(new FormData(e.target));
  try {
    if (ruta === "nuevo-proyecto") { await api("incremental/proyectos", envio); return cargarProyectos(); }
    if (ruta.startsWith("ambiente/")) {
      await api(`incremental/proyectos/${ruta.split("/")[1]}/ambientes`, envio);
      await cargarProyectoDatos();
      return avisar("Ambiente agregado.", "ok");
    }
    if (ruta.startsWith("vista/")) {
      const [, id, documento] = ruta.split("/");
      await api(`incremental/vistas/${id}/revision`, envio);
      await recargarLectura(documento);
      return avisar("Vista corregida. Lo leído en el plano se conserva.", "ok");
    }
  } catch (x) { avisar(x.message); }
});

document.addEventListener("change", async (e) => {
  const instancia = e.target.dataset?.ambienteInstancia;
  if (instancia) {
    try {
      await api(`incremental/instancias/${instancia}/ambiente`, { ambiente_id: e.target.value });
      await cargarProyectoDatos();
      return avisar("Ambiente asignado.", "ok");
    } catch (x) { await cargarProyectoDatos(); return avisar(x.message); }
  }
  if (e.target.id !== "pdf-proyecto") return;
  const archivo = e.target.files[0];
  if (!archivo) return;
  const reemplaza = document.getElementById("reemplaza-documento")?.value || undefined;
  avisar(`Subiendo ${esc(archivo.name)}…`, "ok");
  try {
    if (archivo.size > 20 * 1024 * 1024) throw new Error("El archivo supera los 20 MB.");
    const r = await api(`incremental/proyectos/${proyectoAbierto}/documentos`,
      { nombre: archivo.name, contenido: await leerArchivo(archivo), reemplaza_documento_id: reemplaza });
    await cargarProyectoDatos();
    avisar(r.duplicado ? "Este plano ya estaba subido en este proyecto." : "Subido. Apretá Procesar para que lo lea.", "ok");
  } catch (x) { avisar(x.message); }
  e.target.value = "";
});
