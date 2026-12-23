"use strict";
// Editor 2D (Fase 7, §12): árbol del mueble, plano original con capas de evidencia, esquema del modelo y
// corrección de medidas con vista previa. Nada se guarda sin "Aplicar": cada corrección crea una revisión
// nueva y conserva lo que decía el plano.
let editorAbierto = null, editorDatos = null, editorSel = null, editorVista = "frente", editorPagina = 0;
let editorCambios = {}, editorPrevia = null;
const editorCapas = { vistas: true, cotas: true, seleccion: true };
const FUENTE_CAMPO = { VECTOR_DERIVED: ["del plano", "leido"], MANUAL: ["corregido", "supuesto"] };

async function abrirEditor(instancia, codigo) {
  editorAbierto = instancia; editorDatos = null; editorCambios = {}; editorPrevia = null; editorPagina = 0;
  editorSel = null;
  dibujar();
  await cargarEditor();
  if (codigo) elegirPieza(codigo);
}

async function cargarEditor() {
  try { editorDatos = await api(`incremental/instancias/${editorAbierto}/editor`); dibujar(); }
  catch (x) { editorAbierto = null; avisar(x.message); dibujar(); }
}

function elegirPieza(codigo) {
  const elementos = editorDatos.esquema.frente.elementos.concat(editorDatos.esquema.lateral.elementos)
    .filter((e) => e.codigos.includes(codigo));
  const campos = new Set(["profundidad"]);
  for (const e of elementos) {
    if (e.indice !== undefined) { campos.add(`modulos.${e.indice}.ancho`); campos.add(`modulos.${e.indice}.alto`); }
    if (e.campo) campos.add(e.campo);
    if (e.tipo === "puerta") campos.add(e.campo.replace(/ancho$/, "alto"));
  }
  const p = editorDatos.piezas.find((x) => x.codigo === codigo);
  const modulo = editorDatos.lectura.modulos.findIndex((m) => m.nombre === p?.modulo);
  if (!elementos.length && modulo >= 0) { campos.add(`modulos.${modulo}.ancho`); campos.add(`modulos.${modulo}.alto`); }
  editorSel = { codigos: [codigo], campos: [...campos] };
  dibujar();
}

function elegirCampos(campos) {
  const codigos = editorDatos.esquema.frente.elementos.filter((e) => campos.includes(e.campo)).flatMap((e) => e.codigos);
  editorSel = { codigos, campos };
  dibujar();
}

const seleccionado = (codigos) => editorSel && codigos.some((c) => editorSel.codigos.includes(c));
const campoElegido = (campos) => editorSel && !editorSel.todos && campos.some((c) => editorSel.campos.includes(c));

function vistaArbolMueble(d) {
  if (!d.arbol.length) return `<p class="suave">Todavía no hay despiece: corregí lo que falta y aplicá.</p>`;
  return `<ul class="arbol">${d.arbol.map((m) => `<li><strong>${esc(m.codigo)} · ${esc(m.modulo)}</strong><ul>
    ${m.componentes.map((c) => `<li>${esc(c.componente)}<ul>${c.piezas.map((p) => `<li><button type="button" class="enlace ${seleccionado([p.codigo]) ? "activo" : ""}" data-editorpieza="${esc(p.codigo)}">${esc(p.codigo)} ${esc(p.nombre)}${p.cantidad > 1 ? ` ×${p.cantidad}` : ""}</button></li>`).join("")}</ul></li>`).join("")}
  </ul></li>`).join("")}</ul>`;
}

function vistaLienzo(d) {
  if (!d.evidencias.length) return `<p class="suave">No hay páginas del plano vinculadas a este mueble.</p>`;
  const pg = d.evidencias[Math.min(editorPagina, d.evidencias.length - 1)];
  const caja = (c, clase, attrs = "", titulo = "") => c ? `<rect class="${clase}" x="${c[0]}" y="${c[1]}" width="${c[2]}" height="${c[3]}" ${attrs}>${titulo ? `<title>${titulo}</title>` : ""}</rect>` : "";
  const vistas = editorCapas.vistas ? pg.vistas.map((v) => caja(v.caja, `capa-vista${editorCapas.seleccion && editorSel && !editorSel.todos ? " resaltada" : ""}`)).join("") : "";
  const cotas = editorCapas.cotas ? pg.cotas.map((c) => caja(c.caja, `capa-cota${editorCapas.seleccion && campoElegido(c.campos) ? " resaltada" : ""}`,
    `data-editorcota="${c.id}"`, `${esc(c.texto)} = ${c.valor_mm} mm (${esc(c.tipo_fuente)}, ${c.confianza}%)${c.campos.length ? " · " + c.campos.map((k) => esc(d.campos.find((x) => x.campo === k)?.texto || k)).join(", ") : ""}`)).join("") : "";
  return `<div class="linea herramientas">
      ${d.evidencias.length > 1 ? `<label>Página<select id="editor-pagina">${d.evidencias.map((p, i) => `<option value="${i}" ${i === editorPagina ? "selected" : ""}>${esc(p.documento)} v${p.version} · p.${p.pagina}</option>`).join("")}</select></label>` : `<span class="suave">${esc(pg.documento)} v${pg.version} · página ${pg.pagina}</span>`}
      ${Object.entries({ vistas: "Vistas", cotas: "Cotas", seleccion: "Selección" }).map(([k, t]) => `<label class="tilde"><input type="checkbox" data-editorcapa="${k}" ${editorCapas[k] ? "checked" : ""}> ${t}</label>`).join("")}
    </div>
    <div class="lienzo-editor"><img src="${pg.imagen}" alt="Plano ${esc(pg.documento)}, página ${pg.pagina}">
      <svg viewBox="0 0 100 100" preserveAspectRatio="none">${vistas}${cotas}</svg></div>
    <p class="suave">${pg.cotas.length} cotas leídas en las vistas de este mueble. Tocá una cota para ver qué medida del modelo sale de ella.</p>`;
}

function vistaEsquema(d) {
  const botones = `<div class="linea herramientas">${[["frente", "Frente"], ["planta", "Planta"], ["lateral", "Lateral"], ["3d", "3D"]].map(([k, t]) => `<button type="button" class="chico ${editorVista === k ? "activo" : ""}" data-editorvista="${k}">${t}</button>`).join("")}
      ${editorPrevia ? `<span class="etiqueta supuesto">Vista previa: todavía no se guardó</span>` : ""}</div>`;
  if (editorVista === "3d") return botones + vistaModelo3d(editorPrevia ? editorPrevia.modelo3d : d.modelo3d);
  const esquema = editorPrevia ? editorPrevia.esquema : d.esquema, v = esquema[editorVista];
  const m = Math.max(v.ancho, v.alto, 1) * 0.12, fs = Math.max(v.ancho, v.alto, 1) / 32;
  // un elemento se resalta si es la pieza elegida; si se eligió una cota (sin piezas), el que tiene esa medida
  const activo = (e) => seleccionado(e.codigos) || (editorSel && !editorSel.codigos.length && e.campo && campoElegido([e.campo]));
  const orden = (e) => ({ modulo: 0, puerta: 1 })[e.tipo] ?? 2; // las puertas debajo: el interior se ve y se elige
  const rects = v.elementos.map((e, i) => [e, i]).sort((a, b) => orden(a[0]) - orden(b[0])).map(([e, i]) => `<rect class="esq ${e.tipo}${e.aproximado ? " aprox" : ""}${activo(e) ? " activo" : ""}"
      x="${e.x}" y="${e.y}" width="${Math.max(e.w, 1)}" height="${Math.max(e.h, 1)}" data-editoresquema="${i}"><title>${esc(e.modulo || "")} · ${esc(e.tipo)}${e.codigos.length ? " · " + e.codigos.map(esc).join(", ") : ""}</title></rect>`).join("");
  const cotas = esquema.cotas.filter((c) => c.vista === editorVista).map((c) => {
    const activa = c.campo && campoElegido([c.campo]) ? " activa" : "";
    if (c.eje === "x") {
      const y = c.en + m * 0.4;
      return `<g class="cota${activa}"><line x1="${c.desde}" y1="${y}" x2="${c.hasta}" y2="${y}"/><text x="${(c.desde + c.hasta) / 2}" y="${y - fs * 0.3}" font-size="${fs}" text-anchor="middle">${c.valor ?? "?"}</text></g>`;
    }
    const x = c.en + m * 0.4;
    return `<g class="cota${activa}"><line x1="${x}" y1="${c.desde}" x2="${x}" y2="${c.hasta}"/><text x="${x + fs * 0.3}" y="${(c.desde + c.hasta) / 2}" font-size="${fs}">${c.valor ?? "?"}</text></g>`;
  }).join("");
  return `${botones}
    <svg class="esquema" viewBox="${-m} ${-m} ${v.ancho + 2 * m} ${v.alto + 2 * m}">${rects}${cotas}</svg>
    <p class="suave">${esc(esquema.aviso)}</p>`;
}

function vistaSeleccion(d) {
  if (!editorSel) return `<p class="suave">Elegí una pieza en el árbol, en el esquema o una cota en el plano.</p>`;
  const piezas = d.piezas.filter((p) => editorSel.codigos.includes(p.codigo));
  return piezas.map((p) => `<div class="ficha"><strong>${esc(p.codigo)} · ${esc(p.modulo)} · ${esc(p.nombre)}</strong>
    <p>${p.cantidad} × ${p.largo} × ${p.ancho} × ${p.espesor ?? "?"} mm · ${p.material ? esc(p.material) : `<span class="etiqueta conflicto">sin material</span>`}</p>
    ${p.formula?.largo ? `<p class="suave">Largo: ${esc(p.formula.largo)}<br>Ancho: ${esc(p.formula.ancho)}</p>` : ""}
    ${p.correcciones.length ? `<p class="suave">Usa ${p.correcciones.length === 1 ? "una medida corregida" : `${p.correcciones.length} medidas corregidas`} a mano.</p>` : ""}</div>`).join("");
}

function vistaCampos(d) {
  const lista = editorSel ? d.campos.filter((c) => editorSel.campos.includes(c.campo)) : d.campos.filter((c) => c.exterior);
  const fila = (c) => {
    const [fuente, clase] = FUENTE_CAMPO[c.fuente];
    const valor = editorCambios[c.campo] ?? (c.valor ?? "");
    return `<tr class="${editorCambios[c.campo] !== undefined ? "cambiado" : ""}"><td>${esc(c.texto)}<br>
        <span class="etiqueta ${clase}">${fuente}</span>${c.revisado ? ` <span class="etiqueta leido">revisado</span>` : ""}
        ${c.fuente === "MANUAL" ? `<br><span class="suave">el plano dice ${c.valor_plano ?? "nada"}${c.correccion?.motivo ? ` · «${esc(c.correccion.motivo)}»` : ""}</span>` : ""}</td>
      <td><span class="valor-campo"><input class="corto" data-editorcampo="${esc(c.campo)}" value="${esc(valor)}" inputmode="decimal" aria-label="${esc(c.texto)}"> <span class="suave">${c.unidad === "mm" ? "mm" : "u."}</span></span>
        ${c.fuente === "MANUAL" ? boton("editorretirar", esc(c.campo), "Volver al plano") : !c.revisado && c.valor !== null ? boton("editorconfirmar", esc(c.campo), "Coincide con el plano") : ""}</td></tr>`;
  };
  return `<h3>${editorSel ? "Medidas de lo elegido" : "Medidas exteriores"}</h3>
    ${tabla(["Medida", "Valor"], lista.map(fila), "Nada para corregir en esta selección.")}
    ${editorSel ? `<p>${boton("editortodos", 1, "Ver las medidas exteriores")}</p>` : `<p>${boton("editortodos", 2, "Ver también puertas, cajones y cantidades")}</p>`}`;
}

function vistaPrevia() {
  const n = Object.keys(editorCambios).length;
  if (!n) return "";
  if (!editorPrevia) return `<p class="linea">${boton("editorprevia", 1, `Vista previa (${n} ${n === 1 ? "cambio" : "cambios"})`)} ${boton("editordescartar", 1, "Descartar")}</p>`;
  const p = editorPrevia;
  return `<section class="aviso"><strong>Vista previa</strong>
    <ul>${p.campos.map((c) => `<li>${esc(c.texto)}: ${c.antes ?? "—"} → <strong>${c.despues}</strong> <span class="suave">(plano: ${c.plano ?? "no lo indica"})</span></li>`).join("")}</ul>
    ${p.cambios.length ? `<p><strong>Piezas afectadas:</strong><br>${p.cambios.map((c) => `${esc(c.que)}: ${esc(c.antes ?? "no estaba")} → ${esc(c.despues ?? "ya no está")}`).join("<br>")}</p>` : `<p class="suave">No cambia ninguna pieza.</p>`}
    ${p.nuevos_bloqueos.length ? `<p class="error"><strong>Quedaría bloqueado:</strong><br>${p.nuevos_bloqueos.map((b) => esc(b.texto)).join("<br>")}</p>` : ""}
    <form class="linea" data-editoraplicar="1"><label>Motivo de la corrección<input name="motivo" required maxlength="300" placeholder="por ejemplo: medido en obra"></label>
      <button class="principal">Aplicar (revisión nueva)</button></form>
    <p>${boton("editordescartar", 1, "Descartar")}</p></section>`;
}

function vistaEditor() {
  const d = editorDatos;
  if (!d) return "<p>Cargando el editor…</p>";
  const problemas = d.conflictos.concat(d.coherencia);
  return `<p class="linea">${boton("cerrareditor", 1, "Volver al proyecto")}<span><strong>${esc(d.instancia.nombre || "Mueble")}</strong>
      ${d.revision ? `· revisión ${d.revision.version} ${etiquetaReceta(d.revision.estado)}` : "· sin despiece todavía"}</span></p>
    ${problemas.length ? `<div class="aviso error">${problemas.map((x) => esc(x.texto)).join("<br>")}</div>` : ""}
    <div class="editor2d">
      <aside class="panel relleno"><h3>Árbol del mueble</h3>${vistaArbolMueble(d)}</aside>
      <section class="panel relleno centro">${vistaLienzo(d)}<h3>Modelo</h3>${vistaEsquema(d)}</section>
      <aside class="panel relleno">${vistaSeleccion(d)}${vistaCampos(d)}<div id="editor-acciones">${vistaPrevia()}</div>
        <details><summary class="relleno">Correcciones (${d.historial.length})</summary>
          ${tabla(["Fecha", "Medida", "Qué", "Motivo"], d.historial.slice().reverse().map((h) => `<tr><td>${esc(h.creado.replace("T", " "))}</td><td>${esc(h.texto)}</td>
            <td>${h.tipo === "correccion" ? `${h.valor_anterior ?? "—"} → ${h.valor_nuevo}` : h.tipo === "confirmacion" ? "coincide con el plano" : `vuelve al plano (${h.valor_nuevo ?? "—"})`}</td><td class="suave">${esc(h.motivo)}</td></tr>`), "Sin correcciones. Lo que se corrige no se borra.")}
        </details></aside>
    </div>`;
}

function vistaArbolProyecto(arbol) {
  if (!arbol || !arbol.length) return "";
  return `<details><summary class="relleno">Árbol del proyecto</summary><ul class="arbol">
    ${arbol.map((g) => `<li><strong>${esc(g.ambiente)}</strong><ul>${g.muebles.map((m) => `<li><button type="button" class="enlace" data-abrireditor="${m.id}">${esc(m.codigo ? m.codigo + " · " : "")}${esc(m.nombre || "Mueble")}</button>
      ${m.revision ? `<span class="suave">rev. ${m.revision}</span> ${etiquetaReceta(m.estado_receta)}` : `<span class="suave">sin despiece</span>`}
      <ul>${m.modulos.map((mo) => `<li>${esc(mo.codigo)} · ${esc(mo.modulo)}<ul>${mo.componentes.map((c) => `<li>${esc(c.componente)}: ${c.piezas.map((p) => `<button type="button" class="enlace" data-abrireditor="${m.id}/${esc(p.codigo)}">${esc(p.codigo)}</button>`).join(" ")}</li>`).join("")}</ul></li>`).join("")}</ul></li>`).join("") || `<li class="suave">sin muebles</li>`}</ul></li>`).join("")}
  </ul></details>`;
}

document.addEventListener("click", async (e) => {
  const cota = e.target.closest("[data-editorcota]");
  if (cota && editorDatos) {
    const c = editorDatos.evidencias.flatMap((p) => p.cotas).find((x) => String(x.id) === cota.dataset.editorcota);
    if (c) { elegirCampos(c.campos); avisar(c.campos.length ? "" : `La cota ${c.texto} no coincide con ninguna medida del modelo.`, "ok"); }
    return;
  }
  const elemento = e.target.closest("[data-editoresquema]");
  if (elemento && editorDatos) {
    const esquema = editorPrevia ? editorPrevia.esquema : editorDatos.esquema;
    const x = esquema[editorVista].elementos[Number(elemento.dataset.editoresquema)];
    if (x.codigos.length) return elegirPieza(x.codigos[0]);
    if (x.campo) return elegirCampos([x.campo]);
    return;
  }
  const d = e.target.closest("button")?.dataset;
  if (!d) return;
  if (d.abrireditor) { const [id, codigo] = d.abrireditor.split("/"); return abrirEditor(Number(id), codigo); }
  if (d.cerrareditor) { editorAbierto = editorDatos = editorPrevia = null; editorCambios = {}; return cargarProyectoDatos(); }
  if (d.editorpieza) return elegirPieza(d.editorpieza);
  if (d.editorvista) { editorVista = d.editorvista; return dibujar(); }
  if (d.editortodos) { editorSel = d.editortodos === "2" ? { codigos: [], campos: editorDatos.campos.map((c) => c.campo), todos: true } : null; return dibujar(); }
  if (d.editordescartar) { editorCambios = {}; editorPrevia = null; avisar(""); return dibujar(); }
  if (d.editorprevia) {
    try { editorPrevia = await api(`incremental/instancias/${editorAbierto}/correcciones/vista-previa`, { cambios: editorCambios }); avisar(""); }
    catch (x) { editorPrevia = null; avisar(x.message); }
    return dibujar();
  }
  if (d.editorconfirmar || d.editorretirar) {
    try {
      if (d.editorconfirmar) await api(`incremental/instancias/${editorAbierto}/confirmar-campos`, { campos: [d.editorconfirmar] });
      else {
        const motivo = window.prompt("¿Por qué vuelve a valer lo que dice el plano?");
        if (!motivo) return;
        await api(`incremental/instancias/${editorAbierto}/correcciones/retirar`, { campo: d.editorretirar, motivo });
      }
      editorCambios = {}; editorPrevia = null;
      await cargarEditor();
      return avisar(d.editorconfirmar ? "Revisado: coincide con el plano (revisión nueva de la receta)." : "La medida vuelve a ser la del plano (revisión nueva). La corrección queda en el historial.", "ok");
    } catch (x) { return avisar(x.message); }
  }
});

document.addEventListener("input", (e) => {
  const campo = e.target.dataset?.editorcampo;
  if (!campo || !editorDatos) return;
  const original = editorDatos.campos.find((c) => c.campo === campo);
  if (String(original.valor ?? "") === e.target.value.trim()) delete editorCambios[campo];
  else editorCambios[campo] = e.target.value.trim();
  editorPrevia = null;
  e.target.closest("tr")?.classList.toggle("cambiado", campo in editorCambios);
  const lugar = document.getElementById("editor-acciones");
  if (lugar) lugar.innerHTML = vistaPrevia();
});

document.addEventListener("change", (e) => {
  if (e.target.dataset?.editorcapa) { editorCapas[e.target.dataset.editorcapa] = e.target.checked; return dibujar(); }
  if (e.target.id === "editor-pagina") { editorPagina = Number(e.target.value); return dibujar(); }
});

document.addEventListener("submit", async (e) => {
  if (!e.target.dataset.editoraplicar) return;
  e.preventDefault();
  const motivo = new FormData(e.target).get("motivo");
  try {
    const r = await api(`incremental/instancias/${editorAbierto}/correcciones`, { cambios: editorCambios, motivo });
    editorCambios = {}; editorPrevia = null;
    await cargarEditor();
    avisar(`Corrección aplicada: revisión ${r.version} de la receta (${r.cambios.length} piezas cambiaron). Lo que decía el plano queda guardado.`, "ok");
  } catch (x) { avisar(x.message); }
});
