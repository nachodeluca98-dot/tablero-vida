// Consumo entre una carga de combustible y la anterior. Sin dependencias de servidor:
// lo usan la pantalla, el aviso al guardar y el bot.

type CargaBase = {
  id: string;
  fecha: string | Date;
  litros: number;
  montoTotal: number | null;
  odometro: number | null;
  tanqueLleno: boolean;
};

export type Tramo = {
  cargaId: string;
  km: number;
  litros: number;
  kmL: number;
  // exacto solo si se llenó el tanque en las dos cargas; si no, es una estimación
  exacto: boolean;
  costoKm: number | null;
  dias: number;
  // si el tramo es aproximado pero esta carga llenó el tanque: consumo real desde el último lleno
  kmLLleno: number | null;
};

const DIA = 86400000;

// Un tramo por carga (con km) que tenga una carga anterior con km
export function calcularTramos(cargas: CargaBase[]): Map<string, Tramo> {
  const orden = cargas.filter(c => c.odometro != null).sort((a, b) => a.odometro! - b.odometro!);
  const out = new Map<string, Tramo>();
  let ultimoLleno: CargaBase | null = orden[0]?.tanqueLleno ? orden[0] : null;
  let litrosDesde = 0;
  for (let i = 1; i < orden.length; i++) {
    const prev = orden[i - 1], cur = orden[i];
    if (ultimoLleno) litrosDesde += cur.litros;
    let kmLLleno: number | null = null;
    if (cur.tanqueLleno) {
      if (ultimoLleno && litrosDesde > 0 && cur.odometro! > ultimoLleno.odometro!) kmLLleno = (cur.odometro! - ultimoLleno.odometro!) / litrosDesde;
      ultimoLleno = cur;
      litrosDesde = 0;
    }
    const km = cur.odometro! - prev.odometro!;
    if (km <= 0 || cur.litros <= 0) continue;
    out.set(cur.id, {
      cargaId: cur.id,
      km,
      litros: cur.litros,
      kmL: km / cur.litros,
      exacto: prev.tanqueLleno && cur.tanqueLleno,
      costoKm: cur.montoTotal ? cur.montoTotal / km : null,
      dias: Math.max(0, Math.round((+new Date(cur.fecha) - +new Date(prev.fecha)) / DIA)),
      kmLLleno: prev.tanqueLleno ? null : kmLLleno,
    });
  }
  return out;
}

export const fmtKmL = (n: number) => n.toFixed(1).replace(".", ",");

// km/L a mostrar: el exacto si se puede saber; si no, la estimación del tramo
export function consumoTramo(t: Tramo): { kmL: number; exacto: boolean; desdeLleno: boolean } {
  if (t.exacto) return { kmL: t.kmL, exacto: true, desdeLleno: false };
  if (t.kmLLleno != null) return { kmL: t.kmLLleno, exacto: true, desdeLleno: true };
  return { kmL: t.kmL, exacto: false, desdeLleno: false };
}

export function textoTramo(t: Tramo): string {
  const partes = [`${Math.round(t.km).toLocaleString("es-AR")} km desde la carga anterior`];
  if (t.dias > 0) partes[0] += ` (en ${t.dias} día${t.dias === 1 ? "" : "s"})`;
  const c = consumoTramo(t);
  partes.push(`${c.exacto ? "" : "≈"}${fmtKmL(c.kmL)} km/L${c.desdeLleno ? " desde el último tanque lleno" : ""}`);
  if (t.costoKm) partes.push(`$${Math.round(t.costoKm).toLocaleString("es-AR")}/km`);
  return partes.join(" · ");
}
