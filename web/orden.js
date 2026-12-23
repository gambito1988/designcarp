"use strict";
// Orden de fabricación y plan de corte de una revisión de receta (Fase 9, §17 y §18).
// La pantalla dibuja el documento que arma el servidor, con los textos de cada celda ya formateados allá:
// así dice lo mismo que el Excel, el PDF y el JSON, que salen del mismo documento (y muestran la misma huella).
let ordenAbierta = null; // { id, ajuste: {kerf, margen, sobrante}, doc }

async function abrirOrden(id, ajuste) {
  ordenAbierta = { id, ajuste: ajuste || ordenAbierta?.ajuste || { kerf: "4", margen: "10", sobrante: "100" }, doc: null };
  dibujar();
  try {
    ordenAbierta.doc = await api(`incremental/recetas/${id}/orden?${new URLSearchParams(ordenAbierta.ajuste)}`);
    avisar(""); dibujar();
  } catch (x) { ordenAbierta = null; avisar(x.message); dibujar(); }
}

async function bajarOrden(formato) {
  try {
    const r = await fetch(`/api/incremental/recetas/${ordenAbierta.id}/orden.${formato}?${new URLSearchParams(ordenAbierta.ajuste)}`);
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "Error del programa.");
    const nombre = (r.headers.get("Content-Disposition") || "").match(/filename="?([^";]+)"?/)?.[1] || `orden.${formato}`;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await r.blob()); a.download = nombre; a.click();
    URL.revokeObjectURL(a.href);
    avisar(ordenAbierta.doc.aviso ? `Descargado ${nombre}. ${ordenAbierta.doc.aviso}` : `Descargado ${nombre}.`, "ok");
  } catch (x) { avisar(x.message); }
}

const NUMERICAS = new Set(["entero", "mm", "m2", "m", "pct"]);

function tablaOrden(s) {
  if (!s.textos.length) return `<p class="suave">${esc(s.vacio || "—")}</p>`;
  const clase = (c) => NUMERICAS.has(c.tipo) ? ` class="num"` : "";
  return `<div class="tabla-orden"><table><thead><tr>${s.columnas.map((c) => `<th${clase(c)}>${esc(c.titulo)}</th>`).join("")}</tr></thead>
    <tbody>${s.textos.map((f, i) => `<tr${s.clave === "advertencias" && s.filas[i][0] === "BLOCKER" ? ` class="bloqueo"` : ""}>${f.map((t, k) => `<td${clase(s.columnas[k])}>${esc(t)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

function dibujoPlacaOrden(p) {
  const t = (x) => Math.max(28, Math.min(80, x.w / 4, x.h / 1.6));
  return `<figure class="placa"><figcaption>${esc(p.material)} · placa ${p.numero} de ${p.de} · ${p.largo} × ${p.ancho} mm${p.veta ? " · veta horizontal" : ""} · aprovechamiento ${String(p.uso).replace(".", ",")} %</figcaption>
    <svg viewBox="0 0 ${p.largo} ${p.ancho}" role="img" aria-label="Distribución de ${esc(p.material)}, placa ${p.numero}"><rect class="fondo" width="${p.largo}" height="${p.ancho}"/>
      ${p.sobrantes.filter((s) => s.reutilizable).map((s) => `<rect class="sobrante" x="${s.x}" y="${s.y}" width="${s.w}" height="${s.h}"><title>Sobrante ${s.w} × ${s.h} mm</title></rect>`).join("")}
      ${p.piezas.map((x) => `<g><rect x="${x.x}" y="${x.y}" width="${x.w}" height="${x.h}"><title>${esc(x.codigo)} ${esc(x.nombre)} · ${x.w} × ${x.h} mm${x.girada ? " (girada)" : ""}</title></rect><text x="${x.x + x.w / 2}" y="${x.y + x.h / 2}" font-size="${t(x)}">${x.n}</text></g>`).join("")}
    </svg></figure>`;
}

function vistaOrden() {
  const o = ordenAbierta, d = o.doc;
  const barra = `<p class="linea no-imprimir">${boton("cerrarorden", 1, "Volver al proyecto")}
    <button type="button" class="principal" data-bajarorden="pdf">Descargar PDF</button>
    <button type="button" data-bajarorden="xlsx">Descargar Excel</button>
    <button type="button" data-bajarorden="json">Descargar JSON</button></p>`;
  if (!d) return barra + "<p>Calculando el plan de corte…</p>";
  const secciones = Object.fromEntries(d.secciones.map((s) => [s.clave, s]));
  const seccion = (k) => `<section><h3>${esc(secciones[k].titulo)}</h3>${tablaOrden(secciones[k])}</section>`;
  return `${barra}
    <form id="formorden" class="no-imprimir linea">${campo("kerf", "Corte de sierra (mm)", o.ajuste.kerf)}${campo("margen", "Margen de placa (mm)", o.ajuste.margen)}${campo("sobrante", "Sobrante reutilizable desde (mm por lado)", o.ajuste.sobrante)}<button class="principal">Recalcular</button></form>
    <article class="orden">
    <h2>Orden de fabricación y plan de corte · ${esc(d.cabecera[0][1])} · revisión ${d.revision}</h2>
    ${d.aviso ? `<p class="aviso error"><strong>${esc(d.aviso)}</strong></p>` : `<p class="aviso ok">Receta liberada para fabricación.</p>`}
    <table class="cabecera-orden"><tbody>${d.cabecera.map(([k, v]) => `<tr><th>${esc(k)}</th><td>${esc(v)}</td></tr>`).join("")}</tbody></table>
    <p class="suave">Huella del documento: <code>${esc(d.huella)}</code>. El PDF, el Excel y el JSON muestran la misma: si coincide, dicen lo mismo que esta pantalla.</p>
    <p class="suave">${esc(d.nota_corte)}</p>
    ${seccion("advertencias")}${seccion("piezas")}${seccion("materiales")}${seccion("cantos")}${seccion("herrajes")}${seccion("mecanizados")}
    ${seccion("plan")}
    <section><h3>Dibujo de las placas</h3><p class="suave">Los números son los de "Piezas por placa". En punteado, los sobrantes reutilizables. X hacia la derecha e Y hacia abajo desde la esquina superior izquierda.</p>
      <div class="placas-orden">${d.placas.map(dibujoPlacaOrden).join("") || `<p class="suave">No hay piezas con placa para cortar.</p>`}</div></section>
    ${seccion("cortes")}${seccion("sobrantes")}${seccion("armado")}${seccion("controles")}
    </article>`;
}

document.addEventListener("click", (e) => {
  const d = e.target.closest("button")?.dataset;
  if (!d) return;
  if (d.abrirorden) return abrirOrden(Number(d.abrirorden));
  if (d.cerrarorden) { ordenAbierta = null; avisar(""); return dibujar(); }
  if (d.bajarorden) return bajarOrden(d.bajarorden);
});

document.addEventListener("submit", (e) => {
  if (e.target.id !== "formorden") return;
  e.preventDefault();
  abrirOrden(ordenAbierta.id, Object.fromEntries(new FormData(e.target)));
});
