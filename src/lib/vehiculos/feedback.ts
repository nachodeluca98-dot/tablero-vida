// Mensajes de "valor inmediato" después de registrar algo desde la app (texto plano)
import { TIPO_LABEL, describirVencimiento, fmtFecha, fmtKm, resumenVehiculo } from "./core";
import { calcularTramos, consumoTramo, textoTramo } from "./tramos";

const kmL = (n: number) => n.toFixed(1).replace(".", ",");

export async function feedbackCarga(vehiculoId: string, cargaId: string, tanqueLleno: boolean, conKm: boolean): Promise<string[]> {
  const r = await resumenVehiculo(vehiculoId);
  if (!r) return [];
  const out: string[] = [];
  const tramo = calcularTramos(r.vehiculo.cargas).get(cargaId);
  const punto = r.rendimientos.find(p => p.cargaId === cargaId);
  const prom = r.rendimientoProm;
  if (tramo) {
    out.push(`🛣️ ${textoTramo(tramo)}`);
    const c = consumoTramo(tramo);
    if (!c.exacto) out.push("⛽ Es aproximado: para el consumo exacto, llená el tanque en las dos cargas");
    // el promedio incluye esta carga: se compara solo si hay historia previa
    else if (prom && r.rendimientos.length > 1) {
      if (c.kmL >= prom * 1.03) out.push(`📊 Mejor que tu promedio (${kmL(prom)} km/L)`);
      else if (c.kmL <= prom * 0.9) out.push(`📊 Por debajo de tu promedio (${kmL(prom)} km/L)`);
    }
  } else if (punto) {
    out.push(`⛽ Rendimiento: ${kmL(punto.kmL)} km/L`);
  } else if (!tanqueLleno) {
    out.push("⛽ Carga parcial: el rendimiento se mide en la próxima con tanque lleno");
  } else if (!conKm) {
    out.push("⛽ Sin km no puedo medir el rendimiento de esta carga");
  } else if (!r.rendimientos.length) {
    out.push("⛽ Con la próxima carga de tanque lleno vas a ver tu km/L");
  }
  const prox = r.vencimientos.find(v => v.estado !== "sin_datos");
  if (prox?.estado === "vencido") out.push(`⚠️ ${prox.label} vencido: ${describirVencimiento(prox)}`);
  else if (prox) out.push(`${prox.emoji} Próximo ${prox.label.toLowerCase()}: ${describirVencimiento(prox)}`);
  return out;
}

export async function feedbackMantenimiento(vehiculoId: string, tipo: string): Promise<string[]> {
  const r = await resumenVehiculo(vehiculoId);
  const v = r?.vencimientos.find(x => x.tipo === tipo);
  if (!v || v.estado === "sin_datos") return [];
  const cuando: string[] = [];
  if (v.proxKm != null) cuando.push(`a los ${fmtKm(v.proxKm)} km`);
  if (v.proxFecha) cuando.push(`el ${fmtFecha(v.proxFecha)}`);
  return cuando.length ? [`📅 Próximo ${(TIPO_LABEL[tipo] ?? tipo).toLowerCase()}: ${cuando.join(" o ")}`] : [];
}
