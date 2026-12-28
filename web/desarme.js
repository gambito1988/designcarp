"use strict";
// Desarme de un plano: lo leído sobre el dibujo, piezas y herrajes editables, y paso a presupuesto.
const NOMBRES_MARCA = { cuerpo: "Cuerpo", estante: "Estante", barral: "Barral", cajon: "Cajón", puerta: "Puerta" };

async function abrirDesarme(opciones) {
  const d = visor.desarme;
  const o = opciones || { espesor: "18", prof: "", fondo: "3", luz: "3", retiro: "0" };
  avisar("Leyendo el dibujo…", "ok");
  try {
    const r = await api(`planos/${visor.id}/pagina/${visor.pagina}/desarme?${new URLSearchParams(o)}`);
    const titulo = visor.analisis.titulo || visor.analisis.ambiente || "Mueble del plano";
    visor.desarme = { ...r, opciones: { ...o, prof: String(r.profundidad) },
      nombre: d?.nombre || titulo, horas: d?.horas || "0", presupuesto: d?.presupuesto || "",
      elegidos: d?.elegidos || {}, capa: d?.capa || "puerta-no" };
    avisar(""); dibujar();
  } catch (x) { avisar(x.message); }
}

const celda = (lista_, i, clave, valor, nombre) =>
  `<input class="medida-fila" inputmode="numeric" data-des="${lista_}/${i}/${clave}" value="${esc(valor)}" aria-label="${esc(nombre)}">`;

function vistaDesarme() {
  const d = visor.desarme, L = d.lectura;
  const borradores = datos.presupuestos.filter((p) => p.estado === "borrador");
  if (!borradores.some((p) => String(p.id) === d.presupuesto)) d.presupuesto = borradores[0] ? String(borradores[0].id) : "";
  const usados = [...new Set([...d.piezas.flatMap((x) => [x.rol, x.canto]), ...d.herrajes.map((x) => x.rol)].filter(Boolean))];
  const material = (rol) => datos.materiales.find((m) => String(m.id) === String(d.elegidos[rol] || d.materiales[rol]));
  const faltan = usados.filter((r) => !material(r));
  const sinPrecio = usados.map(material).filter((m) => m && !m.precio);
  const marcas = L.marcas.filter((m) => d.capa === "todo" || (d.capa === "puerta-no" ? m.tipo !== "puerta" : m.tipo === "puerta"))
    .map((m) => `<div class="marca-plano ${m.tipo}" title="${esc(m.texto)}" style="left:${m.x}%;top:${m.y}%;width:${m.w}%;height:${m.h}%">${m.tipo === "cuerpo" ? `<span>${esc(m.texto)}</span>` : ""}</div>`).join("");
  const resumen = L.modulos.map((m) => `<li><strong>${esc(m.nombre)}</strong>: ${m.ancho} × ${m.alto} mm · ${[
    m.puertas.length && `${m.puertas.length} puertas`, m.estantes && `${m.estantes} estantes`, m.barrales && `${m.barrales} barral`,
    m.cajones.length && `${m.cajones.length} cajones (${m.cajones.join(", ")})`, m.bandejas && `${m.bandejas} bandeja extraíble`,
    m.divisiones && `${m.divisiones} divisiones`].filter(Boolean).join(", ") || "sin interior dibujado"}</li>`).join("");
  const piezas = d.piezas.map((x, i) => `<tr><td>${esc(x.modulo)}</td><td>${esc(x.nombre)}<br><span class="etiqueta ${x.origen === "plano" ? "leido" : "supuesto"}">${x.origen === "plano" ? "Medida del plano" : "Calculada por regla"}</span></td>
    <td>${celda("piezas", i, "cantidad", x.cantidad, "Cantidad")}</td><td>${celda("piezas", i, "largo", x.largo, "Largo")}</td><td>${celda("piezas", i, "ancho", x.ancho, "Ancho")}</td>
    <td>${esc(d.roles[x.rol])}</td><td>${x.canto ? `${x.cantos_l}L + ${x.cantos_a}C` : ""}</td></tr>`);
  const herrajes = d.herrajes.map((x, i) => `<tr><td>${esc(x.modulo)}</td><td>${esc(x.nombre)}</td><td>${celda("herrajes", i, "cantidad", x.cantidad, "Cantidad")}</td>
    <td class="suave">${esc(x.motivo)}</td></tr>`);
  const totales = {};
  d.herrajes.forEach((x) => { totales[x.nombre] = (totales[x.nombre] || 0) + (Number(x.cantidad) || 0); });
  const opcion = (n, t) => campo(n, t, d.opciones[n], `data-opcion="${n}" inputmode="numeric"`);
  return `<p class="linea">${boton("desarme", "cerrar", "Volver al plano")}<span>Desarme · página ${visor.pagina}</span></p>
    <div class="visor"><div class="lienzo"><div style="position:relative"><img src="${visor.imagen}" alt="Plano" style="display:block;width:100%">${marcas}</div></div>
    <aside><h2>1. Lo que leí del dibujo</h2><ul>${resumen}</ul>
      <p class="suave">Zócalo ${L.zocalo || "no dibujado"}${L.zocalo ? " mm" : ""} · profundidad ${d.profundidad} mm · escala apoyada en ${L.apoyo} cotas.</p>
      <p class="linea">${boton("capa", "puerta-no", "Ver interior")}${boton("capa", "puerta", "Ver puertas")}</p>
      <p class="suave">Compará los recuadros de color con el dibujo antes de seguir.</p></aside></div>
    <div class="panel-form opciones">${opcion("espesor", "Espesor de placa (mm)")}${opcion("prof", "Profundidad total (mm)")}${opcion("fondo", "Espesor de fondo (mm)")}${opcion("luz", "Luz entre frentes (mm)")}${opcion("retiro", "Retiro por lado de cajones tras puertas (mm)")}
      ${boton("desarme", "recalcular", "Recalcular (descarta cambios en las tablas)")}</div>
    ${d.avisos.length ? `<section class="panel relleno"><strong>Revisar antes de cortar</strong><ul>${d.avisos.map((a) => `<li>${esc(a)}</li>`).join("")}</ul></section>` : ""}
    <h2>2. Piezas (${d.piezas.reduce((s, x) => s + (Number(x.cantidad) || 0), 0)}) · medidas en mm</h2>
    <p class="suave">Podés corregir cantidad y medidas. Cantidad 0 saca la pieza.</p>
    ${tabla(["Cuerpo", "Pieza", "Cant.", "Largo", "Ancho", "Material", "Canto"], piezas, "Sin piezas.")}
    <h2>3. Herrajes y componentes</h2>
    <p>${Object.entries(totales).map(([n, c]) => `${esc(n)}: <strong>${c}</strong>`).join(" · ")}</p>
    ${tabla(["Cuerpo", "Componente", "Cant.", "Por qué"], herrajes, "Sin herrajes.")}
    <h2>4. Materiales y presupuesto</h2>
    ${faltan.length ? `<p class="aviso">Faltan en Materiales: ${faltan.map((r) => esc(d.roles[r])).join(", ")}. ${boton("desarme", "materiales", "Crearlos sin precio")}</p>` : ""}
    <div class="panel-form opciones">${usados.map((r) => `<label>${esc(d.roles[r])}<select data-rol="${r}"><option value="">Elegí un material</option>${datos.materiales.map((m) =>
      `<option value="${m.id}" ${m === material(r) ? "selected" : ""}>${esc(m.nombre)}${m.precio ? "" : " (sin precio)"}</option>`).join("")}</select></label>`).join("")}</div>
    ${sinPrecio.length ? `<p class="aviso">Sin precio: ${[...new Set(sinPrecio.map((m) => m.nombre))].map(esc).join(", ")}. Cargalo acá:<br>${[...new Set(sinPrecio)].map((m) => `<label class="linea">${esc(m.nombre)} ${entradaPrecio("materiales", m.id, m.precio, m.nombre)}</label>`).join("")}</p>` : ""}
    ${borradores.length ? `<div class="panel-form opciones"><label>Presupuesto<select data-final="presupuesto">${borradores.map((p) => `<option value="${p.id}" ${String(p.id) === d.presupuesto ? "selected" : ""}>N.º ${p.id} · ${esc(p.cliente)} · ${esc(p.descripcion)}</option>`).join("")}</select></label>
      ${campo("nombre", "Nombre del mueble", d.nombre, 'data-final="nombre"')}${campo("horas", "Horas de mano de obra (total)", d.horas, 'data-final="horas"')}
      <button type="button" class="principal" data-desarme="presupuestar">Agregar al presupuesto</button></div>`
      : `<p class="aviso">Creá un presupuesto en borrador para agregar este mueble.</p>`}`;
}

async function presupuestarDesarme() {
  const d = visor.desarme, L = d.lectura;
  const materiales = {};
  Object.keys(d.roles).forEach((r) => { materiales[r] = d.elegidos[r] || d.materiales[r]; });
  const alto = Math.max(...L.modulos.map((m) => m.alto));
  const apilado = L.marcas.filter((m) => m.tipo === "cuerpo");
  const altoTotal = apilado.length === L.modulos.length && apilado.length
    ? L.modulos.filter((m, i) => Math.abs(apilado[i].x - apilado[0].x) < 1).reduce((s, m) => s + m.alto, 0) + L.zocalo
    : 0;
  try {
    await api(`presupuestos/${d.presupuesto}/desde-plano`, { nombre: d.nombre, horas: d.horas || "0", materiales,
      piezas: d.piezas, herrajes: d.herrajes, medidas: { ancho: L.ancho_total, alto: Math.max(alto, altoTotal), prof: d.profundidad } });
    const id = Number(d.presupuesto);
    visor = null; seccion = "Presupuestos"; abierto = id;
    await recargar();
    avisar("Mueble del plano agregado al presupuesto.", "ok");
  } catch (x) { avisar(x.message); }
}

document.addEventListener("click", async (e) => {
  const d = e.target.closest("button")?.dataset;
  if (!d || !visor) return;
  if (d.desarme === "abrir") return abrirDesarme();
  if (!visor.desarme) return;
  if (d.desarme === "cerrar") { visor.desarme = null; avisar(""); return dibujar(); }
  if (d.desarme === "recalcular") return abrirDesarme(visor.desarme.opciones);
  if (d.desarme === "presupuestar") return presupuestarDesarme();
  if (d.desarme === "materiales") {
    try {
      await api("desarme/materiales", {});
      datos = await api("datos");
      const r = await api(`planos/${visor.id}/pagina/${visor.pagina}/desarme?${new URLSearchParams(visor.desarme.opciones)}`);
      visor.desarme.materiales = r.materiales; dibujar();
    } catch (x) { avisar(x.message); }
    return;
  }
  if (d.capa) { visor.desarme.capa = d.capa; const y = window.scrollY; dibujar(); window.scrollTo(0, y); }
});

document.addEventListener("input", (e) => {
  const d = visor?.desarme, t = e.target.dataset;
  if (!d) return;
  if (t.des) { const [l, i, clave] = t.des.split("/"); d[l][i][clave] = e.target.value; }
  if (t.opcion) d.opciones[t.opcion] = e.target.value;
  if (t.final) d[t.final] = e.target.value;
});

document.addEventListener("change", (e) => {
  const d = visor?.desarme;
  if (d && e.target.dataset.rol) { d.elegidos[e.target.dataset.rol] = e.target.value; const y = window.scrollY; dibujar(); window.scrollTo(0, y); }
});
