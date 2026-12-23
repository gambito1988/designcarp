"use strict";
// Catálogo (placas, cantos y herrajes con ficha técnica) y reglas constructivas versionadas (Fase 5).
// Las reglas se ven con su valor, de dónde sale y si alguien lo confirmó: lo "sin confirmar" se puede usar
// en un borrador, pero no se libera para fabricación.
let catalogoDatos = null, reglasTaller = null, cargandoCatalogo = false, herrajeEditando = null;

async function cargarCatalogo() {
  try {
    [catalogoDatos, reglasTaller] = await Promise.all([api("catalogo"), api("incremental/reglas")]);
    dibujar();
  } catch (x) { avisar(x.message); }
}

const ESTADO_REGLA = { confirmada: ["leido", "confirmada"], sin_confirmar: ["supuesto", "sin confirmar"] };
const SELECCION = {
  placa_caja: ["Placa de la caja", "placas"], placa_frente: ["Placa de frentes", "placas"],
  placa_fondo: ["Placa del fondo", "placas"], canto: ["Canto de la caja", "cantos"],
  canto_frente: ["Canto de frentes", "cantos"], bisagra: ["Bisagra", "bisagras"], corredera: ["Corredera", "correderas"],
};

// "900:2, 1600:3, más:6" <-> [[900, 2], [1600, 3], [null, 6]]
const tablaATexto = (t) => t.map(([tope, n]) => `${tope === null ? "más" : tope}:${n}`).join(", ");
const textoATabla = (s) => s.split(",").map((x) => x.trim()).filter(Boolean).map((x) => {
  const [tope, n] = x.split(":").map((y) => y.trim());
  return [tope === "más" || tope === "mas" ? null : tope, n];
});
function valorATexto(r) {
  if (r.unidad === "tabla") return tablaATexto(r.valor);
  if (Array.isArray(r.valor)) return r.valor.join(", ");
  return String(r.valor).replace(".", ",");
}
function textoAValor(r, s) {
  if (r.unidad === "tabla") return textoATabla(s);
  if (Array.isArray(r.valor)) return s.split(",").map((x) => x.trim()).filter(Boolean);
  return s.trim();
}

function nombreHerraje(h) { return `${h.fabricante} ${h.modelo}`.trim(); }

function formReglas(v, destino) {
  const opciones = (tipo) => (v.opciones[tipo] || []).map((x) => [x.id, x.nombre || nombreHerraje(x)]);
  const selecciones = Object.entries(SELECCION).map(([s, [texto, tipo]]) =>
    lista(`sel_${s}`, texto, [["", "Sin elegir"], ...opciones(tipo)], v.selecciones[s] ?? "", `data-original="${v.selecciones[s] ?? ""}"`)).join("");
  const grupos = v.grupos.map(([g, titulo]) => {
    const filas = v.reglas.filter((r) => r.grupo === g).map((r) => {
      const [clase, texto] = ESTADO_REGLA[r.estado];
      const fija = r.origen.startsWith("placa") || r.origen.startsWith("ficha");
      return `<tr><td>${esc(r.texto)}</td>
        <td><input name="valor_${r.clave}" value="${esc(valorATexto(r))}" data-original="${esc(valorATexto(r))}" ${fija ? "disabled" : ""} aria-label="${esc(r.texto)}"> <span class="suave">${esc(r.unidad)}</span></td>
        <td><span class="etiqueta ${clase}">${texto}</span><br><span class="suave">${esc(r.origen)}</span></td>
        <td>${r.estado === "sin_confirmar" && !fija ? `<label class="tilde"><input type="checkbox" name="confirmar_${r.clave}"> confirmar</label>` : ""}</td></tr>`;
    });
    return `<div class="grupo-reglas"><h3>${esc(titulo)}</h3>${tabla(["Regla", "Valor", "Estado", ""], filas, "")}</div>`;
  }).join("");
  const version = destino === "taller" ? v.version_taller : v.version_proyecto;
  return `<form data-reglas="${destino}">
    <p class="suave">${destino === "taller" ? "Valen para todos los proyectos que no cargaron las suyas." : `Mandan sobre las del taller (versión ${v.version_taller ?? "—"}).`}
      Versión actual: ${version ?? "ninguna todavía"}. ${v.sin_confirmar} reglas sin confirmar.
      Guardar crea una versión nueva y recalcula los despieces que dependen de ellas; las anteriores no se borran.</p>
    ${v.avisos.length ? `<p class="aviso">${v.avisos.map(esc).join("<br>")}</p>` : ""}
    <div class="grupo-reglas"><h3>Placas, cantos y herrajes</h3>
    <div class="panel-form opciones">${selecciones}</div></div>
    <p class="suave">El espesor sale de la placa elegida; luz, junta y bisagras por alto, de la ficha de la bisagra; holgura y largos, de la ficha de la corredera.</p>
    ${grupos}
    ${campo("motivo", "Motivo del cambio (queda en el historial)", "", "")}
    <button class="principal">Guardar versión nueva</button></form>
    ${v.versiones.length ? `<details><summary class="relleno">Versiones guardadas (${v.versiones.length})</summary>${tabla(["Versión", "Fecha", "Motivo"],
      v.versiones.map((x) => `<tr><td>${x.version}</td><td>${esc(x.creado.replace("T", " "))}</td><td>${esc(x.motivo || x.nombre)}</td></tr>`), "")}</details>` : ""}`;
}

function cambiosDeReglas(formulario, v) {
  const envio = { valores: {}, confirmar: [], selecciones: {}, motivo: formulario.motivo.value };
  for (const r of v.reglas) {
    const entrada = formulario[`valor_${r.clave}`];
    if (entrada && !entrada.disabled && entrada.value.trim() !== entrada.dataset.original) envio.valores[r.clave] = textoAValor(r, entrada.value);
    if (formulario[`confirmar_${r.clave}`]?.checked) envio.confirmar.push(r.clave);
  }
  for (const s of Object.keys(SELECCION)) {
    const sel = formulario[`sel_${s}`];
    if (sel.value !== sel.dataset.original) envio.selecciones[s] = sel.value ? Number(sel.value) : null;
  }
  return envio;
}

function textoRecalculos(r) {
  const hechos = r.recalculos.filter((x) => x.resultado === "recalculado");
  const omitidos = r.recalculos.filter((x) => x.resultado === "omitido" && x.motivo !== "todavía no tiene despiece");
  return `Reglas guardadas (versión ${r.version}).` +
    (hechos.length ? ` Despieces recalculados: ${hechos.map((x) => `${x.nombre} → versión ${x.version} (${x.cambios.length} cambios)`).join("; ")}.` : " Ningún despiece cambió.") +
    (omitidos.length ? ` No se recalcularon: ${omitidos.map((x) => `${x.nombre} (${x.motivo})`).join("; ")}.` : "");
}

// --- herrajes ---

const PARAMETROS = {
  bisagra: [["luz", "Luz entre frentes (mm)"], ["junta", "Junta con el cuerpo (mm)"], ["tabla", "Bisagras por alto (900:2, 1600:3, más:4)"],
    ["cazoleta_diametro", "Diámetro de cazoleta (mm)"], ["cazoleta_profundidad", "Profundidad de cazoleta (mm)"],
    ["distancia_borde", "Distancia del canto a la cazoleta (mm)"], ["distancia_extremos", "Del extremo de la puerta al centro de la cazoleta (mm)"],
    ["reparto", "Reparto de las intermedias (equidistante)"], ["alto_max_puerta", "Alto máximo de puerta (mm)"], ["peso_max_kg", "Peso máximo (kg)"]],
  corredera: [["holgura", "Holgura total, los dos lados (mm)"], ["largos", "Largos disponibles (mm, separados por coma)"],
    ["margen_fondo", "Margen al fondo (mm)"], ["carga_kg", "Carga (kg)"]],
  otro: [],
};

function textoParametro(clave, valor) {
  if (valor === undefined) return "";
  if (clave === "tabla") return tablaATexto(valor);
  if (Array.isArray(valor)) return valor.join(", ");
  return String(valor).replace(".", ",");
}

function formHerraje(h, tipo) {
  const t = h ? h.tipo : tipo;
  const p = h ? h.parametros : {};
  return `<form data-herraje="${h ? h.id : "nuevo"}" data-tipo="${t}">
    <p><strong>${h ? `Corregir ficha de ${esc(nombreHerraje(h))} (se guarda como versión nueva)` : `Nuevo modelo: ${t}`}</strong></p>
    <div class="panel-form opciones">
    ${campo("fabricante", "Fabricante", h?.fabricante || "", "")}${campo("modelo", "Modelo", h?.modelo || "")}
    ${lista("material_id", "Precio (material vinculado)", [["", "Sin vincular"], ...datos.materiales.map((m) => [m.id, m.nombre])], h?.material_id || "", "")}
    ${campo("ficha", "Ficha técnica (enlace o referencia)", h?.ficha || "", "")}
    ${PARAMETROS[t].map(([k, texto]) => campo(`p_${k}`, texto, textoParametro(k, p[k]), "")).join("")}
    ${campo("accesorios", "Accesorios", h?.accesorios || "", "")}
    </div>
    <label class="tilde"><input type="checkbox" name="verificado" value="1"> Verifiqué estos datos en la ficha del fabricante</label>
    <p class="suave">Solo se usa lo que cargues: si falta un dato, la regla sigue con el valor del taller sin confirmar y no se generan perforaciones.</p>
    <button class="principal">${h ? "Guardar versión nueva" : "Agregar al catálogo"}</button> ${boton("herrajeeditar", "", "Cancelar")}</form>`;
}

function parametrosDelFormulario(f, tipo) {
  const salida = {};
  for (const [k] of PARAMETROS[tipo]) {
    const v = f[`p_${k}`].value.trim();
    if (!v) continue;
    if (k === "tabla") salida[k] = textoATabla(v);
    else if (k === "largos") salida[k] = v.split(",").map((x) => x.trim()).filter(Boolean);
    else salida[k] = v.replace(",", ".");
  }
  return salida;
}

function vistaCatalogo() {
  if (!catalogoDatos) {
    if (!cargandoCatalogo) { cargandoCatalogo = true; cargarCatalogo().finally(() => { cargandoCatalogo = false; }); }
    return "<p>Cargando catálogo…</p>";
  }
  const activos = catalogoDatos.herrajes.filter((h) => h.activo);
  const editando = herrajeEditando && herrajeEditando !== "bisagra" && herrajeEditando !== "corredera" && herrajeEditando !== "otro"
    ? catalogoDatos.herrajes.find((h) => h.id === herrajeEditando) : null;
  const filas = activos.map((h) => `<tr><td>${esc(h.tipo)}</td><td>${esc(nombreHerraje(h))}${h.ficha ? `<br><span class="suave">${esc(h.ficha)}</span>` : ""}</td>
    <td class="suave">${Object.entries(h.parametros).map(([k, v]) => `${esc(k)}: ${esc(textoParametro(k, v))}`).join("<br>") || "sin datos de ficha"}</td>
    <td><span class="etiqueta ${h.estado === "confirmado" ? "leido" : "supuesto"}">${h.estado === "confirmado" ? "ficha verificada" : "sin verificar"}</span>${h.origen === "importado" ? '<br><span class="suave">importado</span>' : ""}</td>
    <td>${h.estado !== "confirmado" ? boton("herrajeconfirmar", h.id, "Verificado") : ""} ${boton("herrajeeditar", h.id, "Corregir")} ${boton("herrajedesactivar", h.id, "Desactivar")}</td></tr>`);
  return `<h2>Herrajes con ficha técnica</h2>
    <p class="suave">Las holguras, la cantidad de bisagras y las perforaciones salen de la ficha del modelo elegido en las reglas. Corregir una ficha guarda una versión nueva; la anterior se conserva.</p>
    <p class="linea">${boton("herrajeeditar", "bisagra", "Nueva bisagra")} ${boton("herrajeeditar", "corredera", "Nueva corredera")} ${boton("herrajeeditar", "otro", "Otro herraje")}</p>
    ${herrajeEditando ? formHerraje(editando, editando ? editando.tipo : herrajeEditando) : ""}
    ${tabla(["Tipo", "Modelo", "Ficha", "Estado", ""], filas, "Todavía no hay herrajes con ficha.")}
    <h2>Reglas constructivas del taller</h2>
    <details><summary class="boton">Ver y editar las reglas del taller (${reglasTaller.sin_confirmar} sin confirmar)</summary>${formReglas(reglasTaller, "taller")}</details>
    <h2>Exportar o importar el catálogo</h2>
    <p class="suave">Archivo JSON con placas, cantos y herrajes. Importar solo agrega lo que no está; los herrajes importados quedan sin verificar.</p>
    <p class="linea">${boton("catalogoexportar", 1, "Exportar catálogo")}
      ${boton("catalogoelegir", 1, "Importar catálogo")}<input type="file" id="catalogoimportar" accept="application/json" hidden></p>`;
}

document.addEventListener("click", async (e) => {
  const d = e.target.closest("button")?.dataset;
  if (!d) return;
  if (d.herrajeeditar !== undefined) {
    herrajeEditando = d.herrajeeditar === "" ? null : (Number(d.herrajeeditar) || d.herrajeeditar);
    return dibujar();
  }
  if (d.herrajeconfirmar || d.herrajedesactivar) {
    if (d.herrajedesactivar && !window.confirm("¿Desactivar este herraje? Las reglas que lo elegían vuelven a los valores del taller.")) return;
    try {
      await api(`catalogo/herrajes/${d.herrajeconfirmar || d.herrajedesactivar}/${d.herrajeconfirmar ? "confirmar" : "desactivar"}`, {});
      await cargarCatalogo();
      return avisar(d.herrajeconfirmar ? "Ficha marcada como verificada." : "Herraje desactivado.", "ok");
    } catch (x) { return avisar(x.message); }
  }
  if (d.catalogoelegir) return $("catalogoimportar").click();
  if (d.catalogoexportar) {
    try {
      const j = await api("catalogo/exportar");
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([JSON.stringify(j, null, 2)], { type: "application/json" }));
      a.download = `catalogo-${j.exportado}.json`; a.click();
      return avisar("Catálogo exportado.", "ok");
    } catch (x) { return avisar(x.message); }
  }
});

document.addEventListener("change", async (e) => {
  if (e.target.id !== "catalogoimportar" || !e.target.files.length) return;
  try {
    const r = await api("catalogo/importar", JSON.parse(await e.target.files[0].text()));
    await recargar(); await cargarCatalogo();
    avisar(`Importado: ${r.placas} placas, ${r.cantos} cantos y ${r.herrajes} herrajes (${r.repetidos} ya estaban).`, "ok");
  } catch (x) { avisar(x instanceof SyntaxError ? "El archivo no es un JSON válido." : x.message); }
});

document.addEventListener("submit", async (e) => {
  const f = e.target;
  if (f.dataset.herraje) {
    e.preventDefault();
    const tipo = f.dataset.tipo;
    const envio = { tipo, fabricante: f.fabricante.value, modelo: f.modelo.value, material_id: f.material_id.value || null,
      ficha: f.ficha.value, accesorios: f.accesorios.value, verificado: f.verificado.checked ? "1" : "0",
      parametros: parametrosDelFormulario(f, tipo) };
    try {
      await api(f.dataset.herraje === "nuevo" ? "catalogo/herrajes" : `catalogo/herrajes/${f.dataset.herraje}`, envio);
      herrajeEditando = null;
      await cargarCatalogo();
      return avisar(f.dataset.herraje === "nuevo" ? "Herraje agregado al catálogo." : "Ficha corregida: se guardó una versión nueva.", "ok");
    } catch (x) { return avisar(x.message); }
  }
  if (f.dataset.reglas) {
    e.preventDefault();
    const destino = f.dataset.reglas;
    const v = destino === "taller" ? reglasTaller : proyectoDatos.reglas;
    try {
      const r = await api(destino === "taller" ? "incremental/reglas" : `incremental/proyectos/${destino}/reglas`, cambiosDeReglas(f, v));
      if (destino === "taller") await cargarCatalogo(); else await cargarProyectoDatos();
      return avisar(textoRecalculos(r), "ok");
    } catch (x) { return avisar(x.message); }
  }
});
