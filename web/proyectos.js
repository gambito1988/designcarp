"use strict";
// Proyectos (MuebleIA): subir planos agrupados por obra, revisar lo que el programa reconoció
// y decidir —siempre una persona, nunca el programa solo— si dos muebles son el mismo.
let proyectos = null, proyectoAbierto = null, proyectoDatos = null, cargandoProyectos = false;

async function cargarProyectos() {
  try { proyectos = await api("incremental/proyectos"); avisar(""); dibujar(); }
  catch (x) { avisar(x.message); }
}

async function cargarProyectoDatos() {
  try {
    const [documentos, instancias, perfil] = await Promise.all([
      api(`incremental/proyectos/${proyectoAbierto}/documentos`),
      api(`incremental/proyectos/${proyectoAbierto}/instancias`),
      api(`incremental/proyectos/${proyectoAbierto}/perfil`),
    ]);
    proyectoDatos = { documentos, instancias, perfil };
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
  const subir = `<div class="panel-form"><label>Subir un plano a este proyecto (PDF)<input type="file" id="pdf-proyecto" accept="application/pdf"></label>
    ${documentos.length ? `<label>¿Es una versión nueva de un plano ya subido?<select id="reemplaza-documento">
      <option value="">No, es un plano nuevo</option>${opciones}</select></label>` : ""}</div>`;
  return subir + tabla(["Plano", "Versión", "Estado", ""], documentos.map((d) => `<tr>
    <td>${esc(d.nombre_original)}${d.historial.length > 1 ? ` <span class="suave">(${d.historial.length} versiones)</span>` : ""}</td>
    <td>v${d.version_documento}</td><td>${d.estado === "superado" ? "superado por una versión nueva" : d.estado}</td>
    <td>${d.estado === "activo" ? boton("procesardoc", d.id, "Procesar / reprocesar") : ""}</td></tr>`),
    "Todavía no subiste ningún plano a este proyecto.");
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

function vistaDespieceInstancia(i) {
  const v = i.versiones[0], d = JSON.parse(v.despiece_json);
  return `<p class="suave">Versión ${v.version} · generado ${dia(v.creado.slice(0, 10))}${i.versiones.length > 1 ? ` · hay ${i.versiones.length} versiones anteriores, ninguna se borró` : ""}</p>` +
    tabla(["Pieza", "Cant.", "Largo", "Ancho"], d.piezas.map((x) =>
      `<tr><td>${esc(x.nombre)}</td><td>${x.cantidad}</td><td>${x.largo}</td><td>${x.ancho}</td></tr>`), "Sin piezas.") +
    (d.avisos.length ? `<p class="aviso">${d.avisos.map(esc).join("<br>")}</p>` : "");
}

function vistaInstancias(instancias) {
  if (!instancias.length) return `<p class="suave">Todavía no hay muebles reconocidos en este proyecto: subí un plano y apretá Procesar.</p>`;
  return `<h2>Muebles detectados</h2>` + instancias.map((i) => {
    const activa = i.estado !== "fusionada" && i.estado !== "descartada";
    return `<section class="panel relleno">
      <p class="linea"><strong>${esc(i.nombre || "Mueble sin nombre")}</strong>
        <span class="etiqueta ${i.estado === "confirmada" ? "leido" : "supuesto"}">${esc(i.estado)}</span></p>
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
  const { documentos, instancias, perfil } = proyectoDatos;
  return `<p class="linea">${boton("volverproyectos", 1, "Volver a proyectos")}<span>${esc(p ? p.nombre : "")}</span></p>
    ${vistaDocumentos(documentos)}${vistaPerfil(perfil)}${vistaInstancias(instancias)}`;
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
      return avisar(r.errores.length ? `Procesado con avisos: ${r.errores.map((x) => `página ${x.pagina}: ${x.error}`).join("; ")}`
        : `Procesado: ${r.resumen.observaciones} datos encontrados, ${r.resumen.instancias_nuevas} muebles nuevos, ${r.resumen.candidatos} para revisar.`, "ok");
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
  const ruta = e.target.dataset.incrruta;
  if (!ruta) return;
  e.preventDefault();
  const envio = Object.fromEntries(new FormData(e.target));
  try {
    if (ruta === "nuevo-proyecto") { await api("incremental/proyectos", envio); return cargarProyectos(); }
    if (ruta.startsWith("perfil/")) {
      await api(`incremental/proyectos/${ruta.split("/")[1]}/perfil`, envio);
      await cargarProyectoDatos();
      return avisar("Perfil guardado.", "ok");
    }
  } catch (x) { avisar(x.message); }
});

document.addEventListener("change", async (e) => {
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
