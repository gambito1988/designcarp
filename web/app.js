"use strict";
const SECCIONES = ["Inicio", "Planos", "Proyectos", "Presupuestos", "Clientes", "Materiales", "Recetas", "Configuración"];
let datos, seccion = "Inicio", abierto = null, hoja = false;
let cortes = null, ajusteCorte = { kerf: "4", margen: "10", sobrante: "100" };
let analisis = null, visor = null, trabajo = { presupuesto: "", receta: "", valores: {}, activo: "ancho", sumar: false, zoom: 100 };
let receta = null, linea = null, material = null, cliente = null, nuevo = null, editando = null;

const $ = (id) => document.getElementById(id);
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const pesos = (c) => (c / 100).toLocaleString("es-AR", { style: "currency", currency: "ARS" });
const dec = (n, d) => (n / 10 ** d).toLocaleString("es-AR", { useGrouping: false, maximumFractionDigits: d });
const dia = (iso) => iso.split("-").reverse().join("/");

async function api(ruta, cuerpo, metodo) {
  const r = await fetch("/api/" + ruta, cuerpo === undefined && !metodo ? {} :
    { method: metodo || "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(cuerpo || {}) });
  const j = await r.json().catch(() => ({ error: "Error del programa." }));
  if (!r.ok) throw new Error(j.error);
  return j;
}

function avisar(mensaje, tipo = "error") {
  $("aviso").innerHTML = mensaje ? `<p class="aviso ${tipo}">${esc(mensaje)}</p>` : "";
}

async function recargar() {
  datos = await api("datos");
  catalogoDatos = null; // el catálogo usa los materiales: se vuelve a pedir al verlo
  dibujar();
}

const campo = (nombre, etiqueta, valor = "", extra = "required") =>
  `<label>${etiqueta}<input name="${nombre}" value="${esc(valor)}" ${extra}></label>`;
const lista = (nombre, etiqueta, opciones, valor = "", extra = "required") =>
  `<label>${etiqueta}<select name="${nombre}" ${extra}>${opciones.map(([v, t]) => `<option value="${v}" ${String(v) === String(valor ?? "") ? "selected" : ""}>${esc(t)}</option>`).join("")}</select></label>`;
const oculto = (n, v) => `<input type="hidden" name="${n}" value="${esc(v)}">`;
const boton = (attr, valor, texto) => `<button type="button" class="chico" data-${attr}="${valor}">${texto}</button>`;
const entradaPrecio = (tipo, id, valor, nombre) =>
  `<input class="precio-fila" inputmode="decimal" data-precio="${tipo}/${id}" value="${valor ? dec(valor, 2) : ""}" placeholder="0" aria-label="Precio de ${esc(nombre)}">`;
const MODOS = [["venta", "Margen sobre el precio de venta"], ["costo", "Recargo sobre el costo"]];
const opcionesMat = () => datos.materiales.map((m) => [m.id, m.nombre]);

// Medidas de un mueble o receta, en mm
const MEDIDAS = [["ancho", "Ancho A (mm)", 0], ["alto", "Alto H (mm)", 0], ["prof", "Profundidad P (mm)", 0],
  ["espesor", "Espesor caja E (mm)", 1], ["zocalo", "Zócalo Z (mm)", 0], ["luz", "Luz entre frentes L (mm)", 1],
  ["puertas", "Puertas NP", 0], ["estantes", "Estantes NE", 0], ["cajones", "Cajones NC", 0]];
const camposMedidas = (v) => MEDIDAS.map(([n, t, d]) => campo(n, t, v[n] === undefined ? "" : dec(v[n], d))).join("");

function formCliente(c) {
  const v = c || {};
  return formulario(c ? `clientes/${c.id}` : "clientes",
    campo("nombre", "Nombre", v.nombre || "") +
    campo("telefono", "Teléfono", v.telefono || "", "") +
    campo("domicilio", "Domicilio", v.domicilio || "", ""),
    c ? "Guardar cambios" : "Agregar cliente") + (c ? `<p>${boton("cliente", "", "Cancelar")}</p>` : "");
}

function formMaterial(m) {
  const v = m || {};
  return formulario(m ? `materiales/${m.id}` : "materiales", campo("nombre", "Material", v.nombre) +
    lista("unidad", "Unidad", ["placa", "metro", "m²", "unidad", "juego"].map((u) => [u, u]), v.unidad) +
    campo("precio", "Precio ($)", m ? dec(v.precio, 2) : "") +
    lista("veta", "Veta (placas)", [[0, "Sin veta: se puede girar"], [1, "Con veta: no girar"]], v.veta || 0) +
    campo("espesor", "Espesor (mm, placas)", v.espesor ? dec(v.espesor, 1) : "", "") +
    campo("largo", "Largo de placa (mm)", v.largo || "", "") + campo("ancho", "Ancho de placa (mm)", v.ancho || "", "") +
    lista("categoria", "Categoría en el catálogo", [["", "Sin categoría"], ["placa", "Placa"], ["canto", "Canto"], ["herraje", "Herraje"], ["otro", "Otro"]], v.categoria || "", "") +
    campo("codigo", "Código", v.codigo || "", "") + campo("fabricante", "Fabricante", v.fabricante || "", "") +
    campo("material", "Material (melamina, MDF…)", v.material || "", "") + campo("acabado", "Acabado", v.acabado || "", "") +
    lista("disponible", "Disponibilidad", [[1, "Disponible"], [0, "No disponible"]], v.disponible ?? 1, "") +
    campo("canto_espesor", "Espesor del canto (mm)", v.canto_espesor ? dec(v.canto_espesor, 1) : "", "") +
    campo("canto_ancho", "Ancho del canto (mm)", v.canto_ancho || "", "") +
    campo("compatibilidad", "Compatible con (cantos)", v.compatibilidad || "", ""),
    m ? "Guardar cambios" : "Agregar material") + (m ? `<p>${boton("material", "", "Cancelar")}</p>` : "");
}

function formLinea(r, tipo, l) {
  const v = l || {}, ruta = l ? `lineas/${l.id}` : `recetas/${r.id}/lineas`;
  const lados = [0, 1, 2].map((n) => [n, n]);
  let c = oculto("tipo", tipo) + campo("nombre", { pieza: "Pieza", herraje: "Herraje", superficie: "Superficie o largo" }[tipo], v.nombre) +
    lista("material_id", "Material", opcionesMat(), v.material_id) + campo("cantidad", "Cantidad (número o fórmula)", v.cantidad);
  if (tipo === "superficie") c += campo("largo", "Largo (fórmula)", v.largo) + campo("ancho", "Ancho (fórmula)", v.ancho);
  if (tipo === "pieza") c += campo("largo", "Largo (fórmula)", v.largo) + campo("ancho", "Ancho (fórmula)", v.ancho) +
    lista("canto_id", "Tapacanto", [["", "Sin tapacanto"], ...opcionesMat()], v.canto_id, "") +
    lista("canto_largos", "Lados largos con canto", lados, v.canto_largos || 0) +
    lista("canto_anchos", "Lados cortos con canto", lados, v.canto_anchos || 0);
  return formulario(ruta, c, l ? "Guardar cambios" : `Agregar ${tipo}`) + (l ? `<p>${boton("linea", "", "Cancelar")}</p>` : "");
}

function vistaReceta(r) {
  const nombreMat = (id) => esc(datos.materiales.find((m) => m.id === id)?.nombre);
  const l = r.lineas.find((x) => x.id === linea);
  return `<p class="linea">${boton("receta", "", "Volver a recetas")}${boton("duplicar", r.id, "Duplicar")}${boton("borrar", "recetas/" + r.id, "Borrar receta")}</p>` +
    formulario(`recetas/${r.id}`, campo("nombre", "Nombre", r.nombre) + camposMedidas(r) + campo("horas", "Horas de mano de obra por unidad", dec(r.horas, 3)), "Guardar medidas") +
    `<p class="suave">En las fórmulas usá A, H, P, E, Z, L, NP, NE, NC con + - * / y paréntesis. BIS(alto) calcula las bisagras de una puerta. Ejemplo: (A-2*E)/NP</p>` +
    tabla(["Pieza o herraje", "Material", "Cantidad", "Largo", "Ancho", "Cantos", ""], r.lineas.map((x) =>
      `<tr><td>${esc(x.nombre)}</td><td>${nombreMat(x.material_id)}</td><td>${esc(x.cantidad)}</td><td>${esc(x.largo)}</td><td>${esc(x.ancho)}</td>
       <td>${x.canto_id ? `${x.canto_largos}L + ${x.canto_anchos}C` : ""}</td><td>${boton("linea", x.id, "Editar")} ${boton("borrar", "lineas/" + x.id, "Quitar")}</td></tr>`), "Sin piezas.") +
    (l ? formLinea(r, l.tipo, l) : datos.materiales.length ? formLinea(r, "pieza") + formLinea(r, "herraje") + `<p class="suave">Superficie o largo: para materiales cargados por m² o por metro (mesadas, vidrio, LED).</p>` + formLinea(r, "superficie") : "<p>Primero cargá materiales.</p>");
}

function formMueble(p) {
  const m = p.muebles.find((x) => x.id === editando);
  const r = datos.recetas.find((x) => x.id === (nuevo || m?.receta_id));
  const elegir = `<label>Agregar mueble desde receta<select id="elegir"><option value="">Elegí una receta</option>${datos.recetas.map((x) => `<option value="${x.id}">${esc(x.nombre)}</option>`).join("")}</select></label>`;
  if (!r) return datos.recetas.length ? `<div class="panel-form">${elegir}</div>` : `<p>Creá una receta en la sección Recetas.</p>`;
  const v = m ? { ...m.datos.medidas } : r;
  const usados = [...new Set(r.lineas.flatMap((x) => [x.material_id, x.canto_id]).filter(Boolean))];
  const cambios = usados.map((id) => lista(`cambio_${id}`, `Reemplazar: ${esc(datos.materiales.find((x) => x.id === id)?.nombre)}`,
    [["", "Sin cambio"], ...opcionesMat()], m?.datos.cambios[id], "")).join("");
  return formulario(`presupuestos/${p.id}/muebles`, oculto("receta_id", r.id) + oculto("reemplaza", m?.id || "") +
    campo("nombre", "Nombre del mueble", m?.nombre || r.nombre) + campo("unidades", "Unidades iguales", m?.unidades || 1) +
    camposMedidas(v) + campo("horas", "Horas por unidad", dec(m ? m.datos.horas : r.horas, 3)) + cambios,
    m ? "Recalcular mueble" : "Agregar mueble") + `<p>${boton("cancelar", 1, "Cancelar")}</p>`;
}

const CAMPOS_PLANO = [...MEDIDAS, ["unidades", "Unidades iguales", 0], ["horas", "Horas por unidad", 3]];

function valoresReceta(r) {
  const v = { nombre: r.nombre, unidades: "1", horas: dec(r.horas, 3) };
  MEDIDAS.forEach(([n, , d]) => { v[n] = dec(r[n], d); });
  return v;
}

function listaDetectados(a, plano, pagina) {
  if (a.error) return `<p class="rojo">${esc(a.error)}</p>`;
  if (a.general) return `<p>Planta general. Ambientes: ${esc(a.ambiente)}. No sugiero muebles: usá las hojas de detalle.</p>`;
  if (!a.muebles.length) return "<p>No encontré texto que indique el tipo de mueble.</p>";
  return `<ul class="detectados">${a.muebles.map((m) => `<li><strong>${esc(m.tipo)}</strong>
    <span class="etiqueta ${m.seguro ? "leido" : "supuesto"}">${m.seguro ? "Leído del plano" : "Suposición"}</span>
    <span class="suave">${esc(m.motivo)}</span><span class="linea">${m.recetas.map((nombre) => {
      const r = datos.recetas.find((x) => x.nombre === nombre);
      return r ? `<button type="button" class="chico" data-usar="${r.id}" data-en="${plano}" data-hoja-plano="${pagina}">Usar «${esc(nombre)}»</button>` : "";
    }).join("")}</span></li>`).join("")}</ul>`;
}

function vistaAnalisis() {
  const sinRecetas = datos.recetas.length ? "" : `<p class="aviso">Cargá la biblioteca en Recetas para poder usar las sugerencias.</p>`;
  const resumen = {};
  analisis.forEach((a) => (a.muebles || []).filter((m) => m.seguro).forEach((m) => {
    (resumen[m.tipo] ||= new Set()).add(a.ambiente || a.nombre);
  }));
  return `<p class="linea">${boton("cerraranalisis", 1, "Volver a planos")}</p>${sinRecetas}
    <section class="panel relleno"><h2>Leído en ${new Set(analisis.map((a) => a.plano)).size} planos (${analisis.length} hojas)</h2>
    <ul>${Object.entries(resumen).map(([t, s]) => `<li>${esc(t)}: ${esc([...s].join(", "))}</li>`).join("") || "<li>Sin tipos indicados con texto.</li>"}</ul></section>
    ${analisis.map((a) => `<section class="panel relleno"><h2>${esc(a.titulo || a.ambiente || "Hoja sin título")}</h2>
      <p class="suave">${esc(a.nombre)} · página ${a.pagina}${a.error ? "" : ` · ${a.cotas} cotas`}${a.artefactos?.length ? ` · artefactos: ${esc(a.artefactos.join(", "))}` : ""}</p>
      ${a.cotas === 0 ? `<p class="rojo">Esta hoja no tiene cotas en el texto: medidas a mano.</p>` : ""}
      ${listaDetectados(a, a.plano, a.pagina)}</section>`).join("")}`;
}

async function analizarPlanos(ids) {
  if (!ids.length) return avisar("Marcá al menos un plano.");
  avisar("Analizando planos…", "ok");
  try { analisis = await api(`planos/analisis?ids=${ids.join(",")}`); avisar(""); dibujar(); }
  catch (x) { avisar(x.message); }
}

function vistaPlano() {
  if (visor.desarme) return vistaDesarme();
  const plano = datos.planos.find((x) => x.id === visor.id);
  const borradores = datos.presupuestos.filter((p) => p.estado === "borrador");
  const p = borradores.find((x) => String(x.id) === trabajo.presupuesto) || borradores[0];
  trabajo.presupuesto = p ? String(p.id) : "";
  const r = datos.recetas.find((x) => String(x.id) === trabajo.receta);
  const cotas = visor.cotas.map((c) => `<button type="button" class="cota" data-cota="${c.mm}" title="${esc(c.texto)} m = ${c.mm} mm" aria-label="Cota ${esc(c.texto)}"
    style="left:${c.x}%;top:${c.y}%;width:${c.w}%;height:${c.h}%"></button>`).join("");
  let panel = !p ? "<p>Creá un presupuesto en borrador para agregar muebles.</p>" :
    `<label>Presupuesto<select data-trabajo="presupuesto">${borradores.map((x) => `<option value="${x.id}" ${x === p ? "selected" : ""}>N.º ${x.id} · ${esc(x.cliente)} · ${esc(x.descripcion)}</option>`).join("")}</select></label>
     <label>Receta<select data-trabajo="receta"><option value="">Elegí una receta</option>${datos.recetas.map((x) => `<option value="${x.id}" ${x === r ? "selected" : ""}>${esc(x.nombre)}</option>`).join("")}</select></label>`;
  if (p && r) panel += `<p class="suave">Elegí un campo y tocá una cota del plano. Revisá cada valor antes de agregar.</p>
    <label class="tilde"><input type="checkbox" data-trabajo="sumar" ${trabajo.sumar ? "checked" : ""}> Sumar cotas en el campo</label>` +
    formulario(`presupuestos/${p.id}/muebles`, oculto("receta_id", r.id) +
      [["nombre", "Nombre del mueble"], ...CAMPOS_PLANO].map(([n, t]) =>
        `<label>${t}<input name="${n}" data-medida="${n}" value="${esc(trabajo.valores[n])}" class="${n === trabajo.activo ? "activo" : ""}" required></label>`).join(""), "Agregar al presupuesto");
  return `<p class="linea">${boton("cerrar", 1, "Volver a planos")}${visor.pagina > 1 ? boton("pagina", visor.pagina - 1, "Anterior") : ""}
    <span>${esc(plano.nombre)} · página ${visor.pagina} de ${plano.paginas}</span>${visor.pagina < plano.paginas ? boton("pagina", visor.pagina + 1, "Siguiente") : ""}
    ${boton("zoom", -25, "Alejar")}${boton("zoom", 25, "Acercar")}
    <button type="button" class="principal" data-desarme="abrir">Desarmar en piezas</button></p>
    ${visor.cotas.length ? "" : `<p class="aviso">No encontré cotas en el texto de esta página (puede ser un plano escaneado). Cargá las medidas a mano.</p>`}
    <div class="visor"><div class="lienzo"><div id="hojaplano" style="width:${trabajo.zoom}%"><img src="${visor.imagen}" alt="Plano">${cotas}</div></div>
    <aside>${panel}<details ${r ? "" : "open"}><summary>Muebles detectados en esta hoja</summary>${listaDetectados(visor.analisis, visor.id, visor.pagina)}</details></aside></div>`;
}

async function abrirPagina(id, pagina) {
  try { visor = { id, pagina, ...(await api(`planos/${id}/pagina/${pagina}`)) }; avisar(""); dibujar(); }
  catch (x) { avisar(x.message); }
}

function usarCota(mm) {
  const e = $("vista").querySelector(`[data-medida="${trabajo.activo}"]`);
  const orden = ["ancho", "alto", "prof"];
  if (!e || ["nombre", "puertas", "estantes", "cajones", "unidades", "horas"].includes(trabajo.activo))
    return avisar("Elegí primero un campo de medida.");
  const previo = trabajo.sumar ? Number(String(e.value).replace(",", ".")) || 0 : 0;
  e.value = trabajo.valores[trabajo.activo] = String(Math.round((previo + mm) * 10) / 10).replace(".", ",");
  const sig = orden[orden.indexOf(trabajo.activo) + 1];
  if (!trabajo.sumar && orden.includes(trabajo.activo) && sig) activar(sig);
  avisar("");
}

function activar(nombre) {
  trabajo.activo = nombre;
  $("vista").querySelectorAll("[data-medida]").forEach((e) => e.classList.toggle("activo", e.dataset.medida === nombre));
}

function listaMuebles(p) {
  const borrador = p.estado === "borrador";
  return p.muebles.map((m) => `<section class="panel scroll"><h2>${esc(m.nombre)} × ${m.unidades} · ${m.datos.medidas.ancho} × ${m.datos.medidas.alto} × ${m.datos.medidas.prof} mm${m.datos.origen === "plano" ? " · desde plano" : ""}</h2>
    ${borrador ? `<p class="linea relleno">${m.datos.origen === "plano" ? "" : boton("editar", m.id, "Modificar")}${boton("borrar", "muebles/" + m.id, "Quitar")}</p>` : ""}
    <details><summary class="relleno">Ver despiece (${m.datos.piezas.reduce((s, x) => s + x.cantidad, 0)} piezas)</summary>
    <table><thead><tr><th>Pieza</th><th>Cant.</th><th>Largo</th><th>Ancho</th><th>Material</th><th>Canto</th></tr></thead><tbody>${m.datos.piezas.map((x) =>
      `<tr><td>${esc(x.nombre)}</td><td>${x.cantidad}</td><td>${x.largo}</td><td>${x.ancho}</td><td>${esc(x.material)}</td><td>${x.canto ? `${x.canto_largos}L + ${x.canto_anchos}C` : ""}</td></tr>`).join("")}</tbody></table></details></section>`).join("");
}

const INCREMENTAL_CLAVES = [
  ["incremental_puntaje_minimo", "Puntaje mínimo de coincidencia"],
  ["incremental_peso_fingerprint", "Peso: misma huella"],
  ["incremental_peso_ambiente", "Peso: mismo ambiente"],
  ["incremental_peso_tipo", "Peso: mismo tipo de mueble"],
  ["incremental_peso_dimension_cerca", "Peso: medida cercana"],
  ["incremental_peso_dimension_lejos", "Peso: medida lejana"],
];

function formPresupuesto(p) {
  return `<details><summary class="boton">Datos del presupuesto</summary>` + formulario(`presupuestos/${p.id}`,
    lista("cliente_id", "Cliente", datos.clientes.map((c) => [c.id, c.nombre]), p.cliente_id) +
    campo("descripcion", "Descripción del trabajo", p.descripcion) +
    campo("plazo", "Plazo de entrega", p.plazo || "", "") +
    campo("validez", "Validez (días)", p.validez) +
    campo("garantia", "Garantía", p.garantia || "", ""),
    "Guardar datos") + `</details>`;
}

function formAjustes(p) {
  return `<details><summary class="boton">Ganancia, IVA y valor hora</summary>` + formulario(`presupuestos/${p.id}/ajustes`,
    lista("modo", "Cómo aplicar la ganancia", MODOS, p.modo) + campo("margen", "Ganancia (%)", dec(p.margen, 2)) +
    campo("iva", "IVA (%)", dec(p.iva, 2)) + campo("impuestos", "Otros impuestos y comisiones (%)", dec(p.impuestos, 2)) +
    campo("insumos", "Insumos (% de materiales)", dec(p.insumos, 2)) + campo("valor_hora", "Valor hora ($)", dec(p.valor_hora, 2)),
    "Aplicar a este presupuesto") + `</details>`;
}
const formulario = (ruta, campos, boton) =>
  `<form data-ruta="${ruta}">${campos}<button class="principal">${boton}</button></form>`;
const tabla = (cabeza, cuerpo, vacio) => cuerpo.length
  ? `<section class="panel scroll"><table><thead><tr>${cabeza.map((c) => `<th>${c}</th>`).join("")}</tr></thead><tbody>${cuerpo.join("")}</tbody></table></section>`
  : `<p class="suave">${vacio}</p>`;

const filaPresupuesto = (p) => `<tr><td>${p.id}</td><td>${esc(p.cliente)}</td><td>${esc(p.descripcion)}</td>
  <td>${dia(p.fecha)}</td><td>${p.estado}</td><td>${pesos(p.total.total)}</td>
  <td><button class="chico" data-abrir="${p.id}">Abrir</button></td></tr>`;
const tablaPresupuestos = (l) => tabla(["N.º", "Cliente", "Trabajo", "Fecha", "Estado", "Precio", ""],
  l.map(filaPresupuesto), "Todavía no hay presupuestos.");

const VISTAS = {
  Inicio() {
    const de = (e) => datos.presupuestos.filter((p) => p.estado === e);
    return `<div class="totales">${["borrador", "enviado", "aprobado"].map((e) =>
      `<div class="total">En estado ${e}<strong>${de(e).length}</strong></div>`).join("")}</div>
      ${tablaPresupuestos(datos.presupuestos.slice(0, 5))}`;
  },
  Presupuestos() {
    if (!datos.clientes.length) return `<p>Primero cargá un cliente en la sección Clientes.</p>`;
    return formulario("presupuestos", lista("cliente_id", "Cliente", datos.clientes.map((c) => [c.id, c.nombre])) +
      campo("descripcion", "Descripción del trabajo") + campo("plazo", "Plazo de entrega", "", ""), "Nuevo presupuesto") +
      tablaPresupuestos(datos.presupuestos);
  },
  Clientes() {
    return formCliente(datos.clientes.find((c) => c.id === cliente)) +
      tabla(["Nombre", "Teléfono", "Domicilio", ""], datos.clientes.map((c) =>
        `<tr><td>${esc(c.nombre)}</td><td>${esc(c.telefono)}</td><td>${esc(c.domicilio)}</td>
         <td>${boton("cliente", c.id, "Editar")} ${boton("borrar", "clientes/" + c.id, "Borrar")}</td></tr>`), "Sin clientes.");
  },
  Materiales() {
    return `<p class="linea">${boton("precios", 1, "Cargar precios de ejemplo")}</p>
      <p class="suave">Completa solo los materiales sin precio. Son de internet (04/12/2026) o estimados: reemplazalos por los de tu proveedor antes de presupuestar.</p>` +
      formMaterial(datos.materiales.find((m) => m.id === material)) +
      tabla(["Material", "Unidad", "Espesor", "Placa", "Precio", "Actualizado", ""], datos.materiales.map((m) =>
        `<tr><td>${esc(m.nombre)}${m.categoria ? ` <span class="etiqueta leido">${esc(m.categoria)}</span>` : ""}${m.codigo ? `<br><span class="suave">${esc(m.codigo)}${m.fabricante ? " · " + esc(m.fabricante) : ""}</span>` : ""}${m.disponible === 0 ? '<br><span class="rojo">No disponible</span>' : ""}</td><td>${esc(m.unidad)}</td><td>${m.espesor ? dec(m.espesor, 1) + " mm" : ""}</td>
         <td>${m.largo ? `${m.largo} × ${m.ancho}` : ""}</td><td>${entradaPrecio("materiales", m.id, m.precio, m.nombre)}${m.precio ? "" : `<br><span class="rojo">Falta precio</span>`}${m.origen ? `<br><span class="etiqueta supuesto">Ejemplo · ${esc(m.origen)}</span>` : ""}</td>
         <td>${m.precio ? dia(m.actualizado) : ""}</td><td>${boton("material", m.id, "Editar")} ${boton("borrar", "materiales/" + m.id, "Borrar")}</td></tr>`), "Sin materiales.") +
      vistaCatalogo();
  },
  Planos() {
    const subir = `<div class="panel-form"><label>Subir planos: PDF, JPG o PNG (podés elegir varios)<input type="file" id="pdf" accept="application/pdf,image/jpeg,image/png" multiple></label></div>`;
    if (visor) return vistaPlano();
    if (analisis) return vistaAnalisis();
    const acciones = datos.planos.length ? `<p class="linea">${boton("analizar", "elegidos", "Analizar seleccionados")}${boton("analizar", "todos", "Analizar todos")}</p>` : "";
    return subir + acciones + tabla(["Plano", "Páginas", "Subido", ""], datos.planos.map((x) =>
      `<tr><td><label class="tilde"><input type="checkbox" data-elegido="${x.id}"> ${esc(x.nombre)}</label></td><td>${x.paginas}</td><td>${dia(x.subido)}</td>
       <td>${boton("plano", x.id, "Abrir")} ${boton("borrar", "planos/" + x.id, "Borrar")}</td></tr>`), "Todavía no subiste planos.");
  },
  Recetas() {
    const r = datos.recetas.find((x) => x.id === receta);
    if (r) return vistaReceta(r);
    const base = { espesor: 180, zocalo: 100, luz: 30, puertas: 2, estantes: 1, cajones: 0 };
    return `<p class="suave">Estas recetas sirven para presupuestar rápido: sus descuentos (espesores, luces, holguras) son valores habituales sin confirmar y no son recetas de fabricación. La receta de fabricación de un mueble se arma, valida y libera en Proyectos.</p>
      <p class="linea">${boton("biblioteca", 1, "Cargar biblioteca de muebles frecuentes")}${boton("ejemplo", 1, "Cargar ejemplo de placard")}</p>` +
      formulario("recetas", campo("nombre", "Nombre de la receta") + camposMedidas(base) + campo("horas", "Horas por unidad", "0"), "Crear receta") +
      tabla(["Receta", "Medidas (mm)", "Líneas", ""], datos.recetas.map((x) =>
        `<tr><td>${esc(x.nombre)}</td><td>${x.ancho} × ${x.alto} × ${x.prof}</td><td>${x.lineas.length}</td><td>${boton("receta", x.id, "Abrir")} ${boton("duplicar", x.id, "Duplicar")}</td></tr>`), "Sin recetas.");
  },
  Proyectos() {
    return vistaProyectos();
  },
  "Configuración"() {
    const c = datos.config;
    return formulario("config", campo("local", "Nombre del local", c.local, "") + campo("domicilio", "Domicilio", c.domicilio, "") +
      campo("telefono", "Teléfono", c.telefono, "") + campo("cuit", "CUIT", c.cuit, "") +
      campo("valor_hora", "Costo por hora ($, con cargas)", dec(c.valor_hora, 2)) +
      campo("gastos_mes", "Gastos fijos por mes ($)", dec(c.gastos_mes, 2)) +
      campo("horas_mes", "Horas productivas por mes", c.horas_mes) +
      campo("insumos", "Insumos (% de materiales)", dec(c.insumos, 2)) +
      lista("modo", "Cómo aplicar la ganancia", MODOS, c.modo) + campo("margen", "Ganancia (%)", dec(c.margen, 2)) +
      campo("iva", "IVA (%)", dec(c.iva, 2)) + campo("desperdicio", "Desperdicio de placa (%)", dec(c.desperdicio, 2)) +
      campo("impuestos", "Impuestos y comisiones sobre la venta (%)", dec(c.impuestos, 2)) +
      campo("validez", "Validez del presupuesto (días)", c.validez) +
      campo("garantia", "Garantía", c.garantia, "") +
      lista("ocr_motor", "OCR para planos escaneados", [["auto", "Automático (Tesseract local)"], ["ninguno", "Desactivado"]], c.ocr_motor || "auto") +
      `<details class="config-avanzado"><summary class="boton">Reconocimiento incremental (avanzado)</summary><div class="grid-avanzado">` +
      INCREMENTAL_CLAVES.map(([k, label]) => campo(k, label, c[k] ?? "0")).join("") +
      `</div></details>`, "Guardar") +
      `<p class="suave">Los cambios se aplican a los presupuestos nuevos (el OCR y los pesos aplican al procesar planos).</p>
      <section class="panel relleno"><h2>Copia de seguridad externa</h2>
        <p class="suave">Descargá una copia completa de la base de datos (<code>designcarp.db</code>) para guardarla en un pendrive o en la nube.</p>
        <p class="linea" style="margin-top:10px"><button type="button" data-backup="1">Descargar copia de seguridad</button></p>
      </section>`;
  },
};

function renglones(p) {
  const borrador = p.estado === "borrador";
  const traer = borrador && p.items.length ? `<p class="linea">${boton("traer", p.id, "Traer precios actuales de Materiales")}</p>
    <p class="suave">Podés cambiar un precio acá solo para este presupuesto: escribilo y apretá Enter.</p>` : "";
  return traer + tabla(["Detalle", "Cantidad", "Precio ($)", "Subtotal", ""], p.items.map((i) =>
    `<tr><td>${esc(i.detalle)}</td><td>${dec(i.cantidad, 3)} ${esc(i.unidad)}</td><td>${borrador ? entradaPrecio("items", i.id, i.precio, i.detalle) : pesos(i.precio)}</td><td>${pesos(i.subtotal)}</td>
     <td>${borrador && !i.mueble_id ? boton("borrar", "items/" + i.id, "Quitar") : ""}</td></tr>`), "Sin renglones.");
}

function editor(p) {
  const t = p.total, ruta = `presupuestos/${p.id}/items`;
  const altas = p.estado !== "borrador" ? `<p class="suave">Pasalo a borrador para modificarlo.</p>` :
    (datos.materiales.length ? formulario(ruta, oculto("tipo", "material") + lista("material_id", "Material", datos.materiales.map((m) => [m.id, m.nombre])) + campo("cantidad", "Cantidad"), "Agregar material") : `<p>Cargá materiales en la sección Materiales.</p>`) +
    formulario(ruta, oculto("tipo", "mano") + campo("detalle", "Tarea") + campo("cantidad", "Horas"), "Agregar horas") +
    formulario(ruta, oculto("tipo", "otro") + campo("detalle", "Otro costo (terceros)") + campo("precio", "Importe ($)"), "Agregar costo") +
    formulario(ruta, oculto("tipo", "fijo") + lista("detalle", "Precio fijo (se suma al final)", [["Flete", "Flete"], ["Instalación y anclaje", "Instalación y anclaje"]]) + campo("precio", "Importe final ($)"), "Agregar precio fijo");
  const resumen = [["Materiales", t.materiales], ["Insumos", t.insumos], ["Mano de obra", t.mano], ["Gastos fijos", t.fijos],
    ["Otros", t.otros], ["Costo", t.costo], ["Otros impuestos", t.impuestos], ["Ganancia", t.ganancia], ["Neto", t.precio], ["IVA", t.iva], ["Flete e instalación", t.aparte]];
  return `<div class="editor"><div class="izq">${p.estado === "borrador" ? formPresupuesto(p) + formAjustes(p) + formMueble(p) : ""}${listaMuebles(p)}${renglones(p)}${altas}</div><aside>
    <span class="suave">Total final</span><span class="precio">${pesos(t.total)}</span>
    <dl>${resumen.map(([n, v]) => `<dt>${n}</dt><dd>${pesos(v)}</dd>`).join("")}</dl>
    <label>Estado<select id="estado" ${p.estado === "aprobado" ? "disabled" : ""}>${["borrador", "enviado", "aprobado", "rechazado", "vencido"].map((e) =>
      `<option ${e === p.estado ? "selected" : ""}>${e}</option>`).join("")}</select></label>
    ${p.estado === "aprobado" ? `<p class="suave">Aprobado: ya no cambia. Para otra versión, duplicalo.</p>` : ""}
    ${p.duplicado_de ? `<p class="suave">Copia del presupuesto N.º ${p.duplicado_de}.</p>` : ""}
    <p><button data-duplicarpresupuesto="${p.id}">Duplicar presupuesto</button></p>
    <p><button data-hoja="1">Vista del cliente</button></p>
    <p><button data-cortes="1">Plano de cortes</button></p>
    <p><button data-excel="1">Exportar a Excel</button></p>
    ${p.estado === "borrador" ? `<p>${boton("borrar", "presupuestos/" + p.id, "Borrar borrador")}</p>` : ""}</aside></div>`;
}

function vistaCliente(p) {
  const c = datos.config;
  const trabajos = p.muebles.map((m) => {
    const d = m.datos.medidas, mats = [...new Set(m.datos.piezas.map((x) => x.material))].join(", ");
    return `<li>${esc(m.nombre)} × ${m.unidades}: ${d.ancho} × ${d.alto} × ${d.prof} mm. ${esc(mats)}</li>`;
  }).join("");
  return `<p class="no-imprimir linea"><button data-hoja="">Volver</button><button class="principal" data-imprimir="1">Imprimir o guardar PDF</button></p>
    ${datos.materiales.some((m) => m.origen && p.items.some((i) => i.detalle === m.nombre)) ? `<p class="aviso error no-imprimir">Este presupuesto usa materiales con precio de ejemplo. No lo envíes sin revisarlos.</p>` : ""}
    <article class="hoja"><h2>${esc(c.local || "Carpintería")} · Presupuesto N.º ${p.id}</h2>
    <p>${esc([c.domicilio, c.telefono, c.cuit && "CUIT " + c.cuit].filter(Boolean).join(" · "))}</p>
    <p>Fecha: ${dia(p.fecha)}. Válido por ${p.validez} días.</p>
    <p>Cliente: ${esc([p.cliente, p.domicilio, p.telefono].filter(Boolean).join(" · "))}</p>
    <p><strong>Trabajo:</strong> ${esc(p.descripcion)}</p>${trabajos ? `<div><strong>Muebles:</strong><ul>${trabajos}</ul></div>` : ""}
    <p>Plazo de entrega: ${esc(p.plazo || "a convenir")}</p><p>Garantía: ${esc(p.garantia || "no especificada")}</p>
    ${p.iva ? `<p>Neto: ${pesos(p.total.precio)} · IVA ${dec(p.iva, 2)} %: ${pesos(p.total.iva)}</p>` : ""}${p.items.filter((i) => i.tipo === "fijo").map((i) => `<p>${esc(i.detalle)}: ${pesos(i.subtotal)}</p>`).join("")}<span class="precio">Total: ${pesos(p.total.total)}</span></article>`;
}

function dibujoPlaca(g, placa, n) {
  const filasPieza = placa.piezas.map((x, i) => {
    const t = Math.max(28, Math.min(70, x.w / 5, x.h / 2));
    return `<g><rect x="${x.x}" y="${x.y}" width="${x.w}" height="${x.h}"/><text x="${x.x + x.w / 2}" y="${x.y + x.h / 2}" font-size="${t}">${i + 1}</text></g>`;
  }).join("");
  return `<figure class="placa"><figcaption>Placa ${n} · aprovechamiento ${String(placa.uso).replace(".", ",")} %</figcaption>
    <svg viewBox="0 0 ${g.largo} ${g.ancho}" role="img" aria-label="Distribución de la placa ${n}"><rect class="fondo" width="${g.largo}" height="${g.ancho}"/>${(placa.sobrantes || []).filter((s) => s.reutilizable).map((s) => `<rect class="sobrante" x="${s.x}" y="${s.y}" width="${s.w}" height="${s.h}"><title>Sobrante ${s.w} × ${s.h} mm</title></rect>`).join("")}${filasPieza}</svg>
    <table><thead><tr><th>N.º</th><th>Pieza</th><th>Mueble</th><th>Medida (horizontal × vertical)</th></tr></thead><tbody>${placa.piezas.map((x, i) =>
      `<tr><td>${i + 1}</td><td>${esc(x.nombre)}${x.girada ? " (girada)" : ""}</td><td>${esc(x.mueble)}</td><td>${x.w} × ${x.h}</td></tr>`).join("")}</tbody></table></figure>`;
}

function vistaCortes() {
  const grupos = cortes.grupos.map((g) => {
    const n = g.placas.length, pres = g.presupuestado;
    return `<section><h2>${esc(g.material)} · ${g.largo} × ${g.ancho} mm · ${n} placa${n === 1 ? "" : "s"}${g.veta ? " · con veta" : ""}</h2>
      <p class="${n > Math.ceil(pres - 0.0005) ? "aviso error" : "suave"}">Presupuestado: ${dec(Math.round(pres * 1000), 3)} placas. Para cortar hacen falta ${n} enteras.</p>
      ${g.metricas ? `<p>Aprovechamiento ${dec(Math.round(g.metricas.aprovechamiento * 10), 1)} % · desperdicio ${dec(Math.round(g.metricas.desperdicio * 10), 1)} % · ${g.metricas.sobrantes} sobrantes reutilizables (${dec(Math.round(g.metricas.m2_sobrantes * 1000), 3)} m²) · ${g.metricas.cortes} cortes (${dec(Math.round(g.metricas.metros_corte * 100), 2)} m)</p>` : ""}
      ${g.errores && g.errores.length ? `<p class="aviso error">El plan no pasó los controles: ${g.errores.map(esc).join("; ")}</p>` : ""}
      ${g.fuera.length ? `<p class="aviso error">No entran en la placa: ${g.fuera.map((x) => `${esc(x.mueble)} / ${esc(x.nombre)} ${x.l} × ${x.a}`).join("; ")}</p>` : ""}
      ${g.placas.map((p, i) => dibujoPlaca(g, p, i + 1)).join("")}</section>`;
  }).join("");
  const pres = datos.presupuestos.find((x) => x.id === abierto);
  const hay = pres.items.some((i) => i.detalle.startsWith("Placa entera: "));
  const cobro = pres.estado !== "borrador" ? "" : `<p class="no-imprimir linea">${boton("enteras", "poner", hay ? "Actualizar cobro de placas enteras" : "Cobrar placas enteras en el presupuesto")}${hay ? boton("enteras", "quitar", "Volver a cobrar fracciones") : ""}</p>
    <p class="suave no-imprimir">${hay ? "El presupuesto ya cobra placas enteras. Si cambiás un mueble, el ajuste se quita y hay que aplicarlo de nuevo." : "El presupuesto cobra hoy fracciones de placa."}</p>`;
  return `<p class="no-imprimir linea">${boton("cerrarcortes", 1, "Volver al presupuesto")}<button class="principal" data-imprimir="1">Imprimir o guardar PDF</button></p>
    <form id="formcorte" class="no-imprimir">${campo("kerf", "Corte de sierra (mm)", ajusteCorte.kerf)}${campo("margen", "Margen de placa (mm)", ajusteCorte.margen)}${campo("sobrante", "Sobrante reutilizable desde (mm por lado)", ajusteCorte.sobrante)}<button class="principal">Recalcular</button></form>
    <p class="suave">Distribución orientativa con cortes de lado a lado. Con veta, el largo de cada pieza va a lo largo de la placa. Las medidas no descuentan el espesor del tapacanto. En punteado, los sobrantes reutilizables. No es un programa CNC.</p>
    ${cortes.perdidos.length ? `<p class="aviso error">Materiales que ya no existen (esas piezas quedaron afuera): ${esc(cortes.perdidos.join(", "))}</p>` : ""}
    ${cobro}
    ${grupos || "<p>Este presupuesto no tiene muebles con piezas de placa.</p>"}`;
}

async function verCortes() {
  try {
    cortes = await api(`presupuestos/${abierto}/cortes?${new URLSearchParams(ajusteCorte)}`);
    avisar(""); dibujar();
  } catch (x) { avisar(x.message); }
}

async function bajarExcel() {
  try {
    const r = await fetch(`/api/presupuestos/${abierto}/excel?${new URLSearchParams(ajusteCorte)}`);
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "Error del programa.");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await r.blob()); a.download = `presupuesto-${abierto}.xlsx`; a.click();
    URL.revokeObjectURL(a.href); avisar("");
  } catch (x) { avisar(x.message); }
}

async function bajarBackup() {
  avisar("Generando copia de seguridad…", "ok");
  try {
    const r = await fetch("/api/config/backup");
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "No se pudo generar la copia.");
    const disp = r.headers.get("Content-Disposition") || "";
    const match = /filename="?([^";]+)"?/i.exec(disp);
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await r.blob());
    a.download = match ? match[1] : "designcarp-backup.db";
    a.click();
    URL.revokeObjectURL(a.href);
    avisar("Copia de seguridad descargada.", "ok");
  } catch (x) { avisar(x.message); }
}

function dibujar() {
  $("menu").querySelectorAll("button").forEach((b) => b.toggleAttribute("aria-current", false));
  $("menu").querySelector(`[data-seccion="${seccion}"]`).setAttribute("aria-current", "page");
  const p = datos.presupuestos.find((x) => x.id === abierto);
  $("titulo").textContent = p ? `Presupuesto N.º ${p.id} · ${p.cliente}` : seccion;
  $("vista").innerHTML = p ? (cortes ? vistaCortes() : hoja ? vistaCliente(p) : editor(p)) : VISTAS[seccion]();
}

SECCIONES.forEach((s) => $("menu").insertAdjacentHTML("beforeend", `<button data-seccion="${s}">${s}</button>`));

async function accion(fn) {
  try { await fn(); avisar(""); await recargar(); } catch (x) { avisar(x.message); }
}

document.addEventListener("click", async (e) => {
  const d = e.target.closest("button")?.dataset;
  if (!d) return;
  if (d.traer) {
    try {
      const r = await api(`presupuestos/${d.traer}/actualizar-precios`, {});
      await recargar();
      return avisar(r.cambiados ? `Se actualizaron ${r.cambiados} renglones.` : "No había precios distintos para traer.", "ok");
    } catch (x) { return avisar(x.message); }
  }
  if (d.precios) return accion(() => api("precios-ejemplo", {}));
  if (d.enteras) {
    try { await api(`presupuestos/${abierto}/placas-enteras`, { ...ajusteCorte, quitar: d.enteras === "quitar" }); await recargar(); return verCortes(); }
    catch (x) { return avisar(x.message); }
  }
  if (d.excel) return bajarExcel();
  if (d.backup) return bajarBackup();
  if (d.cortes) return verCortes();
  if (d.duplicarpresupuesto) {
    try {
      const r = await api(`presupuestos/${d.duplicarpresupuesto}/duplicar`, {});
      abierto = r.id; hoja = false; await recargar();
      return avisar(`Copia creada en borrador: presupuesto N.º ${r.id}.`, "ok");
    } catch (x) { return avisar(x.message); }
  }
  if (d.cota) return usarCota(Number(d.cota));
  if (d.analizar) return analizarPlanos(d.analizar === "todos" ? datos.planos.map((x) => x.id)
    : [...document.querySelectorAll("[data-elegido]:checked")].map((x) => Number(x.dataset.elegido)));
  if (d.usar) {
    trabajo.receta = d.usar; trabajo.activo = "ancho";
    trabajo.valores = valoresReceta(datos.recetas.find((x) => String(x.id) === d.usar));
    return abrirPagina(Number(d.en), Number(d.hojaPlano));
  }
  if (d.plano) return abrirPagina(Number(d.plano), 1);
  if (d.pagina) return abrirPagina(visor.id, Number(d.pagina));
  if (d.zoom) {
    trabajo.zoom = Math.min(400, Math.max(100, trabajo.zoom + Number(d.zoom)));
    $("hojaplano").style.width = trabajo.zoom + "%"; return;
  }
  if (d.cerrarcortes) cortes = null;
  else if (d.cerrar) visor = null;
  else if (d.cerraranalisis) analisis = null;
  else if (d.seccion) { visor = analisis = cortes = null; seccion = d.seccion; abierto = receta = linea = material = cliente = nuevo = editando = null; hoja = false; }
  else if (d.abrir) { cortes = null; seccion = "Presupuestos"; abierto = Number(d.abrir); nuevo = editando = null; }
  else if (d.hoja !== undefined) hoja = Boolean(d.hoja);
  else if (d.imprimir) return window.print();
  else if (d.receta !== undefined) { receta = Number(d.receta) || null; linea = null; }
  else if (d.linea !== undefined) linea = Number(d.linea) || null;
  else if (d.material !== undefined) material = Number(d.material) || null;
  else if (d.cliente !== undefined) cliente = Number(d.cliente) || null;
  else if (d.editar) { editando = Number(d.editar); nuevo = null; }
  else if (d.cancelar) nuevo = editando = null;
  else if (d.duplicar) return accion(async () => { receta = (await api(`recetas/${d.duplicar}/duplicar`, {})).id; });
  else if (d.biblioteca) return accion(() => api("biblioteca", {}));
  else if (d.ejemplo) return accion(async () => { receta = (await api("ejemplo", {})).id; });
  else if (d.borrar) {
    if (!window.confirm("¿Seguro que querés quitarlo?")) return;
    return accion(async () => {
      await api(d.borrar, {}, "DELETE");
      if (d.borrar.startsWith("recetas/")) receta = null;
      if (d.borrar.startsWith("presupuestos/")) { abierto = null; cortes = null; hoja = false; }
      linea = material = cliente = editando = null;
      visor = analisis = null;
    });
  } else return;
  avisar(""); dibujar();
  if (d.material || d.cliente) {  // el formulario está arriba de la lista: hay que llevar la vista hasta ahí
    const selector = d.material ? '#vista form [name="precio"]' : '#vista form [name="nombre"]';
    const campoFoco = document.querySelector(selector);
    if (campoFoco) { campoFoco.scrollIntoView({ block: "center" }); campoFoco.focus(); }
  }
});

async function guardarPrecio(entrada) {
  try {
    await api(`${entrada.dataset.precio}/precio`, { precio: entrada.value || "0" });
    datos = await api("datos");
    const foco = document.activeElement?.dataset?.precio, y = window.scrollY;
    dibujar(); window.scrollTo(0, y);
    if (foco) document.querySelector(`[data-precio="${foco}"]`)?.focus({ preventScroll: true });
    avisar("Precio guardado.", "ok");
  } catch (x) { avisar(x.message); }
}

document.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (e.target.id === "formcorte") { ajusteCorte = Object.fromEntries(new FormData(e.target)); return verCortes(); }
  const ruta = e.target.dataset.ruta;
  if (!ruta) return;  // formularios de otro archivo (p. ej. proyectos.js) manejan su propio envío
  const envio = Object.fromEntries(new FormData(e.target));
  const desdePlano = Boolean(visor);
  accion(async () => {
    const r = await api(ruta, envio);
    if (ruta === "presupuestos") abierto = r.id;
    if (ruta === "recetas") receta = r.id;
    linea = material = cliente = nuevo = editando = null;
  }).then(() => { if (desdePlano && !$("aviso").textContent) avisar("Mueble agregado al presupuesto.", "ok"); });
});

document.addEventListener("focusin", (e) => { if (e.target.dataset.medida) activar(e.target.dataset.medida); });
document.addEventListener("input", (e) => { if (e.target.dataset.medida) trabajo.valores[e.target.dataset.medida] = e.target.value; });

const leerArchivo = (archivo) => new Promise((ok, mal) => {
  const lector = new FileReader();
  lector.onload = () => ok(lector.result.split(",")[1]);
  lector.onerror = () => mal(new Error("no se pudo leer"));
  lector.readAsDataURL(archivo);
});

// Sube de a uno; si uno falla, sigue con los demás y al final analiza los que entraron
async function subirPlanos(archivos) {
  const nuevos = [], fallos = [];
  for (const [i, archivo] of archivos.entries()) {
    avisar(`Subiendo ${i + 1} de ${archivos.length}: ${archivo.name}`, "ok");
    try {
      if (archivo.size > 20 * 1024 * 1024) throw new Error("supera los 20 MB");
      nuevos.push((await api("planos", { nombre: archivo.name, contenido: await leerArchivo(archivo) })).id);
    } catch (x) { fallos.push(`${archivo.name}: ${x.message}`); }
  }
  try {
    await recargar();
    if (nuevos.length) await analizarPlanos(nuevos);
  } catch (x) { fallos.push(x.message); }
  if (fallos.length) avisar(fallos.join(" · "));
}

document.addEventListener("change", (e) => {
  if (e.target.dataset.precio) return guardarPrecio(e.target);
  if (e.target.id === "pdf") subirPlanos([...e.target.files]);
  const clave = e.target.dataset.trabajo;
  if (clave) {
    trabajo[clave] = clave === "sumar" ? e.target.checked : e.target.value;
    if (clave === "receta") {
      const r = datos.recetas.find((x) => String(x.id) === trabajo.receta);
      trabajo.valores = r ? valoresReceta(r) : {};
      trabajo.activo = "ancho";
    }
    if (clave !== "sumar") dibujar();
  }
  if (e.target.id === "elegir") { nuevo = Number(e.target.value); editando = null; dibujar(); }
  if (e.target.id === "estado") accion(() => api(`presupuestos/${abierto}/estado`, { estado: e.target.value }));
});

document.addEventListener("DOMContentLoaded", () => recargar().catch((x) => avisar(x.message)));
