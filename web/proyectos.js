"use strict";
// Proyectos (MuebleIA): subir planos agrupados por obra, revisar lo que el programa reconoció
// y decidir —siempre una persona, nunca el programa solo— si dos muebles son el mismo.
let proyectos = null, proyectoAbierto = null, proyectoDatos = null, cargandoProyectos = false;
const lecturas = {}; // documento_id -> lo leído (se pide al abrir "Ver lo leído")

async function cargarProyectos() {
  try { proyectos = await api("incremental/proyectos"); avisar(""); dibujar(); }
  catch (x) { avisar(x.message); }
}

async function cargarProyectoDatos() {
  try {
    const [documentos, instancias, perfil, ambientes, eventos, ocr] = await Promise.all([
      api(`incremental/proyectos/${proyectoAbierto}/documentos`),
      api(`incremental/proyectos/${proyectoAbierto}/instancias`),
      api(`incremental/proyectos/${proyectoAbierto}/perfil`),
      api(`incremental/proyectos/${proyectoAbierto}/ambientes`),
      api(`incremental/proyectos/${proyectoAbierto}/eventos`),
      api("incremental/ocr"),
    ]);
    proyectoDatos = { documentos, instancias, perfil, ambientes, eventos, ocr };
    for (const id of Object.keys(lecturas)) delete lecturas[id];
    avisar(""); dibujar();
  } catch (x) { avisar(x.message); }
}

function vistaProyectos() {
  if (proyectos === null) {
    if (!cargandoProyectos) { cargandoProyectos = true; cargarProyectos().finally(() => { cargandoProyectos = false; }); }
    return "<p>Cargando…</p>";
  }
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
  return `<div class="panel relleno"><h3>Páginas</h3>${paginas}<h3>Medidas encontradas (${l.medidas.length})</h3>${medidas}
    <p class="suave">Toda medida queda pendiente de revisión: la confianza indica qué tan clara fue la lectura, no que la medida sea correcta.</p></div>`;
}

function vistaPerfil(perfil) {
  return `<details><summary class="boton">Perfil constructivo de este proyecto</summary>
    <form data-incrruta="perfil/${proyectoAbierto}">
      ${campo("nombre", "Nombre del perfil", "Perfil del proyecto", "")}
      ${campo("espesor", "Espesor de placa (mm)", perfil.espesor)}
      ${campo("luz", "Luz entre frentes (mm)", perfil.luz)}
      ${campo("retiro", "Retiro de cajones tras puertas con correderas (mm)", perfil.retiro)}
      ${campo("fondo", "Espesor de fondo (mm)", perfil.fondo)}
      <button class="principal">Guardar perfil</button></form>
    <p class="suave">Se usa al confirmar un mueble y generar su despiece. Si no guardás uno, se usan los valores habituales de la carpintería.</p></details>`;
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
};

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
  return `<p class="suave">Versión ${v.version} · generado ${dia(v.creado.slice(0, 10))}${i.versiones.length > 1 ? ` · hay ${i.versiones.length} versiones anteriores, ninguna se borró` : ""}</p>` +
    tabla(["Pieza", "Cant.", "Largo", "Ancho"], d.piezas.map((x) =>
      `<tr><td>${esc(x.nombre)}</td><td>${x.cantidad}</td><td>${x.largo}</td><td>${x.ancho}</td></tr>`), "Sin piezas.") +
    (d.avisos.length ? `<p class="aviso">${d.avisos.map(esc).join("<br>")}</p>` : "");
}

function vistaInstancias(instancias, ambientes) {
  if (!instancias.length) return `<p class="suave">Todavía no hay muebles reconocidos en este proyecto: subí un plano y apretá Procesar.</p>`;
  return `<h2>Muebles detectados</h2>` + instancias.map((i) => {
    const activa = i.estado !== "fusionada" && i.estado !== "descartada";
    return `<section class="panel relleno">
      <p class="linea"><strong>${esc(i.nombre || "Mueble sin nombre")}</strong>
        <span class="etiqueta ${i.estado === "confirmada" ? "leido" : "supuesto"}">${esc(i.estado)}</span></p>
      ${activa ? selectorAmbiente(i, ambientes) : ""}
      ${i.candidatos.length ? `<div class="aviso"><strong>¿Es el mismo mueble que...?</strong>
        <ul>${i.candidatos.map((c) => `<li>${esc(c.otra.nombre || "otro mueble detectado")}
          <span class="suave">(puntaje ${c.puntaje}: ${esc(c.razones.join(", "))})</span>
          ${boton("fusionar", c.id, "Es el mismo: fusionar")} ${boton("rechazarcoincidencia", c.id, "No es el mismo")}</li>`).join("")}</ul></div>` : ""}
      ${activa ? `<p class="linea">
        ${i.origen_geometria ? boton("confirmarinstancia", i.id, i.versiones.length ? "Generar despiece de nuevo" : "Confirmar y generar despiece") : ""}
        ${boton("descartarinstancia", i.id, "Descartar (no es un mueble real)")}</p>` : ""}
      ${i.versiones.length ? `<details><summary class="relleno">Ver despiece generado</summary>${vistaDespieceInstancia(i)}</details>` : ""}
    </section>`;
  }).join("");
}

function vistaProyecto() {
  const p = proyectos.find((x) => x.id === proyectoAbierto);
  const { documentos, instancias, perfil, ambientes, eventos, ocr } = proyectoDatos;
  const lineaOcr = ocr.disponible ? `OCR: ${esc(ocr.version)} (${esc(ocr.idiomas.join(", "))}), en esta PC.`
    : `OCR no disponible: ${esc(ocr.motivo)}`;
  return `<p class="linea">${boton("volverproyectos", 1, "Volver a proyectos")}<span>${esc(p ? p.nombre : "")}</span></p>
    <p class="suave">${lineaOcr}</p>
    ${vistaDocumentos(documentos)}${vistaAmbientes(ambientes)}${vistaPerfil(perfil)}${vistaInstancias(instancias, ambientes)}${vistaHistorial(eventos)}`;
}

document.addEventListener("click", async (e) => {
  const d = e.target.closest("button")?.dataset;
  if (!d) return;
  if (d.abrirproyecto) { proyectoAbierto = Number(d.abrirproyecto); proyectoDatos = null; avisar(""); dibujar(); return cargarProyectoDatos(); }
  if (d.volverproyectos) { proyectoAbierto = proyectoDatos = null; avisar(""); return dibujar(); }
  if (d.procesardoc) {
    avisar("Leyendo el plano…", "ok");
    try {
      const r = await api(`incremental/documentos/${d.procesardoc}/procesar`, {});
      await cargarProyectoDatos();
      const sinOcr = r.resumen.paginas_sin_ocr ? ` ${r.resumen.paginas_sin_ocr} páginas con imágenes no se pudieron leer por OCR.` : "";
      return avisar(r.errores.length ? `Procesado con avisos: ${r.errores.map((x) => `página ${x.pagina}: ${x.error}`).join("; ")}`
        : `Procesado: ${r.resumen.observaciones} datos y ${r.resumen.medidas} medidas encontrados, ${r.resumen.instancias_nuevas} muebles nuevos, ${r.resumen.candidatos} para revisar.${sinOcr}`, "ok");
    } catch (x) { return avisar(x.message); }
  }
  if (d.verlectura) {
    if (lecturas[d.verlectura]) { delete lecturas[d.verlectura]; return dibujar(); }
    try { lecturas[d.verlectura] = await api(`incremental/documentos/${d.verlectura}/lectura`); return dibujar(); }
    catch (x) { return avisar(x.message); }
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
  const ruta = e.target.dataset.incrruta;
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
    if (ruta.startsWith("perfil/")) {
      await api(`incremental/proyectos/${ruta.split("/")[1]}/perfil`, envio);
      await cargarProyectoDatos();
      return avisar("Perfil guardado.", "ok");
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
