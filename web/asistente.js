"use strict";
// Asistente (Fase 10, §13 y §19): un pedido en castellano -> acciones que la persona ve antes y confirma.
// La pantalla no interpreta ni calcula: muestra lo que devuelve el servidor. Los nombres, los pedidos y las
// respuestas del intérprete son texto ajeno, así que todo pasa por esc().
let asistenteAbierto = null; // { proyecto, configuracion, historial, se_enviaria, texto, pedido, ocupado, nuevas }

const EJEMPLOS_ASISTENTE = ["¿Cómo está el proyecto?", "Analizá todos los planos", "Agregá dos estantes al M1",
  "Cambiá el espesor a 25 mm", "Calculá las placas", "¿Por qué no puedo liberar?"];
const ESTADO_ACCION = { consultada: "consulta", propuesta: "esperando tu confirmación", confirmada: "sin terminar",
  ejecutada: "hecha", fallida: "falló: no se aplicó", descartada: "descartada" };

async function abrirAsistente(proyecto) {
  asistenteAbierto = { proyecto, configuracion: null, historial: [], texto: "", pedido: "", ocupado: false, nuevas: [] };
  dibujar();
  await cargarAsistente();
}

async function cargarAsistente() {
  const a = asistenteAbierto;
  try {
    const r = await api(`asistente/proyectos/${a.proyecto}`);
    if (asistenteAbierto !== a) return; // se cerró mientras cargaba
    Object.assign(a, r); dibujar();
  } catch (x) { avisar(x.message); }
}

const tablaAsistente = (t) => `<h4>${esc(t.titulo)}</h4>` + (t.filas.length
  ? `<div class="tabla-orden"><table><thead><tr>${t.columnas.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead>
      <tbody>${t.filas.map((f) => `<tr${f[0] === "BLOCKER" ? ` class="bloqueo"` : ""}>${f.map((v) => `<td>${esc(v)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`
  : `<p class="suave">Nada para mostrar.</p>`);

function resultadoAccion(a) {
  const r = a.resultado;
  if (a.estado === "fallida") return `<p class="rojo">${esc(r.error || "")}</p>`;
  if (a.estado !== "ejecutada") return "";
  const partes = [];
  if (r.version_reglas) partes.push(`Reglas del proyecto: versión ${r.version_reglas}.`);
  if (r.version) partes.push(`Quedó la revisión ${r.version} en borrador.`);
  (r.recalculos || []).filter((x) => x.version).forEach((x) => partes.push(`${x.nombre}: revisión ${x.version}.`));
  (r.documentos || []).forEach((d) => {
    const n = Object.values(d.resumen.hallazgos || {}).reduce((s, x) => s + x, 0);
    partes.push(`Documento ${d.documento}: ${n} hallazgos en la bandeja` + (d.errores.length ? `, con ${d.errores.length} páginas que no se pudieron leer` : "") + ".");
  });
  return partes.length ? `<p>${esc(partes.join(" "))}</p>` : "";
}

function tarjetaAccion(a) {
  const v = a.tipo === "consulta" ? a.resultado : a.vista_previa;
  const pendiente = a.estado === "propuesta", aprobados = v.aprobados || [], bloqueos = v.bloqueos || [];
  const reciente = pendiente || asistenteAbierto.nuevas.includes(a.id);
  const detalle = `${v.texto ? `<p>${esc(v.texto)}</p>` : ""}${(v.tablas || []).map(tablaAsistente).join("")}
    ${bloqueos.length ? `<p class="aviso error">Aparecen bloqueos nuevos: ${esc(bloqueos.join("; "))}</p>` : ""}
    ${aprobados.length ? `<div class="aviso"><strong>Toca algo aprobado</strong><ul>${aprobados.map((t) => `<li>${esc(t)}</li>`).join("")}</ul></div>` : ""}`;
  return `<article class="accion ${esc(a.estado)}">
    <h3>${esc(a.titulo)} <span class="etiqueta ${pendiente ? "supuesto" : "leido"}">${esc(ESTADO_ACCION[a.estado] || a.estado)}</span></h3>
    <p>${esc(a.descripcion)}<br><span class="suave">Pedido: «${esc(a.pedido)}» · ${esc(a.creado.replace("T", " "))} · intérprete ${esc(a.proveedor)}</span></p>
    ${resultadoAccion(a)}
    ${reciente ? detalle : `<details><summary class="boton">${a.tipo === "consulta" ? "Ver la respuesta" : "Ver la vista previa"}</summary>${detalle}</details>`}
    ${pendiente ? `<form data-asistenteconfirmar="${a.id}">
      ${aprobados.length ? `<label class="casilla"><input type="checkbox" name="acepto_aprobados" required> Entiendo que lo aprobado no se modifica y que se crea una revisión nueva</label>` : ""}
      <p class="linea"><button class="principal" ${asistenteAbierto.ocupado ? "disabled" : ""}>Confirmar y aplicar</button>${boton("asistentedescartar", a.id, "Descartar")}</p></form>` : ""}
  </article>`;
}

function configuracionAsistente(a) {
  const c = a.configuracion, claude = c.proveedor === "claude";
  return `<details class="config-asistente"><summary class="boton">Intérprete: ${claude ? `Claude (${esc(c.modelo)}), por internet` : "local, sin internet"}</summary>
    <p>${esc(c.que_se_envia)}</p>
    <details><summary class="boton">Ver exactamente qué resumen se enviaría de este proyecto</summary><pre>${esc(JSON.stringify(a.se_enviaria, null, 2))}</pre></details>
    ${claude ? `<p>${boton("asistentelocal", 1, "Desactivar Claude y usar el intérprete local")}</p>`
      : `<form id="asistenteclaude">${campo("modelo", "Modelo", c.modelo)}
        <label class="casilla"><input type="checkbox" name="acepto_envio" required> Acepto que se envíen esos datos a Anthropic</label>
        <button ${c.sdk_instalado ? "" : "disabled"}>Activar Claude</button></form>
        ${c.sdk_instalado ? "" : `<p class="suave">No está disponible en esta instalación: falta el paquete «anthropic». El intérprete local funciona igual.</p>`}`}
  </details>`;
}

function vistaAsistente() {
  const a = asistenteAbierto;
  const p = proyectos.find((x) => x.id === a.proyecto);
  const barra = `<p class="linea">${boton("cerrarasistente", 1, "Volver al proyecto")}<span>${esc(p ? p.nombre : "")}</span></p>`;
  if (!a.configuracion) return barra + "<p>Cargando…</p>";
  const pendientes = a.historial.filter((x) => x.estado === "propuesta");
  const nuevas = a.historial.filter((x) => x.estado !== "propuesta" && a.nuevas.includes(x.id));
  const resto = a.historial.filter((x) => x.estado !== "propuesta" && !a.nuevas.includes(x.id));
  return `${barra}
    <form id="asistentepedir" class="pedido"><label>¿Qué necesitás?
      <textarea name="pedido" rows="2" maxlength="500" required placeholder="Por ejemplo: agregá dos estantes al M1">${esc(a.pedido)}</textarea></label>
      <button class="principal" ${a.ocupado ? "disabled" : ""}>${a.ocupado ? "Un momento…" : "Pedir"}</button></form>
    <p class="ejemplos">${EJEMPLOS_ASISTENTE.map((t) => boton("asistenteejemplo", esc(t), esc(t))).join(" ")}</p>
    <p class="suave">Las consultas se responden enseguida. Los cambios se muestran antes y no se aplican hasta que los confirmes. El asistente no valida, libera ni borra.</p>
    ${a.texto ? `<p class="aviso">${esc(a.texto)}</p>` : ""}
    ${nuevas.map(tarjetaAccion).join("")}
    ${pendientes.length ? `<h2>Para confirmar (${pendientes.length})</h2>${pendientes.map(tarjetaAccion).join("")}` : ""}
    ${configuracionAsistente(a)}
    <h2>Anteriores</h2>${resto.map(tarjetaAccion).join("") || `<p class="suave">Todavía no hay pedidos anteriores.</p>`}`;
}

async function conAsistente(fn) {
  const a = asistenteAbierto;
  if (a.ocupado) return;
  a.ocupado = true; dibujar();
  try { await fn(a); }
  catch (x) { avisar(x.message); }
  finally {
    a.ocupado = false;
    if (asistenteAbierto === a) await cargarAsistente();
  }
}

document.addEventListener("click", async (e) => {
  const d = e.target.closest("button")?.dataset;
  if (!d) return;
  if (d.abrirasistente) { avisar(""); return abrirAsistente(Number(d.abrirasistente)); }
  if (d.cerrarasistente) { asistenteAbierto = null; proyectoDatos = null; avisar(""); dibujar(); return cargarProyectoDatos(); }
  if (d.asistenteejemplo) { asistenteAbierto.pedido = d.asistenteejemplo; dibujar(); return document.querySelector("#asistentepedir textarea").focus(); }
  if (d.asistentedescartar) return conAsistente(async () => { await api(`asistente/acciones/${d.asistentedescartar}/descartar`, {}); avisar("Descartada: no se cambió nada.", "ok"); });
  if (d.asistentelocal) return conAsistente(async () => { await api("asistente/configuracion", { proveedor: "local" }); avisar("Claude quedó desactivado: no se envía nada por internet.", "ok"); });
});

document.addEventListener("input", (e) => { if (e.target.closest("#asistentepedir")) asistenteAbierto.pedido = e.target.value; });

document.addEventListener("submit", (e) => {
  const id = e.target.dataset.asistenteconfirmar;
  if (!id && !["asistentepedir", "asistenteclaude"].includes(e.target.id)) return;
  e.preventDefault();
  const envio = Object.fromEntries(new FormData(e.target)); // antes de redibujar: el formulario desaparece
  if (id) return conAsistente(async (a) => {
    await api(`asistente/acciones/${id}/confirmar`, { acepto_aprobados: Boolean(envio.acepto_aprobados) });
    a.nuevas = [Number(id)]; a.texto = "";
    catalogoDatos = null;
    avisar("Listo. Quedó registrado en el historial.", "ok");
  });
  if (e.target.id === "asistenteclaude") return conAsistente(async () => {
    await api("asistente/configuracion", { proveedor: "claude", modelo: envio.modelo, acepto_envio: Boolean(envio.acepto_envio) });
    avisar("Claude quedó activado. Podés desactivarlo cuando quieras.", "ok");
  });
  conAsistente(async (a) => {
    avisar("");
    const r = await api(`asistente/proyectos/${a.proyecto}/pedir`, { pedido: envio.pedido });
    a.texto = r.texto; a.nuevas = r.acciones.map((x) => x.id);
    if (r.acciones.length) a.pedido = "";
  });
});
