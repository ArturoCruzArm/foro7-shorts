// Reloj de los shorts: Cloudflare le avisa a GitHub que revise la fila.
// La clave GITHUB_TOKEN vive solo en los secretos de Cloudflare.
const URL_TURNO =
  "https://api.github.com/repos/ArturoCruzArm/foro7-shorts/actions/workflows/publicar.yml/dispatches";

export async function avisar(env, pedir = fetch, espera = 5000) {
  if (!env.GITHUB_TOKEN) throw new Error("Falta la clave GITHUB_TOKEN");
  let ultimo = "";
  for (let intento = 1; intento <= 3; intento++) {
    const r = await pedir(URL_TURNO, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GITHUB_TOKEN}`,
        Accept: "application/vnd.github+json",
        "User-Agent": "reloj-shorts",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ ref: "main", inputs: { modo: "turno" } }),
    });
    if (r.ok) return `Aviso enviado (${r.status})`;
    ultimo = `GitHub respondio ${r.status}`;
    if (r.status < 500 && r.status !== 429) break; // clave o permiso mal: repetir no ayuda
    await new Promise((ok) => setTimeout(ok, espera));
  }
  throw new Error(ultimo);
}

export default {
  async scheduled(_evento, env) {
    console.log(await avisar(env));
  },
};
